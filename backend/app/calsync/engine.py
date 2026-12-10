"""Two-way sync of 日程 (the schedules table) with one Google / iCloud calendar.

A "remote event" is a dict both providers produce: id, etag, title, start, end, all_day, location, description, url,
remind, updated, schedule_id (the app's marker, set on events it wrote), recurring, cancelled; times local and naive,
all-day events with an inclusive end day like the schedules table.

calendar_links keeps, per provider, which schedule is which remote event plus the state both had at the last sync
(the remote etag, the schedule's updated_at). On a sync:
- a link whose schedule is gone -> the remote event is deleted; whose remote event is gone -> the schedule is deleted
  (and noted in calendar_{provider}_deleted, which the settings page lists)
- only one side changed -> it is copied to the other; both changed -> the newer change wins
- a calendar event that is not linked yet and whose title names an offer's company -> imported as that offer's schedule
  (or linked to a schedule of that offer at the same start); other calendar events are left alone
- a schedule in the window that is not linked yet -> created in the calendar
Recurring calendar events are never imported (one schedule is one appointment).
"""
import json
import re
import threading
import traceback
import unicodedata
from datetime import datetime, timedelta

from ..database import add_coded_event, connect, now_iso
from ..schedules import EVENT_TYPE, EVENT_WHERE, get_schedule, sync_event
from ..schemas import ACTIVE_STATUSES
from ..slack import notify_schedules

PAST_DAYS = 30      # the window of events read from the calendar / pushed to it, from today
FUTURE_DAYS = 365
PROVIDERS = ("google", "icloud")
COUNTERS = ("pushed_new", "pushed", "pushed_deleted", "pulled_new", "pulled", "pulled_deleted", "conflicts")


# ---------- stored configuration (settings table, outside DEFAULT_SETTINGS) ----------

def get_config(db, provider: str) -> dict:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (f"calendar_{provider}",)).fetchone()
    return json.loads(row["value"]) if row else {}


def save_config(db, provider: str, cfg: dict) -> None:
    db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (f"calendar_{provider}", json.dumps(cfg, ensure_ascii=False)))


def connected(cfg: dict, provider: str) -> bool:
    return bool(cfg.get("refresh_token") if provider == "google" else (cfg.get("apple_id") and cfg.get("password")))


def make_client(db, provider: str, cfg: dict | None = None):
    from .caldav import CalDavCalendar
    from .google import GoogleCalendar
    cfg = cfg if cfg is not None else get_config(db, provider)

    def save(new_cfg):
        save_config(db, provider, new_cfg)
        db.commit()
    return GoogleCalendar(cfg, save) if provider == "google" else CalDavCalendar(cfg, save)


DELETED_KEEP = 20  # schedules deleted here because their event was deleted in the calendar: the latest ones kept


def recent_deleted(db, provider: str) -> list[dict]:
    """The schedules a sync deleted here because their calendar event was deleted, newest first (settings page)."""
    row = db.execute("SELECT value FROM settings WHERE key = ?", (f"calendar_{provider}_deleted",)).fetchone()
    return json.loads(row["value"]) if row else []


def log_deleted(db, provider: str, s: dict) -> None:
    # a key of its own: the client's token refresh rewrites calendar_{provider} from the copy it was made with
    entry = {"company": s.get("company") or "", "title": s["title"], "start_at": s["start_at"],
             "all_day": bool(s["all_day"]), "due": bool(s.get("due")), "deleted_at": now_iso()}
    log = [entry, *recent_deleted(db, provider)][:DELETED_KEEP]
    db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (f"calendar_{provider}_deleted", json.dumps(log, ensure_ascii=False)))


def clear_links(db, provider: str) -> None:
    db.execute("DELETE FROM calendar_links WHERE provider = ?", (provider,))


# ---------- schedule <-> remote event ----------

def remote_title(s: dict) -> str:
    """The calendar shows which company an appointment is with: "公司 · 标题" unless the title names it already."""
    company = s.get("company") or ""
    return s["title"] if not company or company in s["title"] else f"{company} · {s['title']}"


def payload(s: dict) -> dict:
    note, url = s["note"] or "", s["url"] or ""
    description = (note + "\n\n" if note else "") + url if url else note
    return {"title": remote_title(s), "start": s["start_at"], "end": s["end_at"], "all_day": bool(s["all_day"]),
            "location": s["location"] or "", "description": description, "url": url, "remind": s["remind_minutes"],
            "schedule_id": s["id"]}


def local_values(remote: dict, company: str, current: dict | None = None) -> dict:
    """The schedule columns a remote event stands for; ``current`` = the schedule it is linked to, if any."""
    title = remote["title"] or ""
    prefix = f"{company} · "
    if company and title.startswith(prefix):
        title = title[len(prefix):]
    title = (title.strip() or company or "—")[:300]
    note, url = remote["description"] or "", remote["url"] or ""
    if url and note.rstrip().endswith(url):
        note = note.rstrip()[: -len(url)].rstrip()
    start = remote["start"]
    end = remote["end"]
    if remote["all_day"]:
        start = start[:10] + "T00:00:00"
        end = end[:10] + "T00:00:00" if end and end[:10] > start[:10] else None
    elif end and current is not None and current["end_at"] is None and \
            datetime.fromisoformat(end) - datetime.fromisoformat(start) == timedelta(hours=1):
        end = None  # the hour the calendar needs for an event without an end
    elif end and end < start:
        end = None
    remind = remote["remind"]
    if remind is not None:
        remind = max(0, min(int(remind), 60 * 24 * 14))
    return {"title": title, "start_at": start, "end_at": end, "all_day": int(bool(remote["all_day"])),
            "location": (remote["location"] or "")[:300], "note": note[:5000], "url": url[:1000], "remind_minutes": remind}


def differs(s: dict, values: dict) -> bool:
    return any((int(s[k]) if k == "all_day" else s[k]) != v for k, v in values.items())


TYPE_WORDS = [  # guessed type of an imported calendar event, from its title
    ("interview", ("面接", "面试", "interview")),
    ("briefing", ("説明会", "说明会", "宣讲", "セミナー", "seminar", "briefing")),
    ("casual", ("面談", "面谈", "カジュアル", "casual")),
    ("aptitude", ("適性", "适性", "spi", "玉手箱")),
    ("test", ("テスト", "試験", "笔试", "test", "coding")),
    ("internship", ("インターン", "实习", "intern")),
]


def guess_type(title: str) -> str:
    low = title.lower()
    for type_, words in TYPE_WORDS:
        if any(w in low for w in words):
            return type_
    return "other"


CORP_WORDS = re.compile(r"株式会社|（株）|\(株\)|㈱|有限会社|合同会社|inc\.?|co\.,?\s*ltd\.?|ltd\.?|corporation|corp\.?|\s+", re.I)


def norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").lower()


def match_offer(title: str, offers: list[dict]) -> dict | None:
    """The offer whose company the title names: the longest name wins; on a tie an active offer, then the newest."""
    t = CORP_WORDS.sub("", norm(title))
    best = None
    for o in offers:
        core = CORP_WORDS.sub("", norm(o["company"]))
        if len(core) < 2 or core not in t:
            continue
        key = (len(core), o["status"] in ACTIVE_STATUSES, o["updated_at"])
        if best is None or key > best[0]:
            best = (key, o)
    return best[1] if best else None


# ---------- local writes ----------

def apply_remote(db, s: dict, values: dict) -> None:
    values = {**values, "updated_at": now_iso()}
    db.execute(f"UPDATE schedules SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?", [*values.values(), s["id"]])
    sync_event(db, get_schedule(db, s["id"]))


def delete_local(db, schedule_id: int) -> None:
    db.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
    db.execute(f"DELETE FROM events WHERE {EVENT_WHERE}", (schedule_id,))


def import_remote(db, offer: dict, values: dict, title: str) -> dict:
    data = {**values, "type": guess_type(title), "done": 0, "offer_id": offer["id"]}
    data["created_at"] = data["updated_at"] = now_iso()
    sid = db.execute(f"INSERT INTO schedules ({', '.join(data)}) VALUES ({', '.join('?' * len(data))})",
                     list(data.values())).lastrowid
    db.execute("UPDATE offers SET updated_at = ? WHERE id = ?", (data["updated_at"], offer["id"]))
    add_coded_event(db, offer["id"], EVENT_TYPE.get(data["type"], "note"), "events.schedule_added", data["start_at"],
                    {"id": sid, "title": data["title"], "type": data["type"]}, note=data["note"])
    return get_schedule(db, sid)


def save_link(db, provider: str, sid: int, remote: dict, local_updated: str) -> None:
    db.execute(
        "INSERT INTO calendar_links (provider, schedule_id, remote_id, etag, remote_updated, local_updated, synced_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(provider, schedule_id) DO UPDATE SET remote_id = excluded.remote_id,"
        " etag = excluded.etag, remote_updated = excluded.remote_updated, local_updated = excluded.local_updated,"
        " synced_at = excluded.synced_at",
        (provider, sid, remote["id"], remote.get("etag") or "", remote.get("updated"), local_updated, now_iso()))


# ---------- the sync ----------

def sync_calendar(db, provider: str, client=None, now: datetime | None = None) -> dict:
    """One full sync; returns the counters. Commits after every change, so a failure part way keeps what was done."""
    client = client or make_client(db, provider)
    now = now or datetime.now()
    lo = datetime.combine(now.date() - timedelta(days=PAST_DAYS), datetime.min.time())
    hi = datetime.combine(now.date() + timedelta(days=FUTURE_DAYS), datetime.min.time())
    stats = dict.fromkeys(COUNTERS, 0)

    remote_by_id = {e["id"]: e for e in client.list(lo, hi)}
    offers = [dict(r) for r in db.execute("SELECT id, company, status, updated_at FROM offers")]
    company_of = {o["id"]: o["company"] for o in offers}

    def schedules():
        return {r["id"]: dict(r) for r in db.execute(
            "SELECT s.*, o.company FROM schedules s JOIN offers o ON o.id = s.offer_id")}

    def links():
        return {r["schedule_id"]: dict(r) for r in db.execute("SELECT * FROM calendar_links WHERE provider = ?", (provider,))}

    local = schedules()
    linked = links()
    linked_remote = {lk["remote_id"] for lk in linked.values()}

    # events this app wrote but whose link is gone (reconnected, target calendar switched back): link them again
    for ev in remote_by_id.values():
        sid = ev["schedule_id"]
        if ev["id"] not in linked_remote and not ev["cancelled"] and sid in local and sid not in linked:
            save_link(db, provider, sid, {**ev, "etag": ""}, "")  # both "changed": the newer side wins below
            linked[sid] = {"schedule_id": sid, "remote_id": ev["id"], "etag": "", "local_updated": ""}
            linked_remote.add(ev["id"])
    db.commit()

    def settle(sid: int, link: dict) -> None:
        rid = link["remote_id"]
        s = local.get(sid)
        remote = remote_by_id.get(rid)
        if remote is None:  # outside the window, or deleted: ask for it
            remote = client.get(rid)
        elif remote["cancelled"]:
            remote = None
        if s is None:
            if remote is not None:
                client.delete(rid, remote.get("etag", ""))
                stats["pushed_deleted"] += 1
            db.execute("DELETE FROM calendar_links WHERE provider = ? AND schedule_id = ?", (provider, sid))
            db.commit()
            return
        if remote is None:
            log_deleted(db, provider, s)  # listed on the settings page, so a deletion made in the calendar is not silent
            delete_local(db, sid)
            db.execute("DELETE FROM calendar_links WHERE provider = ? AND schedule_id = ?", (provider, sid))
            db.commit()
            stats["pulled_deleted"] += 1
            return
        local_changed = s["updated_at"] != link["local_updated"]
        remote_changed = (remote.get("etag") or "") != link["etag"]
        if not (local_changed or remote_changed):
            return
        values = local_values(remote, s["company"], s)
        if local_changed and remote_changed and differs(s, values):
            stats["conflicts"] += 1
            if (remote.get("updated") or "") > s["updated_at"]:
                local_changed = False
            else:
                remote_changed = False
        if local_changed:
            if differs(s, values):
                remote = client.update(remote, payload(s))
                stats["pushed"] += 1
        elif differs(s, values):
            apply_remote(db, s, values)
            s = local[sid] = {**get_schedule(db, sid), "company": s["company"]}
            stats["pulled"] += 1
        save_link(db, provider, sid, remote, s["updated_at"])
        db.commit()

    for sid, link in list(linked.items()):
        settle(sid, link)

    # calendar events not linked yet: those naming an offer's company come in
    imported = []
    local = schedules()
    linked = links()
    linked_remote = {lk["remote_id"] for lk in linked.values()}
    for ev in remote_by_id.values():
        if ev["id"] in linked_remote or ev["cancelled"] or ev["recurring"] or not ev["start"]:
            continue
        if ev["schedule_id"] is not None:
            continue  # written by this app for a schedule that was deleted here meanwhile: not brought back
        offer = match_offer(ev["title"], offers)
        if offer is None:
            continue
        values = local_values(ev, offer["company"])
        twin = next((s for s in local.values() if s["offer_id"] == offer["id"] and s["id"] not in linked
                     and s["start_at"] == values["start_at"]), None)
        if twin:  # the same appointment was entered on both sides: one link, newer side wins
            save_link(db, provider, twin["id"], {**ev, "etag": ""}, "")
            link = {"schedule_id": twin["id"], "remote_id": ev["id"], "etag": "", "local_updated": ""}
            linked[twin["id"]] = link
            settle(twin["id"], link)
            continue
        s = import_remote(db, offer, values, ev["title"])
        local[s["id"]] = {**s, "company": company_of[offer["id"]]}
        save_link(db, provider, s["id"], ev, s["updated_at"])
        linked[s["id"]] = True
        db.commit()
        stats["pulled_new"] += 1
        imported.append(s["id"])
    notify_schedules(db, imported, provider)  # Slack 通知: one post for all of them

    # schedules in the window not in the calendar yet
    lo_s, hi_s = lo.isoformat(timespec="seconds"), hi.isoformat(timespec="seconds")
    for sid, s in sorted(local.items()):
        if sid in linked or not (lo_s <= s["start_at"] < hi_s):
            continue
        remote = client.create(payload(s))
        save_link(db, provider, sid, remote, s["updated_at"])
        db.commit()
        stats["pushed_new"] += 1
    return stats


# ---------- background job (manual 立即同步, 实时同步, and a calendar_* task in sync_tasks — which the settings page
# offers no way to create) ----------

AUTO_DELAY = 3  # seconds from a change here to the 实时同步 sync, so a burst of changes (and its commit) is one sync


class CalendarJob:
    def __init__(self, provider: str):
        self.provider = provider
        self._lock = threading.Lock()
        self._state = {"state": "idle", "code": "", "params": {}, "started_at": None, "finished_at": None}
        self._timer = None
        self._again = False  # a change came in while a sync ran: sync once more after it
        self._forgotten = False  # the target calendar changed while a sync ran: its result is not shown

    def soon(self) -> None:
        """A schedule changed here: sync in AUTO_DELAY seconds if 实时同步 is on (a later change moves it back)."""
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(AUTO_DELAY, self._auto)
            self._timer.daemon = True
            self._timer.start()

    def _auto(self) -> None:
        db = connect()
        try:
            cfg = get_config(db, self.provider)
        finally:
            db.close()
        if not (cfg.get("auto_sync") and connected(cfg, self.provider) and cfg.get("calendar_id")):
            return
        with self._lock:
            if self._state["state"] == "running":
                self._again = True
                return
        self.start()

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._state)

    def forget(self) -> None:
        """Another target calendar: the last result belonged to the old one, so it is no longer shown."""
        with self._lock:
            if self._state["state"] == "running":
                self._forgotten = True  # the running sync's result is dropped when it ends
            else:
                self._state = {"state": "idle", "code": "", "params": {}, "started_at": None, "finished_at": None}

    def start(self) -> bool:
        """False = a sync of this calendar is running already, or it is not connected / has no target calendar."""
        db = connect()
        try:
            cfg = get_config(db, self.provider)
        finally:
            db.close()
        with self._lock:
            if self._state["state"] == "running":
                return False
            if not connected(cfg, self.provider) or not cfg.get("calendar_id"):
                self._state = {"state": "error", "params": {}, "started_at": now_iso(), "finished_at": now_iso(),
                               "code": "calendar.not_connected" if not connected(cfg, self.provider) else "calendar.no_calendar"}
                return False
            self._state = {"state": "running", "code": "calendar.running", "params": {}, "started_at": now_iso(),
                           "finished_at": None}
        threading.Thread(target=self._run, name=f"calendar-{self.provider}", daemon=True).start()
        return True

    def _run(self) -> None:
        from .caldav import AuthError as CalDavAuthError
        from .google import AuthError as GoogleAuthError
        db = connect()
        try:
            synced = get_config(db, self.provider).get("calendar_id")
            stats = sync_calendar(db, self.provider)
            cfg = get_config(db, self.provider)
            if cfg.get("calendar_id") == synced:  # not when another calendar was picked meanwhile
                cfg["last_synced_at"] = now_iso()
                save_config(db, self.provider, cfg)
                db.commit()
            state = {"state": "done", "code": "calendar.done", "params": stats}
        except (GoogleAuthError, CalDavAuthError):
            traceback.print_exc()
            state = {"state": "error", "code": "calendar.auth_failed", "params": {}}
        except Exception as e:  # noqa: BLE001  (shown on the settings page)
            traceback.print_exc()
            state = {"state": "error", "code": "calendar.failed", "params": {"error": str(e)[:300]}}
        finally:
            db.close()
        with self._lock:
            if self._forgotten:
                self._state = {"state": "idle", "code": "", "params": {}, "started_at": None, "finished_at": None}
            else:
                self._state.update(state, finished_at=now_iso())
            self._forgotten = False
            again, self._again = self._again, False
        if again:
            self.soon()


JOBS = {p: CalendarJob(p) for p in PROVIDERS}


def schedules_changed() -> None:
    """Called where schedules are added / edited / deleted in the app (not by a sync itself)."""
    for job in JOBS.values():
        job.soon()
