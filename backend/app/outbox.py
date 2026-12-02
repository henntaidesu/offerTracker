"""回复: an AI draft for a mail / message of a company, and the queue that sends the replies the user confirmed.

A reply goes out at once or at a set time. A mail is sent through Gmail SMTP (the login of the 邮件 page); a message is typed
into the company's chat on OfferBox / TechOffer by Chrome (sync/send_message.py). A background thread sends what is due, also
what became due while the app was closed. A send is never repeated by itself: one that was cut off or could not be confirmed is
marked failed, because it may have gone out already.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import traceback
from datetime import date, datetime, timedelta
from email.utils import parseaddr

from fastapi import APIRouter, Depends, HTTPException, Response

from .database import DATA_DIR, add_coded_event, connect, get_db, now_iso
from .mail import require_login
from .mailbox import MailError, send_mail
from .research import ResearchError, _chat, model_name
from .schemas import OutboxIn, ReplyDraftIn
from .sync import JOBS
from .sync.base import BACKEND_DIR, EXIT_GRACE, RUNNING, claim_profile, get_login, release_profile, stop_tree

router = APIRouter(prefix="/api")

TICK = 15  # seconds between looks at the queue
NOW_GRACE = 45  # a reply set for less than this far ahead goes out at once
SEND_TIMEOUT = 20 * 60  # seconds a Chrome send may take, a hand login included
SENDER_MODULE = "app.sync.send_message"
SITE_ACTIONS = ("approve", "decline")  # outbox kinds that answer the offer itself on its site (site_action.py)
CONTEXT_ITEMS = 6  # earlier mails / messages shown to the model, the one answered included
ITEM_CHARS = 3000
_stop = threading.Event()
_thread: threading.Thread | None = None


class SendError(Exception):
    """A send that did not happen (or could not be confirmed); code + params are translated by the page."""

    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code = code
        self.params = params


class Busy(Exception):
    """The site's Chrome profile is in use (a sync or another reply): the reply stays waiting and is tried again."""


# ---------- the draft ----------

REPLY_PROMPT = """你是求职者的代笔助手。求职者要回复公司「{company}」发来的{what}，请写出可以直接发出的回复正文。
规则：
- 语言与对方来信一致；对方用日语时，写自然、礼貌的日语就活商务文体（です・ます体、敬語）。
- {form}
- 只回应对方来信要求的事项，简洁，不要长篇客套。对方通知了日程（日期、时间、会议方式、需要提交的材料）时，复述一遍并明确确认。
- 「求职者」一行里登记的姓名、学校、学部・学科、联系方式是真实信息，署名和自我介绍直接使用，不要改写、不要用占位。
- 不要编造求职者没有提供的事实：能出席的日期、联系方式、经历、志望理由等。必须由求职者自己决定、而「求职者的指示」里又没写的内容，用「〇〇」占位，让求职者发送前自己填；可以直接确认的（收到、会出席对方已确定的日程）不要占位。
- 不要写主题行，不要使用 Markdown。
只输出一个 JSON 对象：{{"body": "回复正文"}}"""
MAIL_FORM = ("这是邮件：开头写宛名（用对方来信署名里的公司和部署，不确定就写「{company} ご担当者様」），接着「お世話になっております。{name}です。」，"
             "结尾「何卒よろしくお願い申し上げます。」，最后附署名（姓名、学校、学部・学科，按「求职者」一行里登记的原文写；有联系方式时一并附上）。")
MESSAGE_FORM = "这是招聘平台的站内消息：不要主题、不要长署名；开头一句简短问候（如「お世話になっております。{name}です。」），然后是正文，末尾「よろしくお願いいたします。」即可。"
QUOTE_START = re.compile(r"^\s*(-{2,}\s*(original message|元のメッセージ)|on .{5,100} wrote:|.{0,60}(wrote|書きました)\s*[:：]\s*$|_{10,}\s*$)", re.I)


def own_text(body: str) -> str:
    """A mail without what it quotes (lines starting with > and everything under an "On … wrote:" line)."""
    out = []
    for line in (body or "").replace("\r\n", "\n").split("\n"):
        if out and QUOTE_START.match(line):
            break
        if not line.lstrip().startswith(">"):
            out.append(line)
    return "\n".join(out).strip()


def reply_subject(subject: str) -> str:
    return subject if re.match(r"\s*(re|返信)\s*[:：]", subject, re.I) else f"Re: {subject}".strip()


# what a reply is signed with, from the 基本情報 of the エントリーシート: item -> key of the built-in question (es_standard.py)
PROFILE_KEYS = {"name": "/氏名", "university": "/学校名", "faculty": "/学部・学科", "phone": "/携帯電話番号", "email": "/メールアドレス"}
SIGN_ITEMS = ("name", "university", "faculty")  # what the signature needs; the draft says which of them are not filled in


def applicant(db: sqlite3.Connection, offer_id: int) -> dict:
    """Who is writing, from the 基本情報 of the エントリーシート. Answers belong to a version, but the person is the same in
    all of them: each item comes from the version tied to this company when it has an answer there, else from the newest
    answer of any version. Every item is there, '' when nothing was written."""
    rows = db.execute(
        "SELECT q.std, TRIM(a.text) AS text FROM es_answers a"
        " JOIN es_questions q ON q.id = a.question_id JOIN es_versions v ON v.id = a.version_id"
        f" WHERE q.std IN ({','.join('?' * len(PROFILE_KEYS))}) AND TRIM(a.text) != ''"
        " ORDER BY COALESCE(v.offer_id = ?, 0) DESC, a.updated_at DESC",
        (*PROFILE_KEYS.values(), offer_id),
    ).fetchall()
    found: dict[str, str] = {}
    for r in rows:
        found.setdefault(r["std"], r["text"])
    me = {item: found.get(key, "") for item, key in PROFILE_KEYS.items()}
    # an エントリーシート of the first release kept name, school and contact on the sheet itself
    old = db.execute("SELECT name, university, faculty, contact FROM entry_sheets WHERE name != '' ORDER BY updated_at DESC, id DESC LIMIT 1").fetchone()
    for item in SIGN_ITEMS:
        me[item] = me[item] or (old[item] if old else "")
    me["contact"] = " / ".join(filter(None, [f"TEL {me['phone']}" if me["phone"] else "", f"メール {me['email']}" if me["email"] else ""])) \
        or (old["contact"] if old else "")
    return me


def check_message_site(offer) -> str:
    """The site a message of this offer can be answered on (its chat); 400 for an offer that did not come from one."""
    source = offer["external_source"]
    if source not in JOBS or not offer["external_id"]:
        raise HTTPException(400, detail={"code": "reply.message_unsupported"})
    return source


def thread_lines(db: sqlite3.Connection, offer_id: int, kind: str, ref_id: int, mine_addr: str) -> tuple[list[str], dict]:
    """The conversation up to the item that is answered, oldest first, and that item."""
    if kind == "mail":
        target = db.execute("SELECT * FROM emails WHERE id = ? AND offer_id = ?", (ref_id, offer_id)).fetchone()
        if target is None:
            raise HTTPException(404, detail={"code": "errors.mail_not_found"})
        rows = db.execute(
            "SELECT * FROM emails WHERE offer_id = ? AND (sent_at < ? OR (sent_at = ? AND id <= ?)) ORDER BY sent_at DESC, id DESC LIMIT ?",
            (offer_id, target["sent_at"], target["sent_at"], ref_id, CONTEXT_ITEMS)).fetchall()

        def who(r) -> str:
            return "求职者（我）" if r["sender_addr"] == mine_addr else f"对方 {r['sender_name']} <{r['sender_addr']}>".strip()

        def text(r) -> str:
            return f"主题：{r['subject']}\n{own_text(r['body'])[:ITEM_CHARS]}"
    else:
        target = db.execute("SELECT * FROM messages WHERE id = ? AND offer_id = ?", (ref_id, offer_id)).fetchone()
        if target is None:
            raise HTTPException(404, detail={"code": "errors.message_not_found"})
        rows = db.execute(
            "SELECT * FROM messages WHERE offer_id = ? AND (sent_at < ? OR (sent_at = ? AND id <= ?)) ORDER BY sent_at DESC, id DESC LIMIT ?",
            (offer_id, target["sent_at"], target["sent_at"], ref_id, CONTEXT_ITEMS)).fetchall()

        def who(r) -> str:
            return "求职者（我）" if r["direction"] == "out" else f"对方 {r['sender']}".strip()

        def text(r) -> str:
            return (r["body"] or "")[:ITEM_CHARS]
    rows = list(reversed(rows))
    if not any(r["id"] == ref_id for r in rows):  # an item without a time sorts out of the query
        rows.append(target)
    return [f"【{(r['sent_at'] or '时间不详').replace('T', ' ')[:16]} · {who(r)}】\n{text(r)}" for r in rows], dict(target)


def draft_reply(db: sqlite3.Connection, offer, payload: ReplyDraftIn) -> dict:
    kind = payload.kind
    if kind == "mail":
        mine = require_login(db)["email"].lower()
    else:
        check_message_site(offer)
        mine = ""
    lines, target = thread_lines(db, offer["id"], kind, payload.ref_id, mine)
    me = applicant(db, offer["id"])
    name = me["name"] or "〇〇"
    upcoming = db.execute(
        "SELECT title, start_at, all_day, location FROM schedules WHERE offer_id = ? AND done = 0 AND start_at >= ? ORDER BY start_at LIMIT 5",
        (offer["id"], date.today().isoformat())).fetchall()
    profile = "；".join(f"{label}：{me[item] or '（未登记，署名处用「〇〇」占位）'}"
                       for label, item in (("姓名", "name"), ("学校", "university"), ("学部・学科", "faculty")))
    facts = [f"公司：{offer['company']}" + (f"　职位：{offer['position']}" if offer["position"] else ""),
             f"求职者：{profile}" + (f"；联系方式：{me['contact']}" if me["contact"] else "")]
    if upcoming:
        facts.append("求职者已有的日程：\n" + "\n".join(
            f"- {r['start_at'][:10] if r['all_day'] else r['start_at'][:16].replace('T', ' ')} {r['title']}" + (f"（{r['location']}）" if r["location"] else "")
            for r in upcoming))
    if payload.instruction.strip():
        facts.append(f"求职者的指示（回复里要体现）：{payload.instruction.strip()}")
    system = REPLY_PROMPT.format(
        company=offer["company"], what="邮件" if kind == "mail" else "站内消息",
        form=(MAIL_FORM if kind == "mail" else MESSAGE_FORM).format(company=offer["company"], name=name))
    user = "\n\n".join(["\n".join(facts), "往来（旧→新，最后一条是要回复的）：\n\n" + "\n\n".join(lines)])
    try:
        out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model_name(), temperature=0.4)
    except ResearchError as e:
        raise HTTPException(502, detail={"code": e.code, "params": e.params})
    body = str(out.get("body") or "").strip()
    if not body:
        raise HTTPException(502, detail={"code": "reply.empty_draft"})
    missing = [item for item in SIGN_ITEMS if not me[item]]  # the page points the user to the エントリーシート for these
    if kind == "mail":
        return {"kind": kind, "to": target["sender_addr"], "from": mine, "subject": reply_subject(target["subject"]), "body": body,
                "profile_missing": missing}
    return {"kind": kind, "to": "", "from": "", "subject": "", "body": body, "site": JOBS[offer["external_source"]].label,
            "profile_missing": missing}


def get_offer_row(db: sqlite3.Connection, offer_id: int):
    row = db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    return row


@router.post("/offers/{offer_id}/reply/draft")
def reply_draft(offer_id: int, payload: ReplyDraftIn, db: sqlite3.Connection = Depends(get_db)):
    """AI writes an answer to one mail / message (one DeepSeek call). Nothing is saved or sent: the page shows the draft
    for the user to edit and confirm, then queues it with POST /outbox."""
    return draft_reply(db, get_offer_row(db, offer_id), payload)


# ---------- the queue ----------

def outbox_dict(row) -> dict:
    out = dict(row)
    out["error"] = json.loads(out["error"]) if out["error"] else None
    return out


@router.get("/offers/{offer_id}/outbox")
def list_outbox(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    return [outbox_dict(r) for r in db.execute("SELECT * FROM outbox WHERE offer_id = ? ORDER BY id DESC LIMIT 50", (offer_id,))]


@router.post("/offers/{offer_id}/outbox", status_code=201)
def create_outbox(offer_id: int, payload: OutboxIn, db: sqlite3.Connection = Depends(get_db)):
    """Queues a confirmed reply: it goes out at send_at, or at once without one. The send itself happens in the background."""
    offer = get_offer_row(db, offer_id)
    body = payload.body.strip()
    if not body:
        raise HTTPException(422, detail={"code": "reply.empty_body"})
    now = datetime.now()
    send_at = payload.send_at.replace(tzinfo=None) if payload.send_at else now
    later = send_at > now + timedelta(seconds=NOW_GRACE)
    to_addr = subject = in_reply_to = ""
    if payload.kind == "mail":
        require_login(db)
        to_addr = parseaddr(payload.to_addr)[1]
        if "@" not in to_addr:
            raise HTTPException(422, detail={"code": "reply.bad_address"})
        subject = payload.subject.strip()
        if payload.ref_id is not None:
            row = db.execute("SELECT message_id FROM emails WHERE id = ? AND offer_id = ?", (payload.ref_id, offer_id)).fetchone()
            in_reply_to = row["message_id"] if row else ""
    else:
        source = check_message_site(offer)
        if later and not all(get_login(db, source).get(k) for k in ("email", "password")):
            # a timed send runs without anybody to log in by hand
            raise HTTPException(400, detail={"code": "reply.needs_login", "params": {"site": JOBS[source].label}})
    outbox_id = db.execute(
        "INSERT INTO outbox (offer_id, kind, ref_id, to_addr, subject, in_reply_to, body, send_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (offer_id, payload.kind, payload.ref_id, to_addr, subject, in_reply_to, body,
         send_at.isoformat(timespec="seconds") if later else now_iso(), now_iso()),
    ).lastrowid
    db.commit()
    if not later:
        threading.Thread(target=dispatch_due, daemon=True).start()
    return outbox_dict(db.execute("SELECT * FROM outbox WHERE id = ?", (outbox_id,)).fetchone())


@router.delete("/outbox/{outbox_id}", status_code=204)
def delete_outbox(outbox_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Cancels a waiting reply, or clears a finished one. One that is being sent cannot be taken back."""
    if db.execute("DELETE FROM outbox WHERE id = ? AND status != 'sending'", (outbox_id,)).rowcount == 0:
        if db.execute("SELECT 1 FROM outbox WHERE id = ?", (outbox_id,)).fetchone():
            raise HTTPException(409, detail={"code": "reply.sending"})
        raise HTTPException(404, detail={"code": "reply.not_found"})
    db.commit()
    return Response(status_code=204)


# ---------- sending ----------

def deliver_mail(db: sqlite3.Connection, row) -> None:
    login = get_login(db, "gmail")
    if not (login.get("email") and login.get("password")):
        raise SendError("errors.mail_not_configured")
    try:
        message_id = send_mail(login["email"], login["password"], row["to_addr"], row["subject"], row["body"], row["in_reply_to"])
    except MailError as e:
        raise SendError(e.code, **e.params) from e
    try:  # the sent mail joins the company's others (the inbox fetch never sees it); the send itself is done by now
        db.execute(
            "INSERT OR IGNORE INTO emails (message_id, offer_id, assigned_by, sender_addr, subject, body, sent_at, fetched_at, unread)"
            " VALUES (?, ?, 'manual', ?, ?, ?, ?, ?, 0)",
            (message_id, row["offer_id"], login["email"].lower(), row["subject"], row["body"], now_iso(), now_iso()))
    except sqlite3.Error:
        traceback.print_exc()


def run_sender(db: sqlite3.Connection, source: str, external_id: str, text: str) -> None:
    """Runs the Chrome sender and waits for what it reports; raises SendError unless it says the reply went out."""
    run_chrome(db, source, SENDER_MODULE, f"{source}_reply.log",
               {"OFFER_REPLY": json.dumps({"source": source, "external_id": external_id, "text": text}, ensure_ascii=False)})


def run_chrome(db: sqlite3.Connection, source: str, module: str, log_name: str, job_env: dict) -> None:
    """Runs a Chrome job module (sync/*.py that writes to the site) and waits for what it reports; raises SendError unless
    it reports a result."""
    log_path = DATA_DIR / log_name
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
           "OFFER_LOGIN": json.dumps(get_login(db, source), ensure_ascii=False), **job_env}
    outcome = None
    with open(log_path, "w", encoding="utf-8") as log:
        proc = subprocess.Popen(
            # in the exe sys.executable is the program itself: launcher.py takes over --run-module (see sync/base.py)
            [sys.executable, "--run-module", module] if getattr(sys, "frozen", False) else [sys.executable, "-m", module],
            cwd=BACKEND_DIR, env=env, stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8")
        timer = threading.Timer(SEND_TIMEOUT, stop_tree, (proc,))
        timer.start()
        try:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("state") in ("result", "error"):
                    outcome = event
                    break
            try:
                proc.wait(timeout=EXIT_GRACE)
            except subprocess.TimeoutExpired:
                stop_tree(proc)  # the sender has said what happened: its browser must be gone even if closing it hangs
        finally:
            timer.cancel()
            stop_tree(proc)
    if outcome and outcome["state"] == "result":
        return
    if outcome:
        raise SendError(outcome.get("code") or "reply.failed", **(outcome.get("params") or {}))
    raise SendError("sync.process_exited", log=log_path.name)


def deliver_message(db: sqlite3.Connection, row) -> None:
    offer = get_offer_row(db, row["offer_id"])
    source = check_message_site(offer)
    if JOBS[source].snapshot()["state"] in RUNNING or not claim_profile(source):
        raise Busy
    try:
        run_sender(db, source, str(offer["external_id"]), row["body"])
    finally:
        release_profile(source)


def deliver(outbox_id: int) -> None:
    db = connect()
    try:
        if not db.execute("UPDATE outbox SET status = 'sending' WHERE id = ? AND status = 'pending'", (outbox_id,)).rowcount:
            return  # taken by another thread, or cancelled
        db.commit()
        row = db.execute("SELECT * FROM outbox WHERE id = ?", (outbox_id,)).fetchone()
        if row is None:
            return
        error = None
        try:
            if row["kind"] in SITE_ACTIONS:
                from .site_action import deliver_site_action  # imports this module
                deliver_site_action(db, row)
            else:
                (deliver_mail if row["kind"] == "mail" else deliver_message)(db, row)
        except Busy:
            db.execute("UPDATE outbox SET status = 'pending' WHERE id = ?", (outbox_id,))
            db.commit()
            return
        except SendError as e:
            error = {"code": e.code, "params": e.params}
        except Exception as e:  # noqa: BLE001  whatever it was, the reply is not tried again by itself
            traceback.print_exc()
            error = {"code": "reply.failed", "params": {"error": str(e)}}
        if error:
            db.execute("UPDATE outbox SET status = 'failed', error = ? WHERE id = ?", (json.dumps(error, ensure_ascii=False), outbox_id))
        else:
            db.execute("UPDATE outbox SET status = 'sent', error = NULL, sent_at = ? WHERE id = ?", (now_iso(), outbox_id))
            if row["kind"] in SITE_ACTIONS:
                pass  # deliver_site_action wrote the offer's new status and its timeline entry
            elif row["kind"] == "mail":
                add_coded_event(db, row["offer_id"], "message", "events.reply_sent_mail", now_iso(), {"to": row["to_addr"]}, note=row["body"][:300])
            else:
                add_coded_event(db, row["offer_id"], "message", "events.reply_sent_message", now_iso(), {}, note=row["body"][:300])
        db.commit()
    finally:
        db.close()


def dispatch_due() -> None:
    """Starts the send of every waiting reply whose time has come (each in its own thread, a slow Chrome holds up no mail)."""
    db = connect()
    try:
        due = [r["id"] for r in db.execute("SELECT id FROM outbox WHERE status = 'pending' AND send_at <= ? ORDER BY send_at, id", (now_iso(),))]
    finally:
        db.close()
    for outbox_id in due:
        threading.Thread(target=deliver, args=(outbox_id,), daemon=True).start()


def _loop() -> None:
    while True:
        try:
            dispatch_due()  # the first look also sends what fell due while the app was closed
        except Exception:  # noqa: BLE001  a broken tick must not end the queue
            traceback.print_exc()
        if _stop.wait(TICK):
            return


def start_outbox() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    db = connect()
    try:  # a send cut off by the app closing may or may not have gone out: it is not sent again
        db.execute("UPDATE outbox SET status = 'failed', error = ? WHERE status = 'sending'",
                   (json.dumps({"code": "reply.interrupted", "params": {}}),))
        db.commit()
    finally:
        db.close()
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="outbox", daemon=True)
    _thread.start()


def stop_outbox() -> None:
    _stop.set()
