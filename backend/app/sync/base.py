"""Background sync job: runs a scraper subprocess and upserts its offers into SQLite."""
import base64
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from ..database import DATA_DIR, add_coded_event, connect, get_settings, now_iso, save_settings
from ..logos import cached_logo, forget_logo, store_logo
from ..mail_match import auto_assign
from ..schemas import can_move
from ..slack import notify_messages

BACKEND_DIR = Path(__file__).resolve().parents[2]
RUNNING = ("starting", "waiting_login", "fetching", "saving")
EXIT_GRACE = 8  # seconds a scraper gets to close its browser and exit once it has handed over its result
# external_id of a message the app sent (outbox.py) until a sync finds it on the site and takes it over: "outbox-<outbox id>"
SENT_PREFIX = "outbox-"

# Chrome profiles a reply is being typed into (outbox.py): a profile serves one Chrome at a time, so a sync of that site
# does not start meanwhile (and a reply waits while the sync runs)
_profiles_used: set[str] = set()
_profiles_lock = threading.Lock()


def claim_profile(source: str) -> bool:
    with _profiles_lock:
        if source in _profiles_used:
            return False
        _profiles_used.add(source)
        return True


def release_profile(source: str) -> None:
    with _profiles_lock:
        _profiles_used.discard(source)


def stop_tree(proc: subprocess.Popen) -> None:
    """Ends a scraper and everything it started (Playwright's driver and the Chrome window), not just the Python process."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.kill()


def get_login(db, source: str) -> dict:
    """Stored site login (outside DEFAULT_SETTINGS, so get_settings never returns it)."""
    keys = {f"login_{source}_email": "email", f"login_{source}_password": "password"}
    rows = db.execute(f"SELECT key, value FROM settings WHERE key IN ({', '.join('?' * len(keys))})", list(keys))
    return {keys[r["key"]]: json.loads(r["value"]) for r in rows}


def save_login(db, source: str, email: str | None = None, password: str | None = None) -> None:
    """Settings page: None leaves a field as is, '' removes it."""
    for field, value in (("email", email), ("password", password)):
        if value is None:
            continue
        key = f"login_{source}_{field}"
        if value := value.strip():
            save_settings(db, {key: value})
        else:
            db.execute("DELETE FROM settings WHERE key = ?", (key,))


def login_status(db, sources) -> dict:
    """For the settings page: the email and password as stored (the page shows them), and whether a password is stored."""
    out = {}
    for source in sources:
        login = get_login(db, source)
        out[source] = {"email": login.get("email", ""), "password": login.get("password", ""),
                       "has_password": bool(login.get("password"))}
    return {"logins": out}


def map_status(label: str, status_map: list[tuple[str, str]], default: str = "reviewing") -> str:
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
        self._state = {"state": "idle", "code": "", "params": {}, "result": None, "started_at": None, "finished_at": None}

    # ---- public API ----

    def snapshot(self) -> dict:
        with self._lock:
            return {"source": self.source, "label": self.label, **self._state}

    def start(self, scheduled: bool = False) -> bool:
        """``scheduled``: started by 定时同步, where Chrome must stay headless; that needs the login stored in the
        settings (see browser.run), so without one nothing is started and the status says why."""
        with self._lock:
            if self._state["state"] in RUNNING:
                return False
        if self.source in _profiles_used:
            return False
        if scheduled:
            db = connect()
            try:
                login = get_login(db, self.source)
            finally:
                db.close()
            if not (login.get("email") and login.get("password")):
                with self._lock:
                    self._state = {"state": "error", "code": "sync.scheduled_needs_login", "params": {"site": self.label},
                                   "result": None, "started_at": now_iso(), "finished_at": now_iso()}
                return False
        with self._lock:
            if self._state["state"] in RUNNING:
                return False
            self._state = {"state": "starting", "code": "sync.opening_chrome", "params": {}, "result": None,
                           "started_at": now_iso(), "finished_at": None}
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def cancel(self) -> None:
        """Too late once the offers are being saved: that finishes (and says 完成), so nothing is left half stored."""
        with self._lock:
            if self._state["state"] not in RUNNING or self._state["state"] == "saving":
                return
            self._state.update(state="cancelled", code="sync.cancelled", params={}, finished_at=now_iso())
        proc = self._proc
        if proc:
            stop_tree(proc)  # the Chrome window goes with it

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
            login = get_login(db, self.source)
            known_path.write_text(json.dumps(self._known(db)), encoding="utf-8")
        finally:
            db.close()
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
               "OFFER_SETTINGS": json.dumps(settings, ensure_ascii=False), "OFFER_KNOWN": str(known_path),
               "OFFER_LOGIN": json.dumps(login, ensure_ascii=False)}
        got_result = False
        try:
            with open(log_path, "w", encoding="utf-8") as log:
                self._proc = subprocess.Popen(
                    [sys.executable, "-m", self.module],
                    cwd=BACKEND_DIR, env=env,
                    stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8",
                )
                for line in self._proc.stdout:
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    with self._lock:  # with cancel(): either cancelled before saving starts, or saving runs to its end
                        if self._state["state"] == "cancelled":
                            break
                        if ev.get("state") == "result":
                            self._state.update(state="saving", code="sync.saving", params={})
                        else:
                            self._state.update(state=ev.get("state", "fetching"), code=ev.get("code") or "",
                                               params=ev.get("params") or {})
                            if ev.get("state") == "error":
                                self._state["finished_at"] = now_iso()
                    if ev.get("state") == "result":
                        got_result = True
                        result = self._upsert(ev.get("offers") or [])
                        self._set(state="done", result=result, finished_at=now_iso(), code="sync.done",
                                  params={k: result[k] for k in ("created", "updated", "total", "postings", "messages")})
                    if ev.get("state") in ("result", "error"):
                        # the scraper has nothing left to do: its browser must be gone now, even if closing it hangs
                        try:
                            self._proc.wait(timeout=EXIT_GRACE)
                        except subprocess.TimeoutExpired:
                            stop_tree(self._proc)
                self._proc.wait()
        except Exception as e:
            self._set(state="error", code="sync.failed", params={"error": str(e)}, finished_at=now_iso())
            return
        finally:
            self._proc = None
        if not got_result and self._state["state"] in RUNNING:
            self._set(state="error", finished_at=now_iso(),
                      code="sync.process_exited", params={"log": log_path.name})

    def _known(self, db) -> dict:
        """Per external_id: what is already stored, so the scraper can skip it (see browser.known)."""
        known = {
            r["external_id"]: {"postings_checked": bool(r["postings_checked_at"]),
                               "messages_synced": bool(r["messages_synced_at"]), "message_ids": [],
                               "last_message_at": r["last_message_at"], "logo_cached": cached_logo(r["id"]).exists()}
            for r in db.execute(
                "SELECT o.id, o.external_id, o.postings_checked_at, o.messages_synced_at, "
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
        news = []  # (offer_id, the new messages of the company) for Slack 通知
        try:
            # the first sync of a site brings in every old message: Slack is not flooded with them
            first = db.execute("SELECT 1 FROM messages WHERE source = ? LIMIT 1", (self.source,)).fetchone() is None
            for it in items:
                if not it.get("external_id") or not it.get("company"):
                    continue
                was_created, offer_id = self._upsert_one(db, it)
                if was_created:
                    created += 1
                elif it.get("_changed"):
                    updated += 1
                postings += self._save_postings(db, offer_id, it)
                messages += self._save_messages(db, offer_id, it, news)
                if it.get("logo_data"):  # the logo image as the logged-in browser read it (base64)
                    try:
                        store_logo(offer_id, base64.b64decode(it["logo_data"]))
                    except ValueError:
                        pass
            assigned = auto_assign(db) if created else 0  # mails waiting for the new companies go to them
            db.commit()
            if not first:
                notify_messages(db, self.label, news)
        finally:
            db.close()
        if assigned:
            from ..gmail_sync import kick  # gmail_sync imports this module
            kick()  # their company labels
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

    def _save_messages(self, db, offer_id: int, it: dict, news: list) -> int:
        now = now_iso()
        new_in, added = [], 0
        for m in it.get("messages") or []:
            direction = m.get("direction") or "in"
            if direction == "out" and self._take_over_sent(db, offer_id, m):
                continue
            inserted = db.execute(
                """INSERT OR IGNORE INTO messages (offer_id, source, external_id, direction, sender, category,
                                                  body, sent_at, fetched_at, unread)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                # what the company wrote and the sync stores for the first time is unread; my own messages never are
                (offer_id, self.source, str(m["external_id"]), direction, m.get("sender") or "",
                 m.get("category") or "", m.get("body") or "", m.get("sent_at"), now, int(direction != "out")),
            ).rowcount
            added += inserted
            if inserted and m.get("direction") != "out":
                new_in.append(m)
        if new_in:  # one timeline entry per sync, not one per message
            news.append((offer_id, new_in))
            latest = max(new_in, key=lambda m: m.get("sent_at") or "")
            add_coded_event(db, offer_id, "message", "sync.event_new_messages", latest.get("sent_at") or now,
                            {"source": self.label, "count": len(new_in), "note": (latest.get("body") or "")[:300]})
        if it.get("messages_checked"):
            db.execute("UPDATE offers SET messages_synced_at = ? WHERE id = ?", (now, offer_id))
        return added

    def _take_over_sent(self, db, offer_id: int, m: dict) -> bool:
        """A message of mine the site lists that the app sent itself (stored at once by outbox.py): that row becomes the site's
        message (same id, so the AI 分析 that read it does not read it again). True when one was taken over."""
        text = "".join((m.get("body") or "").split())
        for r in db.execute("SELECT id, body FROM messages WHERE offer_id = ? AND source = ? AND external_id LIKE ? ORDER BY id",
                            (offer_id, self.source, f"{SENT_PREFIX}%")).fetchall():
            sent = "".join((r["body"] or "").split())
            if sent and text and (sent == text or sent in text):  # TechOffer puts the message's title in front
                db.execute("UPDATE OR IGNORE messages SET external_id = ?, category = ?, body = ?, sent_at = COALESCE(?, sent_at) WHERE id = ?",
                           (str(m["external_id"]), m.get("category") or "", m.get("body") or "", m.get("sent_at"), r["id"]))
                return True
        return False

    def _upsert_one(self, db, it: dict) -> tuple[bool, int]:
        """Insert or update one offer -> (created, offer_id); sets it['_changed'] on update."""
        ext_id = str(it["external_id"])
        label = it.get("status_label") or ""
        now = now_iso()
        row = db.execute(
            "SELECT * FROM offers WHERE external_source = ? AND external_id = ?", (self.source, ext_id)
        ).fetchone()

        # the site's salary is not taken over (月收 or the 初任給 note): the company research fills 月收 from the web
        if row is None:
            status = map_status(label, self.status_map)
            received = it.get("received_at")
            notes = it.get("notes") or ""
            offer_id = db.execute(
                """INSERT INTO offers (company, position, source, source_url, status, salary_min, salary_max,
                                       location, received_at, deadline, tags, notes, external_source,
                                       external_id, external_status, logo, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (it["company"], it.get("position") or "", self.label, it.get("url") or "", status,
                 None, None, it.get("location") or "",
                 received[:10] if received else None, it.get("deadline"), it.get("tags") or "", notes,
                 self.source, ext_id, label, it.get("logo") or "", now, now),
            ).lastrowid
            if label:
                add_coded_event(db, offer_id, "message", "sync.event_new_offer_external", received or now,
                                {"source": self.label, "external": label, "note": it.get("position") or ""})
            else:
                add_coded_event(db, offer_id, "message", "sync.event_new_offer", received or now,
                                {"source": self.label, "note": it.get("position") or ""})
            return True, offer_id

        if it.get("logo") and it["logo"] != row["logo"]:
            # not a change of the offer (no updated_at, not counted): just a newer logo address, so the thumbnail is made again
            db.execute("UPDATE offers SET logo = ? WHERE id = ?", (it["logo"], row["id"]))
            forget_logo(row["id"])

        changes: dict = {}
        if it.get("deadline") and it["deadline"] != row["deadline"]:
            changes["deadline"] = it["deadline"]
        if it.get("url") and it["url"] != row["source_url"]:
            changes["source_url"] = it["url"]
        if label and label != row["external_status"]:
            changes["external_status"] = label
            add_coded_event(db, row["id"], "message", "sync.event_external_status", now,
                            {"source": self.label, "previous": row["external_status"] or "—", "external": label})
            # follow the site's status only while the user hasn't moved the offer themselves, and never backwards
            auto_prev = map_status(row["external_status"], self.status_map)
            new_status = map_status(label, self.status_map)
            if row["status"] == auto_prev and new_status != row["status"] and can_move(row["status"], new_status):
                changes["status"] = new_status
                add_coded_event(db, row["id"], "status", "sync.event_status_changed", now,
                                {"from": row["status"], "to": new_status})
        for key in ("location", "position", "tags"):  # fill blanks only, never overwrite user edits
            if it.get(key) and not row[key]:
                changes[key] = it[key]
        if changes:
            changes["updated_at"] = now
            db.execute(f"UPDATE offers SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?",
                       [*changes.values(), row["id"]])
            it["_changed"] = True
        return False, row["id"]
