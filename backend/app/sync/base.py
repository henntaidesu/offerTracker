"""Background sync job: runs a scraper subprocess and upserts its offers into SQLite."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from ..database import DATA_DIR, add_event, connect, get_settings, now_iso
from ..schemas import STATUS_LABELS, can_move

BACKEND_DIR = Path(__file__).resolve().parents[2]
RUNNING = ("starting", "waiting_login", "fetching", "saving")
SALARY_MARK = "【初任給・待遇】"  # salary_note header; notes are appended to only once


def map_status(label: str, status_map: list[tuple[str, str]], default: str = "new") -> str:
    """First (substring, status) pair whose substring occurs in the site's label wins."""
    for needle, status in status_map:
        if needle in (label or ""):
            return status
    return default


class SyncJob:
    def __init__(self, source: str, label: str, module: str, status_map: list[tuple[str, str]]):
        self.source = source          # stored in offers.external_source
        self.label = label            # shown in UI / used as offers.source
        self.module = module          # scraper module, run as `python -m <module>`
        self.status_map = status_map
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._state = {"state": "idle", "message": "", "result": None, "started_at": None, "finished_at": None}

    # ---- public API ----

    def snapshot(self) -> dict:
        with self._lock:
            return {"source": self.source, "label": self.label, **self._state}

    def start(self) -> bool:
        with self._lock:
            if self._state["state"] in RUNNING:
                return False
            self._state = {"state": "starting", "message": "正在打开 Chrome…", "result": None,
                           "started_at": now_iso(), "finished_at": None}
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def cancel(self) -> None:
        if self._state["state"] not in RUNNING:
            return
        self._set(state="cancelled", message="已取消", finished_at=now_iso())
        proc = self._proc
        if proc and proc.poll() is None:
            proc.kill()  # closes the Chrome window with it

    # ---- internals ----

    def _set(self, **kw) -> None:
        with self._lock:
            self._state.update(kw)

    def _run(self) -> None:
        log_path = DATA_DIR / f"{self.source}_sync.log"
        known_path = DATA_DIR / f"{self.source}_known.json"
        db = connect()
        try:
            settings = get_settings(db)
            known_path.write_text(json.dumps(self._known(db)), encoding="utf-8")
        finally:
            db.close()
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
               "OFFER_SETTINGS": json.dumps(settings, ensure_ascii=False), "OFFER_KNOWN": str(known_path)}
        got_result = False
        try:
            with open(log_path, "w", encoding="utf-8") as log:
                self._proc = subprocess.Popen(
                    # exe 里 sys.executable 就是程序本身，没有 -m；由 launcher.py 接管 --run-module
                    [sys.executable, "--run-module", self.module] if getattr(sys, "frozen", False)
                    else [sys.executable, "-m", self.module],
                    cwd=BACKEND_DIR, env=env,
                    stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8",
                )
                for line in self._proc.stdout:
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if self._state["state"] == "cancelled":
                        break
                    if ev.get("state") == "result":
                        got_result = True
                        self._set(state="saving", message="正在保存…")
                        result = self._upsert(ev.get("offers") or [])
                        self._set(state="done", result=result, finished_at=now_iso(),
                                  message=f"完成：新增 {result['created']} 条，更新 {result['updated']} 条，"
                                          f"共读取 {result['total']} 条；新募集要項 {result['postings']} 个，"
                                          f"新消息 {result['messages']} 条")
                    else:
                        self._set(state=ev.get("state", "fetching"), message=ev.get("message", ""))
                self._proc.wait()
        except Exception as e:
            self._set(state="error", message=f"同步失败：{e}", finished_at=now_iso())
            return
        finally:
            self._proc = None
        if not got_result and self._state["state"] in RUNNING:
            self._set(state="error", finished_at=now_iso(),
                      message=f"同步进程异常退出，详见 {log_path.name}")

    def _known(self, db) -> dict:
        """Per external_id: what is already stored, so the scraper can skip it (see browser.known)."""
        known = {
            r["external_id"]: {"postings_checked": bool(r["postings_checked_at"]),
                               "messages_synced": bool(r["messages_synced_at"]), "message_ids": [],
                               "last_message_at": r["last_message_at"]}
            for r in db.execute(
                "SELECT o.external_id, o.postings_checked_at, o.messages_synced_at, "
                "(SELECT MAX(sent_at) FROM messages m WHERE m.offer_id = o.id) AS last_message_at "
                "FROM offers o WHERE o.external_source = ?", (self.source,))
        }
        for r in db.execute(
            "SELECT o.external_id, m.external_id AS mid FROM messages m JOIN offers o ON o.id = m.offer_id "
            "WHERE o.external_source = ?", (self.source,)
        ):
            if r["external_id"] in known:
                known[r["external_id"]]["message_ids"].append(r["mid"])
        return known

    def _upsert(self, items: list[dict]) -> dict:
        created = updated = postings = messages = 0
        db = connect()
        try:
            for it in items:
                if not it.get("external_id") or not it.get("company"):
                    continue
                was_created, offer_id = self._upsert_one(db, it)
                if was_created:
                    created += 1
                elif it.get("_changed"):
                    updated += 1
                postings += self._save_postings(db, offer_id, it)
                messages += self._save_messages(db, offer_id, it)
            db.commit()
        finally:
            db.close()
        return {"created": created, "updated": updated, "total": len(items),
                "postings": postings, "messages": messages}

    def _save_postings(self, db, offer_id: int, it: dict) -> int:
        now = now_iso()
        added = 0
        for p in it.get("postings") or []:
            added += db.execute(
                """INSERT OR IGNORE INTO job_postings (offer_id, source, external_id, title, url, salary_monthly,
                                                      summary, data, published_at, fetched_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (offer_id, self.source, str(p["external_id"]), p.get("title") or "", p.get("url") or "",
                 p.get("salary_monthly"), p.get("summary") or "", json.dumps(p.get("data") or {}, ensure_ascii=False),
                 p.get("published_at"), now),
            ).rowcount
        if it.get("postings_checked"):
            db.execute("UPDATE offers SET postings_checked_at = ? WHERE id = ?", (now, offer_id))
        return added

    def _save_messages(self, db, offer_id: int, it: dict) -> int:
        now = now_iso()
        new_in, added = [], 0
        for m in it.get("messages") or []:
            inserted = db.execute(
                """INSERT OR IGNORE INTO messages (offer_id, source, external_id, direction, sender, category,
                                                  body, sent_at, fetched_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (offer_id, self.source, str(m["external_id"]), m.get("direction") or "in", m.get("sender") or "",
                 m.get("category") or "", m.get("body") or "", m.get("sent_at"), now),
            ).rowcount
            added += inserted
            if inserted and m.get("direction") != "out":
                new_in.append(m)
        if new_in:  # one timeline entry per sync, not one per message
            latest = max(new_in, key=lambda m: m.get("sent_at") or "")
            add_event(db, offer_id, "message", f"{self.label} 新消息 {len(new_in)} 条",
                      latest.get("sent_at") or now, (latest.get("body") or "")[:300])
        if it.get("messages_checked"):
            db.execute("UPDATE offers SET messages_synced_at = ? WHERE id = ?", (now, offer_id))
        return added

    def _upsert_one(self, db, it: dict) -> tuple[bool, int]:
        """Insert or update one offer -> (created, offer_id); sets it['_changed'] on update."""
        ext_id = str(it["external_id"])
        label = it.get("status_label") or ""
        now = now_iso()
        row = db.execute(
            "SELECT * FROM offers WHERE external_source = ? AND external_id = ?", (self.source, ext_id)
        ).fetchone()

        salary_note = it.get("salary_note") or ""
        if row is None:
            status = map_status(label, self.status_map)
            received = it.get("received_at")
            notes = "\n\n".join(x for x in (it.get("notes") or "", salary_note) if x and "读取失败" not in x)
            offer_id = db.execute(
                """INSERT INTO offers (company, position, source, source_url, status, salary_min, salary_max,
                                       location, received_at, deadline, tags, notes, external_source,
                                       external_id, external_status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (it["company"], it.get("position") or "", self.label, it.get("url") or "", status,
                 it.get("salary_min"), it.get("salary_max"), it.get("location") or "",
                 received[:10] if received else None, it.get("deadline"), it.get("tags") or "", notes,
                 self.source, ext_id, label, now, now),
            ).lastrowid
            add_event(db, offer_id, "message", f"收到 {self.label} Offer" + (f"（{label}）" if label else ""),
                      received or now, it.get("position") or "")
            return True, offer_id

        changes: dict = {}
        if it.get("deadline") and it["deadline"] != row["deadline"]:
            changes["deadline"] = it["deadline"]
        if it.get("url") and it["url"] != row["source_url"]:
            changes["source_url"] = it["url"]
        if label and label != row["external_status"]:
            changes["external_status"] = label
            add_event(db, row["id"], "message", f"{self.label} 状态：{row['external_status'] or '—'} → {label}", now)
            # follow the site's status only while the user hasn't moved the offer themselves, and never backwards
            auto_prev = map_status(row["external_status"], self.status_map)
            new_status = map_status(label, self.status_map)
            if row["status"] == auto_prev and new_status != row["status"] and can_move(row["status"], new_status):
                changes["status"] = new_status
                add_event(db, row["id"], "status",
                          f"状态：{STATUS_LABELS[row['status']]} → {STATUS_LABELS[new_status]}", now)
        for key in ("location", "position", "tags"):  # fill blanks only, never overwrite user edits
            if it.get(key) and not row[key]:
                changes[key] = it[key]
        if row["salary_min"] is None and row["salary_max"] is None and (it.get("salary_min") or it.get("salary_max")):
            changes["salary_min"], changes["salary_max"] = it.get("salary_min"), it.get("salary_max")
        if salary_note and "读取失败" not in salary_note and SALARY_MARK not in (row["notes"] or ""):
            changes["notes"] = "\n\n".join(x for x in (row["notes"], salary_note) if x)
        if changes:
            changes["updated_at"] = now
            db.execute(f"UPDATE offers SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?",
                       [*changes.values(), row["id"]])
            it["_changed"] = True
        return False, row["id"]
