"""AI 分析: reads the messages and the mails of a company together and says what the user still has to do about them (one DeepSeek call).

The 消息 tab and the 邮件 tab show the same analysis: a company talks to the user on the job site and by mail, so one thing may
be said in both, and the to-dos have to be worked out from both. The latest analysis of each company is saved (message_analyses)
so it is still there after a restart. The user confirms each to-do (已确认) on its own once read and the page folds that card.
Besides what was written the model is told what the user already did (replies queued or sent, 日程 and エントリーシート that
are on file), so it lists only what is still open.

Saved result: {summary, actions: [{id, title, detail, kind, priority, due, source, ref_id, url, confirmed_at}], waiting,
message_count, mail_count, latest_message_id, latest_mail_id}. source is "message" or "mail", ref_id the id in that table (what the
to-do comes from). Older analyses lack some keys (message_id instead of source / ref_id, no ids, no mail_count / latest_mail_id,
one confirmed_at for the whole analysis in its row): see analysis_dict.
"""
import json
import secrets
import sqlite3
from datetime import date, datetime, timedelta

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

ANALYZE_PROMPT = """你是求职者的任务助手。下面是求职者与公司「{company}」的往来（旧→新）：招聘平台上的站内消息（标题写「消息#编号」）和求职者邮箱里的邮件（标题写「邮件#编号」），请分析求职者现在还需要做什么。
规则：
- 只依据消息和邮件原文以及给出的资料，不要编造里面没有的要求、日期或链接。
- 同一件事常会在消息和邮件里各说一次（如平台通知 + 邮件副本），只列一项，来源取最新、最完整的那条。
- actions 只列求职者本人还没做、需要去做的事：回复 / 选择面谈日程 / 报名，提交材料 / ES，动画视聴、适性检查 / Web テスト 的受検，出席面试 / 说明会 / 面谈，マイページ登录 / 注册，面谈前要准备的东西等。每件事单独一项，即使截止日相同。
- 已经处理过的不要列：求职者在它之后发过回复（标了「求职者（我）」的消息 / 邮件），或「已安排 / 已发送的回复」里已有，就算做完了。「求职者已有的日程」里已登记的面试等不必再提醒登记，但到时要出席、要准备的仍要列。已取消的、已失效的不列。
- 对方还没有确定、要等对方通知的事（等结果、等对方发面谈候选日等）不是求职者要做的，写进 waiting。
- 截止已过、但看不出求职者处理过的，仍然列出，在 detail 里说明已过期、宜尽快联系对方。
- 今天是 {today}（{weekday}曜日）；时间一律是日本当地时间。相对的期限（「受信から7日以内」「明日まで」「来週月曜」）按那条消息 / 邮件的发送日换算成具体日期，查下面的日历，不要心算；「近日中」「できるだけ早く」这类没有确定日子的，due 写 null。
- 日历：{calendar}
- due：这件事的截止或发生的时间，YYYY-MM-DD；有具体时刻时写成 YYYY-MM-DDTHH:MM；没有明确时间写 null。
- priority：high（已过期，或 3 天内到期 / 到时，或拖下去会错过机会）、medium（一周内）、low（其余，包括没有期限的）。
- kind：reply（回复 / 选择日程 / 报名）、submit（提交材料、ES）、test（适性检查、Web テスト、动画视聴的受検）、attend（出席面试、说明会、面谈）、prepare（准备）、other。
- source、ref_id：这件事来自哪一条，source 填 "message" 或 "mail"，ref_id 填它标题里 # 后面的数字；说不准两个都填 null。
- url：这件事要打开的链接，只写正文里 〈URL1 域名〉 这样的标记的编号（如 "URL2"），不要自己拼链接；没有对应链接就空字符串。
- title 简短（20 字内），说明要做什么；detail 一两句话：具体做什么、截止 / 时间、要带或要交的东西，必要时引用原文的关键句，不要写链接。
- summary：一两句话，说明现在进行到哪一步、眼下最要紧的是什么。
- summary、title、detail、waiting 的语言：{note_lang}。
- actions 按紧急程度排序，最多 {limit} 项。没有需要求职者做的事时 actions 为空数组，summary 里说明现在只需等待。
只输出一个 JSON 对象：{{"summary": "…", "actions": [{{"title": "回复面谈候选日", "detail": "…", "kind": "reply", "priority": "high", "due": "2026-12-04", "source": "mail", "ref_id": 123, "url": ""}}, {{"title": "適性検査を受検", "detail": "…", "kind": "test", "priority": "medium", "due": "2026-12-08T23:59", "source": "message", "ref_id": 120, "url": "URL1"}}], "waiting": ["等待一次面談的结果通知"]}}"""


def message_text(r: sqlite3.Row) -> str:
    who = "求职者（我）" if r["direction"] == "out" else f"对方 {r['sender']}".strip()
    when = (r["sent_at"] or "时间不详").replace("T", " ")[:16]
    kind = f" · {r['category']}" if r["category"] else ""
    return f"【消息#{r['id']} · {when} · {who}{kind}】\n{(r['body'] or '').strip()[:ITEM_CHARS]}"


def mail_text(r: sqlite3.Row, mine: str) -> str:
    """mine = the user's own address: the replies sent from the app are stored as mails of the company too."""
    sender = " ".join(filter(None, [r["sender_name"], f"<{r['sender_addr']}>" if r["sender_addr"] else ""]))
    who = "求职者（我）" if mine and r["sender_addr"] == mine else f"对方 {sender}".strip()
    when = (r["sent_at"] or "时间不详").replace("T", " ")[:16]
    subject = f" · {r['subject']}" if r["subject"] else ""
    return f"【邮件#{r['id']} · {when} · {who}{subject}】\n{(r['body'] or '').strip()[:ITEM_CHARS]}"


def pick_items(db: sqlite3.Connection, offer_id: int, mine: str) -> list[tuple[str, sqlite3.Row, str]]:
    """The messages and mails the model reads, as (source, row, text), oldest first: all of them while they fit, else the newest."""
    items = [("message", r, message_text(r)) for r in db.execute("SELECT * FROM messages WHERE offer_id = ?", (offer_id,))]
    items += [("mail", r, mail_text(r, mine)) for r in db.execute("SELECT * FROM emails WHERE offer_id = ? AND excluded = 0", (offer_id,))]
    items.sort(key=lambda it: (it[1]["sent_at"] or "", it[1]["id"]), reverse=True)  # newest first
    picked, used = [], 0
    for it in items:
        used += min(len(it[1]["body"] or ""), ITEM_CHARS)
        if picked and used > TOTAL_CHARS:
            break
        picked.append(it)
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


def action_from_answer(item, urls: list[str], ids: dict[str, set[int]]) -> dict | None:
    """One to-do of the model's answer, cleaned up; None when it is not one (no title). ids = the ids that were read, by source."""
    if not isinstance(item, dict):
        return None
    title = unmask(str(item.get("title") or ""), urls).strip()[:120]
    if not title:
        return None
    due = read_when(item.get("due")) if item.get("due") else None
    date_only = due is not None and len(str(item["due"]).strip()) <= 10
    source = item.get("source") if item.get("source") in ids else None
    try:
        ref_id = int(item.get("ref_id"))
    except (TypeError, ValueError):
        ref_id = None
    if ref_id not in ids.get(source, ()):  # a number the model made up points at nothing
        source = ref_id = None
    return {
        "id": secrets.token_hex(4),
        "title": title,
        "detail": unmask(str(item.get("detail") or ""), urls).strip()[:800],
        "kind": item.get("kind") if item.get("kind") in KINDS else "other",
        "priority": item.get("priority") if item.get("priority") in PRIORITIES else "medium",
        "due": None if due is None else due.date().isoformat() if date_only else due.isoformat(timespec="minutes"),
        "source": source,
        "ref_id": ref_id,
        "url": answer_url(item.get("url"), urls)[:1000],
        "confirmed_at": None,
    }


def analyze_offer(db: sqlite3.Connection, offer: sqlite3.Row, lang: str) -> dict:
    mine = (get_login(db, "gmail").get("email") or "").strip().lower()
    picked = pick_items(db, offer["id"], mine)
    if not picked:
        raise HTTPException(400, detail={"code": "analyze.no_items"})
    now = datetime.now()
    first = min((date.fromisoformat(r["sent_at"][:10]) for _, r, _ in picked if r["sent_at"]), default=now.date())
    system = ANALYZE_PROMPT.format(company=offer["company"], today=now.date().isoformat(), weekday=WEEKDAYS[now.weekday()],
                                   calendar=date_table(first, now.date()), note_lang=NOTE_LANG[lang], limit=MAX_ACTIONS)
    thread, urls = mask_urls("\n\n".join(text for _, _, text in picked))
    user = "\n\n".join(["\n".join(offer_facts(db, offer)), "往来（旧→新）：\n\n" + thread])
    try:
        out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model_name(), temperature=0.2)
    except ResearchError as e:
        raise HTTPException(502, detail={"code": e.code, "params": e.params})
    ids = {src: {r["id"] for s, r, _ in picked if s == src} for src in ("message", "mail")}
    items = out.get("actions")
    found = [a for a in (action_from_answer(i, urls, ids) for i in items) if a] if isinstance(items, list) else []
    # what is overdue first, then by the model's priority, then by date (whether one is overdue is not saved: it changes with time)
    found.sort(key=lambda a: (not is_overdue(a["due"], now), PRIORITIES.index(a["priority"]), a["due"] or "9999"))
    waiting = out.get("waiting")
    waiting = [w for w in (unmask(str(w), urls).strip()[:300] for w in waiting) if w][:MAX_WAITING] if isinstance(waiting, list) else []
    summary = unmask(str(out.get("summary") or ""), urls).strip()[:800]
    if not (summary or found or waiting):
        raise HTTPException(502, detail={"code": "analyze.empty"})
    return {"summary": summary, "actions": found[:MAX_ACTIONS], "waiting": waiting,
            "message_count": len(ids["message"]), "mail_count": len(ids["mail"]),
            "latest_message_id": max(ids["message"], default=0), "latest_mail_id": max(ids["mail"], default=0)}


def analysis_dict(row: sqlite3.Row) -> dict:
    out = {"mail_count": 0, "latest_mail_id": 0, **json.loads(row["result"]), "created_at": row["created_at"]}
    for i, a in enumerate(out["actions"]):
        a.setdefault("id", f"a{i}")  # saved before to-dos had ids
        a.setdefault("confirmed_at", row["confirmed_at"])  # saved when the analysis was confirmed as a whole
        if "source" not in a:  # saved when only messages were read: the to-do came from a message
            message_id = a.pop("message_id", None)
            a["source"], a["ref_id"] = ("message", message_id) if message_id else (None, None)
    return out


def carry_confirmed(old: dict | None, actions: list[dict]) -> None:
    """A new analysis lists the open to-dos again: one the user had confirmed stays confirmed (the same title, or the same
    source, kind and due; each old to-do carries over to at most one new one)."""
    left = [a for a in (old["actions"] if old else []) if a["confirmed_at"]]
    for a in actions:
        for o in left:
            if o["title"] == a["title"] or (o["source"] and (o["source"], o["ref_id"], o["kind"], o["due"]) == (a["source"], a["ref_id"], a["kind"], a["due"])):
                a["confirmed_at"] = o["confirmed_at"]
                left.remove(o)
                break


def get_analysis(db: sqlite3.Connection, offer_id: int) -> dict | None:
    row = db.execute("SELECT * FROM message_analyses WHERE offer_id = ?", (offer_id,)).fetchone()
    return analysis_dict(row) if row else None


def check_offer(db: sqlite3.Connection, offer_id: int) -> sqlite3.Row:
    offer = db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
    if offer is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    return offer


@router.get("/offers/{offer_id}/analysis")
def read_analysis(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    """The saved AI 分析 of this company's messages and mails, or null when there is none yet (keys: see the module docstring,
    plus created_at and confirmed_at)."""
    check_offer(db, offer_id)
    return get_analysis(db, offer_id)


@router.post("/offers/{offer_id}/analyze")
def analyze(offer_id: int, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """AI reads this company's messages and mails (one DeepSeek call), the result replaces the saved analysis of the company
    (not confirmed yet) and is returned like GET .../analysis. Nothing is sent anywhere."""
    content = analyze_offer(db, check_offer(db, offer_id), lang)
    carry_confirmed(get_analysis(db, offer_id), content["actions"])
    db.execute("INSERT OR REPLACE INTO message_analyses (offer_id, result, created_at, confirmed_at) VALUES (?, ?, ?, NULL)",
               (offer_id, json.dumps(content, ensure_ascii=False), now_iso()))
    db.commit()
    return get_analysis(db, offer_id)


def set_confirmed(db: sqlite3.Connection, offer_id: int, action_id: str, at: str | None) -> dict:
    """Sets (or, with None, clears) the 已确认 time of one to-do and returns the analysis. The saved result is written back as
    read, so what an older analysis lacked (ids, the confirmation of the whole) is kept from now on; its row's own confirmed_at is retired."""
    analysis = get_analysis(db, offer_id)
    if analysis is None:
        raise HTTPException(404, detail={"code": "analyze.not_found"})
    action = next((a for a in analysis["actions"] if a["id"] == action_id), None)
    if action is None:
        raise HTTPException(404, detail={"code": "analyze.action_not_found"})
    action["confirmed_at"] = at
    saved = {k: v for k, v in analysis.items() if k != "created_at"}
    db.execute("UPDATE message_analyses SET result = ?, confirmed_at = NULL WHERE offer_id = ?", (json.dumps(saved, ensure_ascii=False), offer_id))
    db.commit()
    return analysis


@router.post("/offers/{offer_id}/analysis/actions/{action_id}/confirm")
def confirm_action(offer_id: int, action_id: str, db: sqlite3.Connection = Depends(get_db)):
    """已确认: the user has read this to-do; the page folds its card. Returns the analysis. A new analysis keeps it for a to-do it lists again."""
    return set_confirmed(db, offer_id, action_id, now_iso())


@router.delete("/offers/{offer_id}/analysis/actions/{action_id}/confirm")
def unconfirm_action(offer_id: int, action_id: str, db: sqlite3.Connection = Depends(get_db)):
    """Takes the 已确认 of a to-do back (its card opens again). Returns the analysis."""
    return set_confirmed(db, offer_id, action_id, None)
