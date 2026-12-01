"""AI 分析: reads the messages or mails of a company and says what the user still has to do about them (one DeepSeek call).

The latest analysis of each company is saved (message_analyses / mail_analyses) so it is still there after a restart; the user
confirms it (已确认) once read and the page folds it. Besides the messages the model is told what the user already did (replies
queued or sent, 日程 and エントリーシート that are on file), so it lists only what is still open.

The 消息 tab and the 邮件 tab differ only in what is read (a Source below); the saved result has the same keys for both, so the
page's panel is shared. For mails, message_id / latest_message_id / message_count are mail ids / the newest mail id / a mail count.
"""
import json
import sqlite3
from datetime import date, datetime, timedelta
from typing import Callable, NamedTuple

from fastapi import APIRouter, Depends, HTTPException

from .database import get_db, now_iso
from .i18n import get_lang
from .research import ResearchError, _chat, model_name
from .schedules import NOTE_LANG, WEEKDAYS, answer_url, mask_urls, read_when, unmask
from .schemas import STATUS_LABELS
from .sync.base import get_login

router = APIRouter(prefix="/api")

ITEM_CHARS = 3000  # per message
TOTAL_CHARS = 24000  # all messages together; the newest are kept
CALENDAR_BEFORE = 90  # days of the date table before today (a relative deadline counts from the message's day)
CALENDAR_AFTER = 35
MAX_ACTIONS = 12
MAX_WAITING = 5
PRIORITIES = ("high", "medium", "low")
KINDS = ("reply", "submit", "test", "attend", "prepare", "other")
OUTBOX_STATE = {"pending": "待发送（预定 {send_at}）", "sending": "发送中", "sent": "已发送（{sent_at}）"}

ANALYZE_PROMPT = """你是求职者的任务助手。下面是{what}（旧→新），请分析求职者现在还需要做什么。
规则：
- 只依据{item}原文和给出的资料，不要编造消息里没有的要求、日期或链接。
- actions 只列求职者本人还没做、需要去做的事：回复 / 选择面谈日程 / 报名，提交材料 / ES，动画视聴、适性检查 / Web テスト 的受検，出席面试 / 说明会 / 面谈，マイページ登录 / 注册，面谈前要准备的东西等。每件事单独一项，即使截止日相同。
- 已经处理过的不要列：求职者在它之后发过回复（标了「求职者（我）」的{item}），或「已安排 / 已发送的回复」里已有，就算做完了。「求职者已有的日程」里已登记的面试等不必再提醒登记，但到时要出席、要准备的仍要列。已取消的、已失效的不列。
- 对方还没有确定、要等对方通知的事（等结果、等对方发面谈候选日等）不是求职者要做的，写进 waiting。
- 截止已过、但看不出求职者处理过的，仍然列出，在 detail 里说明已过期、宜尽快联系对方。
- 今天是 {today}（{weekday}曜日）；时间一律是日本当地时间。相对的期限（「受信から7日以内」「明日まで」「来週月曜」）按那条消息的发送日换算成具体日期，查下面的日历，不要心算；「近日中」「できるだけ早く」这类没有确定日子的，due 写 null。
- 日历：{calendar}
- due：这件事的截止或发生的时间，YYYY-MM-DD；有具体时刻时写成 YYYY-MM-DDTHH:MM；没有明确时间写 null。
- priority：high（已过期，或 3 天内到期 / 到时，或拖下去会错过机会）、medium（一周内）、low（其余，包括没有期限的）。
- kind：reply（回复 / 选择日程 / 报名）、submit（提交材料、ES）、test（适性检查、Web テスト、动画视聴的受検）、attend（出席面试、说明会、面谈）、prepare（准备）、other。
- message_id：这件事来自哪条{item}，填它标题里 # 后面的数字；说不准就 null。
- url：这件事要打开的链接，只写正文里 〈URL1 域名〉 这样的标记的编号（如 "URL2"），不要自己拼链接；没有对应链接就空字符串。
- title 简短（20 字内），说明要做什么；detail 一两句话：具体做什么、截止 / 时间、要带或要交的东西，必要时引用原文的关键句，不要写链接。
- summary：一两句话，说明现在进行到哪一步、眼下最要紧的是什么。
- summary、title、detail、waiting 的语言：{note_lang}。
- actions 按紧急程度排序，最多 {limit} 项。没有需要求职者做的事时 actions 为空数组，summary 里说明现在只需等待。
只输出一个 JSON 对象：{{"summary": "…", "actions": [{{"title": "回复面谈候选日", "detail": "…", "kind": "reply", "priority": "high", "due": "2026-12-04", "message_id": 123, "url": ""}}, {{"title": "適性検査を受検", "detail": "…", "kind": "test", "priority": "medium", "due": "2026-12-08T23:59", "message_id": 120, "url": "URL1"}}], "waiting": ["等待一次面談的结果通知"]}}"""


def message_text(r: sqlite3.Row, mine: str = "") -> str:
    who = "求职者（我）" if r["direction"] == "out" else f"对方 {r['sender']}".strip()
    when = (r["sent_at"] or "时间不详").replace("T", " ")[:16]
    kind = f" · {r['category']}" if r["category"] else ""
    return f"【#{r['id']} · {when} · {who}{kind}】\n{(r['body'] or '').strip()[:ITEM_CHARS]}"


def mail_text(r: sqlite3.Row, mine: str = "") -> str:
    """mine = the user's own address: the replies sent from the app are stored as mails of the company too."""
    sender = " ".join(filter(None, [r["sender_name"], f"<{r['sender_addr']}>" if r["sender_addr"] else ""]))
    who = "求职者（我）" if mine and r["sender_addr"] == mine else f"对方 {sender}".strip()
    when = (r["sent_at"] or "时间不详").replace("T", " ")[:16]
    subject = f" · {r['subject']}" if r["subject"] else ""
    return f"【#{r['id']} · {when} · {who}{subject}】\n{(r['body'] or '').strip()[:ITEM_CHARS]}"


class Source(NamedTuple):
    """What an analysis reads: the 消息 tab's messages or the 邮件 tab's mails."""
    table: str  # where the saved analyses are kept
    rows_sql: str  # the offer's items (? = offer id), newest first
    what: str  # how the prompt names what the model reads ({company} is filled in)
    item: str  # what one of them is called in the prompt
    text: Callable[[sqlite3.Row, str], str]  # an item as the model reads it (row, user's own address)
    empty_code: str  # error code when the offer has none


MESSAGES = Source(
    "message_analyses", "SELECT * FROM messages WHERE offer_id = ? ORDER BY sent_at DESC, id DESC",
    "求职者与公司「{company}」在招聘平台上的往来消息", "消息", message_text, "analyze.no_messages")
MAIL = Source(
    "mail_analyses", "SELECT * FROM emails WHERE offer_id = ? AND excluded = 0 ORDER BY sent_at DESC, id DESC",
    "求职者邮箱里收到的、与公司「{company}」相关的邮件（标了「求职者（我）」的是求职者自己发出的回复）", "邮件", mail_text,
    "analyze.no_mail")


def pick_items(db: sqlite3.Connection, offer_id: int, source: Source) -> list[sqlite3.Row]:
    """The items the model reads, oldest first: all of them while they fit, else the newest ones."""
    picked, used = [], 0
    for r in db.execute(source.rows_sql, (offer_id,)):
        used += min(len(r["body"] or ""), ITEM_CHARS)
        if picked and used > TOTAL_CHARS:
            break
        picked.append(r)
    return picked[::-1]


def date_table(first: date, today: date) -> str:
    start = max(first, today - timedelta(days=CALENDAR_BEFORE))
    days = (start + timedelta(days=n) for n in range((today + timedelta(days=CALENDAR_AFTER) - start).days + 1))
    return "，".join(f"{d.isoformat()}({WEEKDAYS[d.weekday()]})" for d in days)


def offer_facts(db: sqlite3.Connection, offer: sqlite3.Row) -> list[str]:
    """What is on file about the offer, so the model does not list what the user has already taken care of."""
    facts = [f"公司：{offer['company']}" + (f"　职位：{offer['position']}" if offer["position"] else ""),
             f"当前状态：{STATUS_LABELS.get(offer['status'], offer['status'])}"]
    if offer["deadline"]:
        facts.append(f"回复期限：{offer['deadline'][:10]}")
    if offer["next_action"]:
        facts.append(f"求职者记的下一步：{offer['next_action']}" + (f"（{offer['next_action_at'][:10]}）" if offer["next_action_at"] else ""))
    schedules = db.execute(
        "SELECT title, start_at, all_day, location FROM schedules WHERE offer_id = ? AND done = 0 ORDER BY start_at LIMIT 15", (offer["id"],)).fetchall()
    if schedules:
        facts.append("求职者已有的日程（未完成）：\n" + "\n".join(
            f"- {r['start_at'][:10] if r['all_day'] else r['start_at'][:16].replace('T', ' ')} {r['title']}" + (f"（{r['location']}）" if r["location"] else "")
            for r in schedules))
    sheets = db.execute(
        "SELECT name, deadline FROM es_versions WHERE offer_id = ? AND status = 'draft' ORDER BY deadline LIMIT 5", (offer["id"],)).fetchall()
    if sheets:
        facts.append("还没提交的エントリーシート：" + "；".join(f"{r['name']}" + (f"（截止 {r['deadline'][:10]}）" if r["deadline"] else "") for r in sheets))
    replies = db.execute(
        "SELECT kind, status, send_at, sent_at, body FROM outbox WHERE offer_id = ? AND status IN ('pending', 'sending', 'sent') ORDER BY id DESC LIMIT 5",
        (offer["id"],)).fetchall()
    if replies:
        facts.append("已安排 / 已发送的回复（新→旧）：\n" + "\n".join(
            f"- {'站内消息' if r['kind'] == 'message' else '邮件'}{OUTBOX_STATE[r['status']].format(send_at=(r['send_at'] or '')[:16].replace('T', ' '), sent_at=(r['sent_at'] or '')[:16].replace('T', ' '))}："
            f"{' '.join(r['body'].split())[:120]}"
            for r in replies))
    return facts


def is_overdue(due: str | None, now: datetime) -> bool:
    """due is YYYY-MM-DD or YYYY-MM-DDTHH:MM; a date alone is late from the next day on."""
    if not due:
        return False
    return due < now.date().isoformat() if len(due) <= 10 else due < now.isoformat(timespec="minutes")


def action_from_answer(item, urls: list[str], ids: set[int]) -> dict | None:
    """One to-do of the model's answer, cleaned up; None when it is not one (no title)."""
    if not isinstance(item, dict):
        return None
    title = unmask(str(item.get("title") or ""), urls).strip()[:120]
    if not title:
        return None
    due = read_when(item.get("due")) if item.get("due") else None
    date_only = due is not None and len(str(item["due"]).strip()) <= 10
    try:
        message_id = int(item.get("message_id"))
    except (TypeError, ValueError):
        message_id = None
    return {
        "title": title,
        "detail": unmask(str(item.get("detail") or ""), urls).strip()[:800],
        "kind": item.get("kind") if item.get("kind") in KINDS else "other",
        "priority": item.get("priority") if item.get("priority") in PRIORITIES else "medium",
        "due": None if due is None else due.date().isoformat() if date_only else due.isoformat(timespec="minutes"),
        "message_id": message_id if message_id in ids else None,
        "url": answer_url(item.get("url"), urls)[:1000],
    }


def analyze_offer(db: sqlite3.Connection, offer: sqlite3.Row, lang: str, source: Source) -> dict:
    picked = pick_items(db, offer["id"], source)
    if not picked:
        raise HTTPException(400, detail={"code": source.empty_code})
    now = datetime.now()
    first = min((date.fromisoformat(r["sent_at"][:10]) for r in picked if r["sent_at"]), default=now.date())
    system = ANALYZE_PROMPT.format(what=source.what.format(company=offer["company"]), item=source.item, today=now.date().isoformat(),
                                   weekday=WEEKDAYS[now.weekday()], calendar=date_table(first, now.date()),
                                   note_lang=NOTE_LANG[lang], limit=MAX_ACTIONS)
    mine = (get_login(db, "gmail").get("email") or "").strip().lower()
    thread, urls = mask_urls("\n\n".join(source.text(r, mine) for r in picked))
    user = "\n\n".join(["\n".join(offer_facts(db, offer)), "往来（旧→新）：\n\n" + thread])
    try:
        out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model_name(), temperature=0.2)
    except ResearchError as e:
        raise HTTPException(502, detail={"code": e.code, "params": e.params})
    ids = {r["id"] for r in picked}
    items = out.get("actions")
    found = [a for a in (action_from_answer(i, urls, ids) for i in items) if a] if isinstance(items, list) else []
    # what is overdue first, then by the model's priority, then by date (whether one is overdue is not saved: it changes with time)
    found.sort(key=lambda a: (not is_overdue(a["due"], now), PRIORITIES.index(a["priority"]), a["due"] or "9999"))
    waiting = out.get("waiting")
    waiting = [w for w in (unmask(str(w), urls).strip()[:300] for w in waiting) if w][:MAX_WAITING] if isinstance(waiting, list) else []
    summary = unmask(str(out.get("summary") or ""), urls).strip()[:800]
    if not (summary or found or waiting):
        raise HTTPException(502, detail={"code": "analyze.empty"})
    return {"summary": summary, "actions": found[:MAX_ACTIONS], "waiting": waiting, "message_count": len(picked),
            "latest_message_id": max(ids)}


def analysis_dict(row: sqlite3.Row) -> dict:
    return {**json.loads(row["result"]), "created_at": row["created_at"], "confirmed_at": row["confirmed_at"]}


def get_analysis(db: sqlite3.Connection, offer_id: int, source: Source) -> dict | None:
    row = db.execute(f"SELECT * FROM {source.table} WHERE offer_id = ?", (offer_id,)).fetchone()
    return analysis_dict(row) if row else None


def check_offer(db: sqlite3.Connection, offer_id: int) -> sqlite3.Row:
    offer = db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
    if offer is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    return offer


def add_routes(source: Source, tab: str) -> None:
    """The three routes of the AI 分析 of a tab, under /offers/{offer_id}/<tab>/."""
    base = f"/offers/{{offer_id}}/{tab}"

    @router.get(f"{base}/analysis")
    def read_analysis(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
        """The saved AI 分析 of this company's messages / mails, or null when there is none yet:
        {summary, actions: [{title, detail, kind, priority, due, message_id, url}], waiting: [...],
        message_count, latest_message_id, created_at, confirmed_at}."""
        check_offer(db, offer_id)
        return get_analysis(db, offer_id, source)

    @router.post(f"{base}/analyze")
    def analyze(offer_id: int, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
        """AI reads this company's messages / mails (one DeepSeek call), the result replaces the saved analysis of the company
        (not confirmed yet) and is returned like GET .../analysis. Nothing is sent anywhere."""
        content = analyze_offer(db, check_offer(db, offer_id), lang, source)
        db.execute(f"INSERT OR REPLACE INTO {source.table} (offer_id, result, created_at, confirmed_at) VALUES (?, ?, ?, NULL)",
                   (offer_id, json.dumps(content, ensure_ascii=False), now_iso()))
        db.commit()
        return get_analysis(db, offer_id, source)

    @router.post(f"{base}/analysis/confirm")
    def confirm_analysis(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
        """已确认: the user has seen what the analysis says; the page folds it. Returns the analysis. A new analysis starts unconfirmed."""
        if db.execute(f"UPDATE {source.table} SET confirmed_at = ? WHERE offer_id = ?", (now_iso(), offer_id)).rowcount == 0:
            raise HTTPException(404, detail={"code": "analyze.not_found"})
        db.commit()
        return get_analysis(db, offer_id, source)


add_routes(MESSAGES, "messages")
add_routes(MAIL, "mail")
