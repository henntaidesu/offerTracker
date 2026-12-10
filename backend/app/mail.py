"""邮件: reads the Gmail inbox (IMAP + an app password), lets every mail be assigned to a company (offer), sends mail (new
ones, replies, forwards; the queue is outbox.py) through Gmail SMTP, and keeps 已读 / 归档 / 删除 in step with Gmail
(gmail_sync.py)."""
import base64
import binascii
import json
import mimetypes
import re
import sqlite3
import threading
import traceback
from email.headerregistry import Address
from email.utils import getaddresses, parseaddr
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .database import connect, get_db, now_iso, save_settings
from .gmail_sync import active as gmail_active
from .gmail_sync import before_change, kick, pull
from .mail_match import auto_assign
from .mail_reply import compose, draft_of, from_name, real_id, references, with_headers
from .mailbox import (MailError, fetch_new, find_message, inbox_state, open_all_mail, open_box, open_inbox, read_attachments,
                      scan_reply_headers, send_mail, special_box)
from .mailbox import connect as imap_connect
from .schemas import MailExcludeIn, MailPatch
from .slack import notify_mails
from .sync.base import get_login

router = APIRouter(prefix="/api/mail")

SOURCE = "gmail"  # the login lives in the settings table as login_gmail_email / login_gmail_password
# settings key: JSON {validity, uid, at} = where the last completed fetch got to (the inbox's UIDVALIDITY, its highest UID,
# when it finished). Without it the first fetch has not been done; a stopped or failed fetch does not move it.
CURSOR = "mail_cursor"
LAST_ERROR = "mail_last_error"  # why the last fetch failed ({code, params, at}); removed once a fetch goes through
# true once the mails stored before Reply-To / References / Gmail's id were kept got them from the inbox (MailFetch._backfill)
HEADERS_DONE = "mail_gm_scan_done"
SENT_CURSOR = "mail_sent_cursor"  # like CURSOR, for Gmail's 已发送
LIST_COLS = ("e.id, e.offer_id, o.company, o.position, e.assigned_by, e.ignored, e.excluded, e.unread, e.sent, e.archived, e.sender_name,"
             " e.sender_addr, e.to_addr, e.attachments, e.subject, substr(e.body, 1, 200) AS snippet, e.sent_at")
FROM = "FROM emails e LEFT JOIN offers o ON o.id = e.offer_id"
VIEWS = {  # the tabs of the mail page; a mail of an excluded sender is only in 已剔除, one sent from here only in 已发送 / 已分配 / 全部;
    # an archived one (归档, here or in Gmail) is dealt with: not among those waiting to be assigned
    "unassigned": "e.offer_id IS NULL AND e.ignored = 0 AND e.excluded = 0 AND e.sent = 0 AND e.archived = 0",
    "assigned": "e.offer_id IS NOT NULL",
    "ignored": "e.ignored = 1 AND e.excluded = 0",
    "excluded": "e.excluded = 1",
    "all": "e.excluded = 0",
    "sent": "e.sent = 1",
}
OUTBOX_VIEWS = {"drafts": ("draft", "failed"), "scheduled": ("pending", "sending")}  # outbox statuses of the 草稿 / 定时 tabs
ATTACH_LIMIT = 25 * 1024 * 1024  # Gmail's limit for the files of one mail
NO_REPLY_RE = re.compile(r"no-?reply|do-?not-?reply|mailer-daemon|postmaster", re.I)


def mail_dict(row) -> dict:
    out = dict(row)
    for key in ("ignored", "excluded", "unread", "sent", "archived"):
        out[key] = bool(out[key])
    out["attachments"] = json.loads(out["attachments"]) if out.get("attachments") else []
    return out


def mail_counts(db: sqlite3.Connection) -> dict:
    counts = {v: db.execute(f"SELECT COUNT(*) FROM emails e WHERE {where}").fetchone()[0] for v, where in VIEWS.items()}
    # unread: the same tabs, counting only what has not been opened yet
    counts["unread"] = {v: db.execute(f"SELECT COUNT(*) FROM emails e WHERE ({where}) AND e.unread = 1").fetchone()[0]
                        for v, where in VIEWS.items()}
    # 草稿 / 定时: mails of the outbox (outbox.py), the AI replies of the company pages included
    for view, statuses in OUTBOX_VIEWS.items():
        counts[view] = db.execute(f"SELECT COUNT(*) FROM outbox WHERE kind = 'mail' AND status IN ({','.join('?' * len(statuses))})",
                                  statuses).fetchone()[0]
    return counts


def offer_mails(db: sqlite3.Connection, offer_id: int) -> list[dict]:
    """The mails assigned to an offer, newest first (the 邮件 tab of the offer page)."""
    rows = db.execute(f"SELECT {LIST_COLS} {FROM} WHERE e.offer_id = ? ORDER BY e.sent_at DESC, e.id DESC", (offer_id,))
    return [mail_dict(r) for r in rows]


def fetch_mail(db: sqlite3.Connection, mail_id: int) -> dict:
    row = db.execute(f"SELECT e.*, o.company, o.position {FROM} WHERE e.id = ?", (mail_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.mail_not_found"})
    return mail_dict(row)


def require_login(db: sqlite3.Connection) -> dict:
    login = get_login(db, SOURCE)
    if not login.get("email") or not login.get("password"):
        raise HTTPException(400, detail={"code": "errors.mail_not_configured"})
    return login


# mailbox providers everyone uses: excluding the whole domain would cut off everybody, so only addresses can be excluded
GENERIC_DOMAINS = ("gmail.com", "googlemail.com", "yahoo.co.jp", "yahoo.com", "outlook.com", "outlook.jp", "hotmail.com",
                   "hotmail.co.jp", "live.com", "live.jp", "icloud.com", "me.com", "docomo.ne.jp", "ezweb.ne.jp",
                   "softbank.ne.jp", "i.softbank.jp", "au.com", "nifty.com", "proton.me", "protonmail.com", "qq.com", "163.com")
ADDRESS_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DOMAIN_RE = re.compile(r"^@[^@\s]+\.[^@\s]+$")


def normalize_pattern(value: str) -> str:
    """'Name <a@b.c>' / 'A@B.c' / '@b.c' / 'b.c' -> 'a@b.c' or '@b.c'; anything else is refused."""
    addr = parseaddr(value)[1] or value
    p = addr.strip().lower()
    if p and "@" not in p:
        p = "@" + p  # a bare host
    if DOMAIN_RE.match(p):
        if p[1:] in GENERIC_DOMAINS:
            raise HTTPException(422, detail={"code": "errors.mail_generic_domain", "params": {"domain": p[1:]}})
        return p
    if ADDRESS_RE.match(p):
        return p
    raise HTTPException(422, detail={"code": "errors.mail_exclude_invalid"})


def is_excluded(addr: str, patterns) -> bool:
    """Is a sender address covered by an exclusion ('@host' also covers the subdomains of host)?"""
    addr = (addr or "").lower()
    domain = addr.rpartition("@")[2]
    for p in patterns:
        if p.startswith("@"):
            if domain == p[1:] or domain.endswith("." + p[1:]):
                return True
        elif addr == p:
            return True
    return False


def excluded_patterns(db: sqlite3.Connection) -> list[str]:
    return [r["pattern"] for r in db.execute("SELECT pattern FROM mail_excluded")]


def excluded_info(db: sqlite3.Connection) -> dict:
    items = [dict(r) for r in db.execute("SELECT pattern, created_at FROM mail_excluded ORDER BY created_at DESC, pattern")]
    return {"items": items, "generic_domains": sorted(GENERIC_DOMAINS)}


def in_chunks(db: sqlite3.Connection, sql: str, ids: list[int]) -> None:
    """Runs sql with an `IN (…)` of ids, a few hundred at a time (sql has one {marks} placeholder)."""
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        db.execute(sql.format(marks=",".join("?" * len(part))), part)


def apply_exclusions(db: sqlite3.Connection) -> dict:
    """Brings the `excluded` flag of every stored mail in line with the list of excluded senders.

    A mail of an excluded sender is flagged and loses its company (the matcher's guess: it was never confirmed); one that
    is no longer covered gets back among the undecided. A mail the user assigned to a company by hand is exempt.
    Returns how many mails were flagged / unflagged. The caller commits."""
    patterns = excluded_patterns(db)
    flag, unflag = [], []
    for r in db.execute("SELECT id, sender_addr, excluded, offer_id, assigned_by, sent FROM emails"):
        covered = is_excluded(r["sender_addr"], patterns) and not r["sent"] \
            and not (r["offer_id"] is not None and r["assigned_by"] == "manual")
        if covered and not r["excluded"]:
            flag.append(r["id"])
        elif not covered and r["excluded"]:
            unflag.append(r["id"])
    in_chunks(db, "UPDATE emails SET excluded = 1, offer_id = NULL, assigned_by = '' WHERE id IN ({marks})", flag)
    in_chunks(db, "UPDATE emails SET excluded = 0 WHERE id IN ({marks})", unflag)
    return {"flagged": len(flag), "unflagged": len(unflag)}


def read_last_error(db: sqlite3.Connection) -> dict | None:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (LAST_ERROR,)).fetchone()
    return json.loads(row["value"]) if row else None


def record_error(code: str, params: dict) -> None:
    """Keeps why a fetch failed, so a scheduled run that failed with nobody watching still shows on the settings page."""
    db = connect()
    try:
        save_settings(db, {LAST_ERROR: {"code": code, "params": params, "at": now_iso()}})
        db.commit()
    finally:
        db.close()


def read_cursor(db: sqlite3.Connection) -> dict | None:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (CURSOR,)).fetchone()
    return json.loads(row["value"]) if row else None


def read_setting(db: sqlite3.Connection, key: str):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None


def read_flag(db: sqlite3.Connection, key: str) -> bool:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return bool(row and json.loads(row["value"]))


class MailFetch:
    """Background run: connect, read the mails of the inbox, store the new ones, then assign what can be.

    mode "first" reads the whole inbox; "new" only what came after the last completed fetch."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._state = {"state": "idle", "code": "", "params": {}, "result": None, "started_at": None, "finished_at": None}

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._state)

    def start(self, mode: str) -> bool:
        with self._lock:
            if self._state["state"] == "running":
                return False
            self._cancel.clear()
            self._state = {"state": "running", "code": "mail.connecting", "params": {}, "result": None,
                           "started_at": now_iso(), "finished_at": None}
        threading.Thread(target=self._run, args=(mode,), daemon=True).start()
        return True

    def cancel(self) -> None:
        self._cancel.set()  # _run notices between two batches

    def _set(self, **kw) -> None:
        with self._lock:
            self._state.update(kw)

    def _fail(self, code: str, params: dict) -> None:
        self._set(state="error", code=code, params=params, finished_at=now_iso())
        try:
            record_error(code, params)
        except sqlite3.Error:
            pass

    def _backfill(self, db: sqlite3.Connection, imap, top: int) -> int | None:
        """Once: Gmail's id, Reply-To / References / To / Cc of the mails stored before they were kept, read from the inbox
        (headers only). What is not in the inbox any more is looked up in Gmail when it is first answered or changed
        (mail_reply.with_headers, gmail_sync.locate). Returns top, or None when cancelled."""
        wanted = {r[0] for r in db.execute("SELECT message_id FROM emails WHERE gm_id IS NULL AND sent = 0")}
        if wanted:
            found = scan_reply_headers(imap, wanted, cancelled=self._cancel.is_set,
                                       on_scan=lambda done, total: self._set(code="mail.headers", params={"done": done, "total": total}))
            if found is None:
                return None
            for mid, h in found.items():
                db.execute("UPDATE emails SET gm_id = ?, reply_to = COALESCE(reply_to, ?), refs = COALESCE(refs, ?),"
                           " to_addr = CASE WHEN to_addr = '' THEN ? ELSE to_addr END,"
                           " cc_addr = CASE WHEN cc_addr = '' THEN ? ELSE cc_addr END WHERE message_id = ?",
                           (h["gm_id"], h["reply_to"], h["refs"], h["to_addr"], h["cc_addr"], mid))
        save_settings(db, {HEADERS_DONE: True})
        db.commit()
        return top

    def _sent(self, db: sqlite3.Connection, imap) -> int | None:
        """Reads Gmail's 已发送 (what the user wrote in Gmail itself, the mails sent from here too): stored as sent mails of
        their company (已发送, the company's timeline) and what the AI learns the user's way of writing from (mail_style.py).
        Only what came after the last read, like the inbox. Returns its highest UID, or None when stopped."""
        box = special_box(imap, b"\\Sent")
        if box is None:
            return 0
        validity = open_box(imap, box)
        cursor = read_setting(db, SENT_CURSOR)
        after = cursor["uid"] if cursor and cursor["validity"] == validity else None
        known = {r[0] for r in db.execute("SELECT message_id FROM emails UNION SELECT message_id FROM gmail_trash")}
        name = from_name(db)

        def save(mails: list[dict]) -> None:
            fetched = now_iso()
            for m in mails:
                db.execute(
                    "INSERT OR IGNORE INTO emails (message_id, sent, sender_name, sender_addr, to_addr, cc_addr, reply_to, refs, subject,"
                    " body, attachments, sent_at, fetched_at, unread, gm_id) VALUES (:message_id, 1, :sender_name, :sender_addr,"
                    " :to_addr, :cc_addr, :reply_to, :refs, :subject, :body, :attachments, :sent_at, :fetched_at, 0, :gm_id)",
                    {**m, "sender_name": m["sender_name"] or name, "fetched_at": fetched})
            db.commit()

        top = fetch_new(imap, after, known, save, cancelled=self._cancel.is_set,
                        on_progress=lambda done, total: self._set(code="mail.sent_fetching", params={"done": done, "total": total}),
                        on_scan=lambda done, total: self._set(code="mail.sent_scanning", params={"done": done, "total": total}))
        if top is not None:
            save_settings(db, {SENT_CURSOR: {"validity": validity, "uid": top, "at": now_iso()}})
            db.commit()
        return top

    def _run(self, mode: str) -> None:
        db = connect()
        imap = None
        added = 0
        fresh = []  # message_ids of the new mails Slack is told about
        try:
            login = get_login(db, SOURCE)
            if not login.get("email") or not login.get("password"):
                raise MailError("errors.mail_not_configured")
            cursor = read_cursor(db)
            if mode == "new" and cursor is None:
                raise MailError("errors.mail_first_required")
            # a mail deleted here that is still on its way to the Gmail trash is not stored again
            known = {r[0] for r in db.execute("SELECT message_id FROM emails UNION SELECT message_id FROM gmail_trash")}
            synced = gmail_active(db)
            patterns = excluded_patterns(db)
            imap = imap_connect(login["email"], login["password"])
            validity = open_inbox(imap)
            # UIDs only mean something while UIDVALIDITY is unchanged; if the inbox was rebuilt, read it all again
            # (cheap: the mails already stored are recognised by Message-ID and not downloaded)
            after = cursor["uid"] if mode == "new" and cursor["validity"] == validity else None
            self._set(code="mail.reading_all" if after is None else "mail.reading")

            def read_state(m: dict) -> dict:
                if synced:  # 已读 as in Gmail; the mail is in the inbox
                    return {"unread": int(not m["seen"]), "gm_seen": int(m["seen"]), "gm_inbox": 1}
                # without sync: what the first fetch stores is read; afterwards, a mail above the last fetch's highest UID is new
                return {"unread": int(cursor is not None and cursor["validity"] == validity and m["uid"] > cursor["uid"]),
                        "gm_seen": None, "gm_inbox": None}

            def save(mails: list[dict]) -> None:
                nonlocal added
                fetched = now_iso()
                for m in mails:
                    row = {**m, "fetched_at": fetched, "excluded": int(is_excluded(m["sender_addr"], patterns)), **read_state(m)}
                    inserted = db.execute(
                        "INSERT OR IGNORE INTO emails (message_id, sender_name, sender_addr, to_addr, cc_addr, reply_to, refs, subject,"
                        " body, attachments, sent_at, fetched_at, excluded, unread, gm_id, gm_seen, gm_inbox) VALUES (:message_id,"
                        " :sender_name, :sender_addr, :to_addr, :cc_addr, :reply_to, :refs, :subject, :body, :attachments, :sent_at,"
                        " :fetched_at, :excluded, :unread, :gm_id, :gm_seen, :gm_inbox)",
                        # a mail of an excluded sender is stored too, flagged, so that 已剔除 is complete and taking the sender
                        # off the list brings every mail back, the ones that arrived meanwhile included
                        row,
                    ).rowcount
                    added += inserted
                    # Slack 通知: what arrived since the last fetch, unread, not of an excluded sender (not the first fetch's inbox)
                    if inserted and cursor is not None and row["unread"] and not row["excluded"]:
                        fresh.append(m["message_id"])
                db.commit()  # each batch is kept even if a later one fails or the run is cancelled

            top = fetch_new(
                imap, after, known, save,
                on_progress=lambda done, total: self._set(code="mail.fetching", params={"done": done, "total": total}),
                cancelled=self._cancel.is_set,
                on_scan=lambda done, total: self._set(code="mail.scanning", params={"done": done, "total": total}),
            )
            if top is not None and not read_flag(db, HEADERS_DONE):
                top = self._backfill(db, imap, top)
            if top is not None and synced:  # 已读 / 归档 done in Gmail since the last fetch come here
                self._set(code="mail.syncing", params={})
                pull(db, inbox_state(imap))
            if top is not None:  # the inbox is done: a stop while 已发送 is read does not read it again
                save_settings(db, {CURSOR: {"validity": validity, "uid": top, "at": now_iso()}})
                db.commit()
                top = self._sent(db, imap)
            assigned = auto_assign(db)
            db.commit()
            notify_mails(db, fresh)  # after the assignment, so the post names their company
            kick()  # labels of the mails just assigned, changes made here while Gmail could not be reached
            result = {"added": added, "assigned": assigned}
            if top is None:  # stopped: the cursor stays, so the next fetch starts from the same place and carries on
                self._set(state="cancelled", code="mail.cancelled", params=result, result=result, finished_at=now_iso())
            else:
                db.execute("DELETE FROM settings WHERE key = ?", (LAST_ERROR,))
                db.commit()
                self._set(state="done", code="mail.done" if added else "mail.done_none", params=result, result=result,
                          finished_at=now_iso())
            from .mail_style import learn_soon  # mail_style imports outbox, which imports this module
            learn_soon()  # the user's own mails just read may teach the AI how they write
        except MailError as e:
            self._fail(e.code, e.params)
        except Exception as e:  # noqa: BLE001  a dropped connection, a timeout, a refused command: the page has to learn the run is over
            self._fail("mail.failed", {"error": str(e)})
        finally:
            db.close()
            if imap is not None:
                try:
                    imap.logout()
                except Exception:  # noqa: BLE001
                    pass


mail_fetch = MailFetch()


# ---------- fetching ----------

def fetch_info(db: sqlite3.Connection) -> dict:
    """The run's state plus what the page needs to pick its buttons: has the first fetch been done, and when did the last end."""
    cursor = read_cursor(db)
    return {**mail_fetch.snapshot(), "first_done": cursor is not None, "last_fetched_at": cursor["at"] if cursor else None,
            "last_error": read_last_error(db)}


@router.get("/fetch")
def fetch_status(db: sqlite3.Connection = Depends(get_db)):
    return fetch_info(db)


@router.post("/fetch", status_code=202)
def fetch_start(mode: Literal["first", "new"] = "new", db: sqlite3.Connection = Depends(get_db)):
    """mode=first reads the whole inbox (again, if it was read before); mode=new what came after the last fetch."""
    require_login(db)
    if mode == "new" and read_cursor(db) is None:
        raise HTTPException(409, detail={"code": "errors.mail_first_required"})
    if not mail_fetch.start(mode):
        raise HTTPException(409, detail={"code": "errors.mail_running"})
    return fetch_info(db)


@router.delete("/fetch")
def fetch_cancel(db: sqlite3.Connection = Depends(get_db)):
    mail_fetch.cancel()
    return fetch_info(db)


@router.post("/test")
def test_login(db: sqlite3.Connection = Depends(get_db)):
    """Logs in with the saved address and app password, to tell right away whether they work."""
    login = require_login(db)
    try:
        imap = imap_connect(login["email"], login["password"])
    except MailError as e:
        raise HTTPException(502, detail={"code": e.code, "params": e.params})
    try:
        imap.logout()
    except Exception:  # noqa: BLE001
        pass
    db.execute("DELETE FROM settings WHERE key = ?", (LAST_ERROR,))  # the login works again: the old failure no longer says anything
    db.commit()
    return {"ok": True}


@router.post("/read")
def read_all(view: str = "all", offer_id: int | None = None, q: str | None = None, db: sqlite3.Connection = Depends(get_db)):
    """Marks every unread mail of a tab (of one company, with offer_id; matching the search q, as the list shows them) as read."""
    where = [VIEWS.get(view, VIEWS["all"]), "e.unread = 1"]
    params: list = []
    if offer_id is not None:
        where.append("e.offer_id = ?")
        params.append(offer_id)
    if q:
        where.append("(e.subject LIKE ? OR e.sender_name LIKE ? OR e.sender_addr LIKE ? OR e.to_addr LIKE ? OR e.cc_addr LIKE ?"
                     " OR e.body LIKE ?)")
        params += [f"%{q}%"] * 6
    ids = f"id IN (SELECT e.id {FROM} WHERE {' AND '.join(where)})"
    before_change(db, ids, params)
    marked = db.execute(f"UPDATE emails SET unread = 0 WHERE {ids}", params).rowcount
    db.commit()
    kick()  # read in Gmail too
    return {"marked": marked, "counts": mail_counts(db)}


# ---------- excluded senders ----------

@router.get("/excluded")
def list_excluded(db: sqlite3.Connection = Depends(get_db)):
    return excluded_info(db)


@router.post("/excluded", status_code=201)
def add_excluded(payload: MailExcludeIn, db: sqlite3.Connection = Depends(get_db)):
    """Leaves a sender out: every stored mail of it (and every later one) moves to 已剔除, nothing is deleted.
    `moved` = how many stored mails moved now. Mails in a company by the user's hand stay there."""
    pattern = normalize_pattern(payload.pattern)
    db.execute("INSERT OR IGNORE INTO mail_excluded (pattern, created_at) VALUES (?, ?)", (pattern, now_iso()))
    moved = apply_exclusions(db)["flagged"]
    db.commit()
    kick()  # an excluded mail leaves its company: its label goes
    return {**excluded_info(db), "pattern": pattern, "moved": moved, "counts": mail_counts(db)}


@router.delete("/excluded")
def remove_excluded(pattern: str, db: sqlite3.Connection = Depends(get_db)):
    """Takes a sender off the list: its mails come back out of 已剔除 (and the matcher looks at them again).
    `restored` = how many."""
    if db.execute("DELETE FROM mail_excluded WHERE pattern = ?", (pattern.strip().lower(),)).rowcount == 0:
        raise HTTPException(404, detail={"code": "errors.mail_exclude_not_found"})
    restored = apply_exclusions(db)["unflagged"]
    auto_assign(db)
    db.commit()
    kick()
    return {**excluded_info(db), "restored": restored, "counts": mail_counts(db)}


# ---------- writing ----------

def address_list(value: str) -> str:
    """'a@b; Name <c@d>' -> 'a@b, Name <c@d>' ('' when empty); 422 naming the first entry that is not an address."""
    # one comma between entries: the strict parser of newer Pythons refuses the whole list for a stray one (a@b, , c@d,)
    value = re.sub(r"\s*[,;\n][\s,;]*", ", ", value).strip(" ,")
    out = []
    for name, addr in getaddresses([value]):
        name, addr = name.strip(), addr.strip()
        if not name and not addr:
            if value:  # the parser gives ('', '') for a list it cannot read
                raise HTTPException(422, detail={"code": "errors.mail_bad_address", "params": {"addr": value}})
            continue
        try:
            if not ADDRESS_RE.match(addr):
                raise ValueError(addr)
            out.append(str(Address(display_name=name, addr_spec=addr)) if name else addr)
        except (ValueError, IndexError):  # Address refuses what the pattern lets through, like a@b..c
            raise HTTPException(422, detail={"code": "errors.mail_bad_address", "params": {"addr": addr or name}})
    return ", ".join(out)


@router.get("/contacts")
def contacts(db: sqlite3.Connection = Depends(get_db)):
    """Addresses to suggest while a receiver is typed: who wrote (excluded senders and no-reply senders left out) and who
    was written to, the most used first."""
    mine = (get_login(db, SOURCE).get("email") or "").strip().lower()
    found: dict[str, dict] = {}

    def add(name: str, addr: str, weight: int) -> None:
        addr = addr.strip().lower()
        if not ADDRESS_RE.match(addr) or addr == mine or NO_REPLY_RE.search(addr):
            return
        c = found.setdefault(addr, {"name": "", "addr": addr, "n": 0})
        c["name"] = c["name"] or name.strip()
        c["n"] += weight

    for r in db.execute("SELECT sender_name, sender_addr FROM emails WHERE sent = 0 AND excluded = 0 ORDER BY sent_at DESC"):
        add(r["sender_name"], r["sender_addr"], 1)
    for r in db.execute("SELECT to_addr, cc_addr, bcc_addr FROM emails WHERE sent = 1 ORDER BY sent_at DESC"):
        for name, addr in getaddresses([v for v in (r["to_addr"], r["cc_addr"], r["bcc_addr"]) if v]):
            add(name, addr, 3)  # someone written to is more likely to be written to again
    return sorted(found.values(), key=lambda c: -c["n"])[:1000]


def decode_files(attachments) -> list[tuple[str, str, bytes]]:
    """[{name, type, data (base64)}] as sent by a page -> (file name, MIME type, content); 422 for one that is not base64."""
    files = []
    for a in attachments:
        try:
            data = base64.b64decode(a.data, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, detail={"code": "errors.mail_attachment_invalid", "params": {"name": a.name}})
        files.append((a.name, a.type or mimetypes.guess_type(a.name)[0] or "application/octet-stream", data))
    return files


def check_size(files: list[tuple[str, str, bytes]]) -> None:
    if sum(len(f[2]) for f in files) > ATTACH_LIMIT:
        raise HTTPException(422, detail={"code": "errors.mail_attachments_too_big", "params": {"mb": ATTACH_LIMIT // 1024 // 1024}})


def send_and_store(db: sqlite3.Connection, login: dict, *, to: str, cc: str, bcc: str, subject: str, body: str,
                   ref: dict | None, kind: str, quote: bool, files: list, offer_id: int | None,
                   html: str = "") -> tuple[int | None, int | None]:
    """Sends a mail as Gmail's web client does (mail_reply.py): kind 'reply' answers ref (threaded, ref quoted under the
    text when quote), 'forward' forwards it, 'new' is a mail of its own; html = the text as rich text. Raises MailError
    when it did not go out. The sent mail is stored (已发送) in offer_id's company, else the one the matcher finds; returns
    (its id, its company). The caller commits."""
    mine = login["email"].strip().lower()
    name = from_name(db)
    if ref is not None:
        ref = with_headers(db, ref)
    text, html_ = compose(body, ref if ref is not None and quote and kind in ("reply", "forward") else None, kind, mine, name,
                          own_html=html)
    in_reply_to = real_id(ref["message_id"]) if ref is not None and kind == "reply" else ""
    refs = references(ref) if in_reply_to else ""
    message_id = send_mail(login["email"], login["password"], to, subject, text, in_reply_to, cc=cc, bcc=bcc,
                           attachments=files, references=refs, html=html_, from_name=name)
    now = now_iso()
    attached = json.dumps([{"name": n, "size": len(d)} for n, _, d in files], ensure_ascii=False) if files else ""
    try:  # the mail is out by now: failing to keep the copy must not make it look unsent
        mail_id = db.execute(
            "INSERT OR IGNORE INTO emails (message_id, offer_id, assigned_by, sent, sender_name, sender_addr, to_addr, cc_addr,"
            " bcc_addr, reply_to, refs, subject, body, attachments, sent_at, fetched_at, unread)"
            " VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, 0)",
            (message_id, offer_id, "manual" if offer_id is not None else "", name, mine, to, cc, bcc, refs, subject, text,
             attached, now, now),
        ).lastrowid
        if offer_id is None:
            auto_assign(db)
        return mail_id, db.execute("SELECT offer_id FROM emails WHERE id = ?", (mail_id,)).fetchone()["offer_id"]
    except sqlite3.Error:
        traceback.print_exc()
        return None, offer_id


def original_files(db: sqlite3.Connection, login: dict, mail: dict) -> list[tuple[str, str, bytes]]:
    """The files attached to a stored mail, read from Gmail (they are not kept here); 502 when Gmail no longer has it."""
    imap = None
    try:
        imap = imap_connect(login["email"], login["password"])
        open_all_mail(imap)
        uid = find_message(imap, real_id(mail["message_id"])) if real_id(mail["message_id"]) else None
        if uid is None:
            raise MailError("errors.mail_gone")
        return read_attachments(imap, uid)
    except MailError as e:
        raise HTTPException(502, detail={"code": e.code, "params": e.params})
    except Exception as e:  # noqa: BLE001  a dropped connection, a refused command
        raise HTTPException(502, detail={"code": "errors.mail_fetch_failed", "params": {"error": str(e)}})
    finally:
        if imap is not None:
            try:
                imap.logout()
            except Exception:  # noqa: BLE001
                pass


# ---------- the mails ----------

@router.get("")
def list_mail(
    view: str = "unassigned",
    offer_id: int | None = None,
    q: str | None = None,
    full: bool = False,  # with the text of each mail (the company page's timeline cuts the conversations out of it)
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: sqlite3.Connection = Depends(get_db),
):
    where = [VIEWS.get(view, VIEWS["unassigned"])]
    params: list = []
    if offer_id is not None:
        where.append("e.offer_id = ?")
        params.append(offer_id)
    if q:
        where.append("(e.subject LIKE ? OR e.sender_name LIKE ? OR e.sender_addr LIKE ? OR e.to_addr LIKE ? OR e.cc_addr LIKE ?"
                     " OR e.body LIKE ?)")
        params += [f"%{q}%"] * 6
    clause = " AND ".join(where)
    total = db.execute(f"SELECT COUNT(*) {FROM} WHERE {clause}", params).fetchone()[0]
    rows = db.execute(
        f"SELECT {LIST_COLS}{', e.body' if full else ''} {FROM} WHERE {clause} ORDER BY e.sent_at DESC, e.id DESC LIMIT ? OFFSET ?",
        [*params, limit, offset],
    )
    return {"items": [mail_dict(r) for r in rows], "total": total, "counts": mail_counts(db)}


@router.get("/{mail_id}")
def get_mail(mail_id: int, db: sqlite3.Connection = Depends(get_db)):
    return fetch_mail(db, mail_id)


@router.get("/{mail_id}/compose")
def compose_info(mail_id: int, mode: Literal["reply", "replyAll", "forward"] = "reply", db: sqlite3.Connection = Depends(get_db)):
    """What the writing dialog opens with to answer / forward a mail, worked out as Gmail does (mail_reply.draft_of):
    to, cc, subject, the quote that goes under the text, whether 全部回复 reaches more people, from."""
    return draft_of(db, with_headers(db, fetch_mail(db, mail_id)), mode)


@router.get("/{mail_id}/attachments/{index}")
def download_attachment(mail_id: int, index: int, db: sqlite3.Connection = Depends(get_db)):
    """One file attached to a mail (index in its attachments list), read from Gmail: only the names are kept here."""
    mail = fetch_mail(db, mail_id)
    files = original_files(db, require_login(db), mail)
    if not 0 <= index < len(files):
        raise HTTPException(404, detail={"code": "errors.mail_attachment_not_found"})
    name, mime, data = files[index]
    disposition = f"attachment; filename*=UTF-8''{quote(name or f'attachment-{index + 1}')}"
    return Response(content=data, media_type=mime or "application/octet-stream", headers={"Content-Disposition": disposition})


@router.post("/{mail_id}/unexclude")
def unexclude_mail(mail_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Takes the sender of a mail off the excluded list (every entry that covers it, the address and its domain alike):
    all that sender's mails come back out of 已剔除. `patterns` = the entries removed, `restored` = how many mails."""
    mail = fetch_mail(db, mail_id)
    covering = [p for p in excluded_patterns(db) if is_excluded(mail["sender_addr"], [p])]
    in_chunks(db, "DELETE FROM mail_excluded WHERE pattern IN ({marks})", covering)
    restored = apply_exclusions(db)["unflagged"]
    auto_assign(db)
    db.commit()
    kick()
    return {**excluded_info(db), "patterns": covering, "restored": restored, "counts": mail_counts(db)}


@router.patch("/{mail_id}")
def update_mail(mail_id: int, payload: MailPatch, db: sqlite3.Connection = Depends(get_db)):
    """Assign to a company (offer_id), take out of one (offer_id null), ignore, mark read / unread, archive (归档: out of the
    Gmail inbox) or back to the inbox. A decision made here is final: the matcher never touches the mail again, and a mail
    decided on counts as read. 已读 / 归档 / the company label reach Gmail (gmail_sync.py).
    `matched` = other mails of the same sender the new assignment let the matcher place in the same company."""
    fetch_mail(db, mail_id)
    changes = payload.model_dump(exclude_unset=True)
    before_change(db, "id = ?", (mail_id,))
    if changes.get("read") is not None:
        db.execute("UPDATE emails SET unread = ? WHERE id = ?", (0 if changes["read"] else 1, mail_id))
    if changes.get("archived") is not None:
        db.execute("UPDATE emails SET archived = ? WHERE id = ?", (int(changes["archived"]), mail_id))
    if changes.get("ignored"):
        offer_id, ignored, by = None, 1, "manual"
    elif "offer_id" in changes:
        offer_id, ignored, by = changes["offer_id"], 0, "manual"
        if offer_id is not None and db.execute("SELECT 1 FROM offers WHERE id = ?", (offer_id,)).fetchone() is None:
            raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    elif "ignored" in changes:  # un-ignored: back among the undecided
        offer_id, ignored, by = None, 0, ""
    else:  # only read / unread / archived
        db.commit()
        kick()
        return {"mail": fetch_mail(db, mail_id), "matched": 0, "counts": mail_counts(db)}
    # putting a mail into a company by hand lifts it out of 已剔除 (a decision of the user beats the sender's exclusion)
    db.execute("UPDATE emails SET offer_id = ?, ignored = ?, assigned_by = ?, unread = 0,"
               " excluded = CASE WHEN ? IS NULL THEN excluded ELSE 0 END WHERE id = ?", (offer_id, ignored, by, offer_id, mail_id))
    matched = 0
    if offer_id is not None:  # mails from the same address follow; matched counts only those that joined this company
        same = ("SELECT COUNT(*) FROM emails WHERE offer_id = ? AND id != ?"
                " AND sender_addr = (SELECT sender_addr FROM emails WHERE id = ?)")
        before = db.execute(same, (offer_id, mail_id, mail_id)).fetchone()[0]
        auto_assign(db)
        matched = db.execute(same, (offer_id, mail_id, mail_id)).fetchone()[0] - before
    db.commit()
    kick()
    return {"mail": fetch_mail(db, mail_id), "matched": matched, "counts": mail_counts(db)}


@router.delete("/{mail_id}")
def delete_mail(mail_id: int, db: sqlite3.Connection = Depends(get_db)):
    """删除: the mail goes to the Gmail trash (with sync on; gmail_sync.py) and is removed here, from its company too."""
    mail = fetch_mail(db, mail_id)
    if gmail_active(db):
        db.execute("INSERT OR IGNORE INTO gmail_trash (message_id, gm_id, created_at) VALUES (?, ?, ?)",
                   (mail["message_id"], mail["gm_id"], now_iso()))
    db.execute("DELETE FROM emails WHERE id = ?", (mail_id,))
    db.commit()
    kick()
    return {"counts": mail_counts(db)}
