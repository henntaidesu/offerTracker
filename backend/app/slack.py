"""Slack 通知: new mails, new site messages, new 日程 and a reminder before a 日程 starts, posted to one Slack channel through
an Incoming Webhook the user creates (https://api.slack.com/messaging/webhooks).

The configuration is kept in the settings table under "slack" (outside DEFAULT_SETTINGS: the webhook URL is a secret).
The texts are built at once by the caller, the post itself runs on its own thread, so a Slack that cannot be reached never
slows down or breaks a sync. They are written in the AI output language (settings.locale)."""
import json
import re
import sqlite3
import threading
import traceback
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .database import connect, get_db, get_settings, now_iso

router = APIRouter(prefix="/api/slack")

KEY = "slack"
REMINDED_KEY = "slack_reminded"  # the reminders already posted: "<id>@<start_at>@<remind_minutes>", so a moved 日程 reminds again
KINDS = ("mail", "messages", "schedules", "remind")  # what is posted; all on when connected
WEBHOOK_RE = re.compile(r"^https://hooks\.slack(-gov)?\.com/services/[A-Za-z0-9/_-]+$")
MAX_ITEMS = 10  # lines per post; the rest is counted
LATE = timedelta(minutes=15)  # a timed 日程 without an end still reminds this long after it started (as reminders.js)

TEXT = {
    "zh": {
        "test": "✅ Offer Manager 已连接到这个频道，之后的新邮件、新消息和日程会发到这里。",
        "mail": "📧 收到 {n} 封新邮件",
        "messages": "💬 {site} 有 {n} 条新消息",
        "schedule": "📅 新日程",
        "imported": "📅 从{calendar}导入了 {n} 个新日程",
        "remind": "⏰ 日程提醒",
        "more": "…另有 {n} 条",
        "all_day": "全天",
        "due": "截止",
        "now": "现在开始",
        "in_minutes": "{n} 分钟后开始",
        "in_hours": "{n} 小时后开始",
        "today": "今天",
        "tomorrow": "明天",
        "in_days": "{n} 天后",
        "google": "Google 日历",
        "icloud": "iCloud 日历",
    },
    "en": {
        "test": "✅ Offer Manager is connected to this channel. New mail, messages and schedules will be posted here.",
        "mail": "📧 {n} new mail(s)",
        "messages": "💬 {n} new message(s) on {site}",
        "schedule": "📅 New schedule",
        "imported": "📅 {n} new schedule(s) imported from {calendar}",
        "remind": "⏰ Schedule reminder",
        "more": "…and {n} more",
        "all_day": "all day",
        "due": "deadline",
        "now": "starting now",
        "in_minutes": "starts in {n} min",
        "in_hours": "starts in {n} h",
        "today": "today",
        "tomorrow": "tomorrow",
        "in_days": "in {n} days",
        "google": "Google Calendar",
        "icloud": "iCloud Calendar",
    },
    "ja": {
        "test": "✅ Offer Manager がこのチャンネルに接続されました。新着メール・メッセージ・日程はここに届きます。",
        "mail": "📧 新着メール {n} 件",
        "messages": "💬 {site} に新着メッセージ {n} 件",
        "schedule": "📅 新しい日程",
        "imported": "📅 {calendar}から新しい日程を {n} 件取り込みました",
        "remind": "⏰ 日程リマインダー",
        "more": "…ほか {n} 件",
        "all_day": "終日",
        "due": "締切",
        "now": "まもなく開始",
        "in_minutes": "{n} 分後に開始",
        "in_hours": "{n} 時間後に開始",
        "today": "今日",
        "tomorrow": "明日",
        "in_days": "{n} 日後",
        "google": "Google カレンダー",
        "icloud": "iCloud カレンダー",
    },
}

_state = {"sent_at": None, "error": None}  # the latest post, for the settings page (this run of the backend only)


# ---------- stored configuration ----------

def get_config(db: sqlite3.Connection) -> dict:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (KEY,)).fetchone()
    return json.loads(row["value"]) if row else {}


def save_config(db: sqlite3.Connection, cfg: dict) -> None:
    if cfg.get("webhook"):
        db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                   (KEY, json.dumps(cfg, ensure_ascii=False)))
    else:
        db.execute("DELETE FROM settings WHERE key IN (?, ?)", (KEY, REMINDED_KEY))


def wants(db: sqlite3.Connection, kind: str) -> str | None:
    """The webhook when `kind` is to be posted, else None."""
    cfg = get_config(db)
    return cfg["webhook"] if cfg.get("webhook") and cfg.get(kind, True) else None


def status(db: sqlite3.Connection) -> dict:
    cfg = get_config(db)
    hook = cfg.get("webhook") or ""
    return {"connected": bool(hook), "hint": hook[-4:] if hook else "", **{k: bool(cfg.get(k, True)) for k in KINDS},
            "sent_at": _state["sent_at"], "error": _state["error"]}


# ---------- posting ----------

def post(webhook: str, text: str) -> None:
    """Raises SlackError with Slack's answer when the post is refused (or Slack cannot be reached)."""
    body = json.dumps({"text": text, "unfurl_links": False, "unfurl_media": False}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(webhook, data=body, method="POST", headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            res.read()
    except urllib.error.HTTPError as e:  # Slack answers e.g. 404 no_service, 403 invalid_token, 410 channel_is_archived
        raise SlackError(f"HTTP {e.code} {e.read()[:200].decode('utf-8', 'replace')}") from None
    except (urllib.error.URLError, OSError) as e:
        raise SlackError(str(getattr(e, "reason", e))) from None


class SlackError(Exception):
    pass


def send(webhook: str | None, text: str) -> None:
    """Fire and forget: the post runs on its own thread; how it went shows on the settings page."""
    if not webhook or not text:
        return

    def run():
        try:
            post(webhook, text)
            _state.update(sent_at=now_iso(), error=None)
        except SlackError as e:
            _state["error"] = {"at": now_iso(), "error": str(e)}
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    threading.Thread(target=run, name="slack-post", daemon=True).start()


# ---------- texts ----------

def texts(db: sqlite3.Connection) -> dict:
    return TEXT.get(get_settings(db)["locale"] or "zh", TEXT["zh"])


def esc(s: str) -> str:
    """Slack mrkdwn: these three are control characters."""
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def snippet(s: str, n: int = 120) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n] + "…"


def lines(head: str, items: list[str], tx: dict) -> str:
    out = [f"*{head}*", *items[:MAX_ITEMS]]
    if len(items) > MAX_ITEMS:
        out.append(tx["more"].format(n=len(items) - MAX_ITEMS))
    return "\n".join(out)


def when(s: dict, tx: dict) -> str:
    """2026-11-12 10:00–11:00 / 2026-11-12 全天 / 2026-11-12 截止"""
    day = s["start_at"][:10]
    if s["due"]:
        return f"{day} {tx['due']}"
    if s["all_day"]:
        end = (s.get("end_at") or "")[:10]
        return f"{day}–{end} {tx['all_day']}" if end and end != day else f"{day} {tx['all_day']}"
    end = s.get("end_at") or ""
    if not end:
        return f"{day} {s['start_at'][11:16]}"
    return f"{day} {s['start_at'][11:16]}–{end[11:16] if end[:10] == day else end[:16].replace('T', ' ')}"


def schedule_line(s: dict, tx: dict) -> str:
    out = f"• *{esc(s['company'])}* · {esc(s['title'])}\n    {when(s, tx)}"
    if s.get("location"):
        out += f" · {esc(s['location'])}"
    if s.get("url"):
        out += f" · {esc(s['url'])}"
    return out


def is_past(s: dict, now: datetime) -> bool:
    if s["all_day"] or s["due"]:
        return (s.get("end_at") or s["start_at"])[:10] < now.date().isoformat()
    return datetime.fromisoformat(s.get("end_at") or s["start_at"]) < now


# ---------- what is posted ----------

def notify_mails(db: sqlite3.Connection, message_ids: list[str]) -> None:
    """New mails of the inbox (mail.MailFetch), after they were assigned to their company."""
    if not message_ids or not (hook := wants(db, "mail")):
        return
    tx = texts(db)
    marks = ", ".join("?" * len(message_ids))
    rows = db.execute(
        f"SELECT e.sender_name, e.sender_addr, e.subject, e.body, o.company FROM emails e LEFT JOIN offers o ON o.id = e.offer_id"
        f" WHERE e.message_id IN ({marks}) ORDER BY e.sent_at DESC", message_ids).fetchall()
    items = []
    for r in rows:
        who = r["company"] or r["sender_name"] or r["sender_addr"]
        line = f"• *{esc(who)}* · {esc(r['subject'] or '')}"
        if r["company"] and (r["sender_name"] or r["sender_addr"]):
            line += f"  _({esc(r['sender_name'] or r['sender_addr'])})_"
        if body := snippet(r["body"]):
            line += f"\n    {esc(body)}"
        items.append(line)
    if items:
        send(hook, lines(tx["mail"].format(n=len(items)), items, tx))


def notify_messages(db: sqlite3.Connection, site: str, news: list[tuple[int, list[dict]]]) -> None:
    """New messages of the companies on a job site (sync.base.SyncJob): [(offer_id, [message, ...]), ...]."""
    news = [(offer_id, ms) for offer_id, ms in news if ms]
    if not news or not (hook := wants(db, "messages")):
        return
    tx = texts(db)
    company = {r["id"]: r["company"] for r in db.execute(
        f"SELECT id, company FROM offers WHERE id IN ({', '.join('?' * len(news))})", [o for o, _ in news])}
    items, count = [], 0
    for offer_id, ms in news:
        count += len(ms)
        latest = max(ms, key=lambda m: m.get("sent_at") or "")
        n = f" ({len(ms)})" if len(ms) > 1 else ""
        items.append(f"• *{esc(company.get(offer_id, ''))}*{n}\n    {esc(snippet(latest.get('body') or ''))}")
    send(hook, lines(tx["messages"].format(site=site, n=count), items, tx))


def notify_schedules(db: sqlite3.Connection, ids: list[int], calendar: str | None = None) -> None:
    """New 日程: added here (schedules.insert_schedule) or imported from a calendar (calendar = google / icloud).
    Ones already over are left out (a calendar connected for the first time brings in the past 30 days too)."""
    if not ids or not (hook := wants(db, "schedules")):
        return
    tx = texts(db)
    now = datetime.now()
    rows = [dict(r) for r in db.execute(
        f"SELECT s.*, o.company FROM schedules s JOIN offers o ON o.id = s.offer_id WHERE s.id IN ({', '.join('?' * len(ids))})"
        " ORDER BY s.start_at", ids)]
    items = [schedule_line(s, tx) for s in rows if not is_past(s, now)]
    if not items:
        return
    head = tx["imported"].format(calendar=tx.get(calendar, calendar), n=len(items)) if calendar else tx["schedule"]
    send(hook, lines(head, items, tx))


def remind_text(s: dict, now: datetime, tx: dict) -> str:
    days = (date.fromisoformat(s["start_at"][:10]) - now.date()).days
    if s["due"] or s["all_day"]:
        rel = tx["today"] if days <= 0 else tx["tomorrow"] if days == 1 else tx["in_days"].format(n=days)
    else:
        mins = round((datetime.fromisoformat(s["start_at"]) - now).total_seconds() / 60)
        rel = (tx["now"] if mins <= 0 else tx["in_minutes"].format(n=mins) if mins <= 90
               else tx["in_hours"].format(n=round(mins / 60)) if days <= 0 else tx["tomorrow"] if days == 1
               else tx["in_days"].format(n=days))
    return f"{schedule_line(s, tx)}\n    *{rel}*"


def remind_due(now: datetime | None = None) -> None:
    """Scheduler tick (sync_tasks): every unfinished 日程 whose reminder time (remind_minutes before it starts) has come
    is posted once, like the reminders the app shows (frontend/src/reminders.js) but also while the app is closed."""
    now = now or datetime.now()
    db = connect()
    try:
        if not (hook := wants(db, "remind")):
            return
        row = db.execute("SELECT value FROM settings WHERE key = ?", (REMINDED_KEY,)).fetchone()
        sent = json.loads(row["value"]) if row else []
        fresh = []
        for r in db.execute(
            "SELECT s.*, o.company FROM schedules s JOIN offers o ON o.id = s.offer_id"
            " WHERE s.done = 0 AND s.remind_minutes IS NOT NULL AND s.start_at BETWEEN ? AND ? ORDER BY s.start_at",
            ((now - timedelta(days=31)).isoformat(timespec="seconds"), (now + timedelta(days=15)).isoformat(timespec="seconds")),
        ):
            s = dict(r)
            start = datetime.fromisoformat(s["start_at"])
            if s["all_day"] or s["due"]:
                until = datetime.fromisoformat((s["end_at"] or s["start_at"])[:10]) + timedelta(days=1)
            else:
                until = datetime.fromisoformat(s["end_at"]) if s["end_at"] else start + LATE
            key = f"{s['id']}@{s['start_at']}@{s['remind_minutes']}"
            if start - timedelta(minutes=s["remind_minutes"]) <= now < until and key not in sent:
                fresh.append((key, s))
        if not fresh:
            return
        tx = texts(db)
        send(hook, lines(tx["remind"], [remind_text(s, now, tx) for _, s in fresh], tx))
        db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                   (REMINDED_KEY, json.dumps([*sent, *(k for k, _ in fresh)][-300:])))
        db.commit()
    finally:
        db.close()


# ---------- settings page ----------

class SlackIn(BaseModel):
    webhook: str | None = Field(None, max_length=300)  # '' disconnects; a new one is tested before it is kept
    mail: bool | None = None
    messages: bool | None = None
    schedules: bool | None = None
    remind: bool | None = None


@router.get("")
def read_slack(db: sqlite3.Connection = Depends(get_db)):
    return status(db)


@router.put("")
def update_slack(payload: SlackIn, db: sqlite3.Connection = Depends(get_db)):
    cfg = get_config(db)
    if payload.webhook is not None:
        hook = payload.webhook.strip()
        if hook and not WEBHOOK_RE.match(hook):
            raise HTTPException(400, detail={"code": "errors.slack_bad_webhook"})
        if hook:
            test(db, hook)
            cfg = {**{k: True for k in KINDS}, **cfg, "webhook": hook}
        else:
            cfg = {}
    elif not cfg.get("webhook"):
        raise HTTPException(409, detail={"code": "errors.slack_not_connected"})
    cfg.update(payload.model_dump(include=set(KINDS), exclude_none=True))
    save_config(db, cfg)
    db.commit()
    return status(db)


@router.post("/test")
def send_test(db: sqlite3.Connection = Depends(get_db)):
    hook = get_config(db).get("webhook")
    if not hook:
        raise HTTPException(409, detail={"code": "errors.slack_not_connected"})
    test(db, hook)
    return status(db)


def test(db: sqlite3.Connection, hook: str) -> None:
    try:
        post(hook, texts(db)["test"])
    except SlackError as e:
        _state["error"] = {"at": now_iso(), "error": str(e)}
        raise HTTPException(502, detail={"code": "errors.slack_post_failed", "params": {"error": str(e)}}) from None
    _state.update(sent_at=now_iso(), error=None)
