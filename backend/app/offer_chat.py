"""问问 AI of the offer detail page: a chat with the AI chosen on the settings page about one company — what to do next,
how to prepare, what to watch out for. Each question goes with everything the app knows of the company (offer_brief):
the offer itself, its status and timeline, its 日程, the AI 分析 of its messages and mails (to-dos, what the user waits for),
the 公司背调 report, the 募集要項, the company's own messages and mails, its analyzed videos, the ES versions and the
逆質問 prepared for it. An offer has any number of conversations (offer_chat_threads, the list on the left of the page,
like a chat app's history); the latest turns of the conversation go along with each question.

One question per conversation is answered at a time; the question is saved before the AI is asked, so a page opened
meanwhile shows it as waiting (running). When the AI fails the question is taken back out (and the conversation it
would have begun) and the error goes to the page.
"""
import json
import re
import sqlite3
import threading
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from .analyze import get_analysis
from .database import get_db, now_iso
from .i18n import get_lang, output_rule
from .research import (SALARY_MARK, ResearchError, _chat, _first_hand, _offer_context, _postings, load_report,
                       model_name)
from .schedules import NOTE_LANG, WEEKDAYS, offer_schedules
from .schemas import STATUS_LABELS, ChatIn

router = APIRouter(prefix="/api/offers")

HISTORY_MESSAGES = 16  # earlier messages of the chat sent along with a question
FIRST_HAND_CHARS = 24000  # 募集要項 + messages + mails + videos together
REPORT_CHARS = 8000
EVENTS = 20  # latest timeline entries
REPORT_KEYS = ("official_name", "summary", "business", "financials", "reputation", "dispatch", "employment",
               "positives", "risks", "verify_at", "questions_to_ask")
CITATION = re.compile(r"\s*\[\d+\]")

PROMPT = """你是一名熟悉日本求职（新卒・中途）的求职顾问，在帮一名在日本求职的求职者推进公司「{company}」的选考。今天是 {today}（{weekday}）。
系统消息的最后是这个应用里关于这家公司的全部资料：基本信息、当前状态和时间线、日程、往来消息和邮件的 AI 分析（待办、在等对方的事）、公司背调、募集要项、企业的消息和邮件原文、说明会视频的内容、ES 和准备好的逆質問。
回答求职者的问题：
- 先根据资料里的具体事实回答（日期、截止、对方的要求、待办、联系方式），给出明确、能马上照着做的建议，按轻重缓急排列。需要回复或联系对方时，说清楚联系谁、用什么方式、什么时候之前、说什么。
- 被问到「接下来该做什么」时：先看已经过期或快到期的待办和日程，再看在等对方回复的事（等太久时建议怎么跟进），再给准备上的建议（ES、面试、逆質問、要确认的条件）。
- 资料里没有的信息直接说没有，不要编造日期、联系人、选考流程或公司情况；可以给一般性的建议，但要说明这是一般情况。
- 简洁，用 Markdown 排版（小标题、列表、**加粗**），不要写来源编号。
- 用{note_lang}回答；公司名、制度名等专有名词保留日文原文；求职者要日语邮件、话术或 ES 文案时，那部分用自然的日语写。
只输出一个 JSON 对象：{{"text": "回答（Markdown）"}}"""

_running: set[int] = set()  # conversations whose question is being answered
_lock = threading.Lock()


def fetch_offer(db: sqlite3.Connection, offer_id: int) -> dict:
    row = db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    return dict(row)


def _event_line(r) -> str:
    title = r["title"]
    if r["title_code"]:  # a system event: its code and params say what happened
        title = r["title_code"] + (f" {r['title_params']}" if r["title_params"] else "")
    return f"- {r['happened_at'][:16].replace('T', ' ')} {title}" + (f"：{r['note'][:300]}" if r["note"] else "")


def offer_brief(db: sqlite3.Connection, offer: dict) -> str:
    """Everything the app knows of the company, as prompt text (no login data: the マイページ password stays out)."""
    oid = offer["id"]
    now = datetime.now().isoformat(timespec="minutes")
    head = [_offer_context(offer), f"当前状态：{STATUS_LABELS.get(offer['status'], offer['status'])}"]
    for key, label in [("received_at", "收到 Offer"), ("deadline", "截止"), ("contact", "联系人")]:
        if offer.get(key):
            head.append(f"{label}：{offer[key]}")
    if offer.get("next_action"):
        head.append(f"求职者记下的下一步：{offer['next_action']}" + (f"（{offer['next_action_at']}）" if offer.get("next_action_at") else ""))
    salary = (offer.get("notes") or "").partition(SALARY_MARK)[2].strip()
    if salary:
        head.append(f"初任給・待遇（同步自求职网站）：{salary[:600]}")
    parts = ["【基本信息】\n" + "\n".join(head)]

    events = db.execute("SELECT * FROM events WHERE offer_id = ? ORDER BY happened_at DESC, id DESC LIMIT ?", (oid, EVENTS)).fetchall()
    if events:
        parts.append("【时间线（新→旧）】\n" + "\n".join(_event_line(r) for r in events))

    schedules = offer_schedules(db, oid)
    if schedules:
        lines = []
        for s in schedules:
            when = s["start_at"][:10] if s["all_day"] else s["start_at"][:16].replace("T", " ")
            state = "已完成" if s["done"] else ("已过去" if (s["end_at"] or s["start_at"]) < now else "未到")
            kind = "截止" if s["due"] else s["type"]
            extra = "".join(f" / {v}" for v in (s["location"], s["url"], (s["note"] or "")[:200]) if v)
            lines.append(f"- [{state}] {when} {kind}：{s['title']}{extra}")
        parts.append("【日程】\n" + "\n".join(lines))

    if analysis := get_analysis(db, oid):
        lines = [f"概要：{analysis['summary']}"] if analysis.get("summary") else []
        for a in analysis.get("actions", []):
            done = "已完成" if a.get("confirmed_at") else "未完成"
            due = f"，期限 {a['due']}" if a.get("due") else ""
            lines.append(f"- 待办[{done}，{a.get('priority', '')}{due}] {a['title']}：{(a.get('detail') or '')[:300]}")
        for w in analysis.get("waiting", []):
            confirmed = "（已确认）" if w in (analysis.get("waiting_confirmed") or {}) else ""
            lines.append(f"- 在等对方{confirmed}：{w}")
        if lines:
            parts.append(f"【往来消息和邮件的 AI 分析（{analysis.get('created_at', '')[:16]}）】\n" + "\n".join(lines))

    if report := load_report(db, offer["company"]):
        facts = {k: report[k] for k in REPORT_KEYS if report.get(k)}
        if facts:
            parts.append("【公司背调】\n" + CITATION.sub("", json.dumps(facts, ensure_ascii=False))[:REPORT_CHARS])

    if first := _first_hand(db, oid, _postings(db, oid)):
        parts.append(first[:FIRST_HAND_CHARS])

    versions = db.execute("SELECT name, status, deadline FROM es_versions WHERE offer_id = ?", (oid,)).fetchall()
    if versions:
        parts.append("【这家公司的 ES】\n" + "\n".join(
            f"- {v['name']}：{v['status']}" + (f"，提出期限 {v['deadline']}" if v["deadline"] else "") for v in versions))

    questions = db.execute("SELECT question, note FROM interview_questions WHERE offer_id = ? ORDER BY starred DESC, id LIMIT 20", (oid,)).fetchall()
    if questions:
        parts.append("【准备好的逆質問】\n" + "\n".join(f"- {q['question']}" for q in questions))
    return "\n\n".join(parts)


def thread_list(db: sqlite3.Connection, offer_id: int) -> list[dict]:
    """The conversations of an offer, the latest first, each with running: a question of it is being answered."""
    with _lock:
        running = set(_running)
    return [{**dict(r), "running": r["id"] in running} for r in db.execute(
        "SELECT t.id, t.title, t.created_at, t.updated_at, COUNT(c.id) AS count FROM offer_chat_threads t"
        " LEFT JOIN offer_chats c ON c.thread_id = t.id WHERE t.offer_id = ? GROUP BY t.id ORDER BY t.updated_at DESC, MAX(c.id) DESC, t.id DESC",
        (offer_id,))]


def fetch_thread(db: sqlite3.Connection, offer_id: int, thread_id: int) -> dict:
    row = db.execute("SELECT * FROM offer_chat_threads WHERE id = ? AND offer_id = ?", (thread_id, offer_id)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.chat_not_found"})
    return dict(row)


def thread_view(db: sqlite3.Connection, offer_id: int, thread_id: int) -> dict:
    """{thread_id, messages, running, threads}: one conversation, and the list on the left."""
    messages = [dict(r) for r in db.execute(
        "SELECT id, role, content, model, created_at FROM offer_chats WHERE thread_id = ? ORDER BY id", (thread_id,))]
    with _lock:
        running = thread_id in _running
    return {"thread_id": thread_id, "messages": messages, "running": running, "threads": thread_list(db, offer_id)}


@router.get("/{offer_id}/chats")
def list_threads(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    fetch_offer(db, offer_id)
    return thread_list(db, offer_id)


@router.get("/{offer_id}/chats/{thread_id}")
def read_thread(offer_id: int, thread_id: int, db: sqlite3.Connection = Depends(get_db)):
    fetch_thread(db, offer_id, thread_id)
    return thread_view(db, offer_id, thread_id)


@router.post("/{offer_id}/chats")
def ask(offer_id: int, payload: ChatIn, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """Asks the AI in a conversation (thread_id null: a new one, titled by this question). It takes a while: the answer
    comes in this response -> thread_view."""
    offer = fetch_offer(db, offer_id)
    if payload.thread_id is None:
        now = now_iso()
        thread_id = db.execute("INSERT INTO offer_chat_threads (offer_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                               (offer_id, payload.text.replace("\n", " ")[:80], now, now)).lastrowid
        db.commit()
    else:
        thread_id = fetch_thread(db, offer_id, payload.thread_id)["id"]
    with _lock:
        if thread_id in _running:
            raise HTTPException(409, detail={"code": "errors.chat_running"})
        _running.add(thread_id)
    try:
        history = [{"role": r["role"], "content": r["content"]} for r in db.execute(
            "SELECT role, content FROM (SELECT id, role, content FROM offer_chats WHERE thread_id = ? ORDER BY id DESC LIMIT ?)"
            " ORDER BY id", (thread_id, HISTORY_MESSAGES))]
        question_id = db.execute(
            "INSERT INTO offer_chats (offer_id, thread_id, role, content, created_at) VALUES (?, ?, 'user', ?, ?)",
            (offer_id, thread_id, payload.text, now_iso())).lastrowid
        db.execute("UPDATE offer_chat_threads SET updated_at = ? WHERE id = ?", (now_iso(), thread_id))
        db.commit()
        today = datetime.now()
        system = PROMPT.format(company=offer["company"], today=today.date().isoformat(), weekday=WEEKDAYS[today.weekday()],
                               note_lang=NOTE_LANG[lang]) + output_rule(lang)
        system += "\n\n===== 资料 =====\n" + offer_brief(db, offer)
        model = model_name()
        try:
            out = _chat([{"role": "system", "content": system}, *history, {"role": "user", "content": payload.text}], model, temperature=0.4)
            text = str(out.get("text") or "").strip()
            if not text:
                raise HTTPException(502, detail={"code": "errors.chat_empty"})
        except (ResearchError, HTTPException) as e:
            # the question is taken back (the page puts it in the box again); a new conversation it began goes with it
            db.execute("DELETE FROM offer_chats WHERE id = ?", (question_id,))
            if payload.thread_id is None:
                db.execute("DELETE FROM offer_chat_threads WHERE id = ?", (thread_id,))
            db.commit()
            if isinstance(e, HTTPException):
                raise
            raise HTTPException(502, detail={"code": e.code, "params": e.params}) from e
        db.execute("INSERT INTO offer_chats (offer_id, thread_id, role, content, model, created_at) VALUES (?, ?, 'assistant', ?, ?, ?)",
                   (offer_id, thread_id, text[:40000], model, now_iso()))
        db.commit()
    finally:
        with _lock:
            _running.discard(thread_id)
    return thread_view(db, offer_id, thread_id)


@router.delete("/{offer_id}/chats/{thread_id}")
def delete_thread(offer_id: int, thread_id: int, db: sqlite3.Connection = Depends(get_db)):
    fetch_thread(db, offer_id, thread_id)
    with _lock:
        if thread_id in _running:
            raise HTTPException(409, detail={"code": "errors.chat_running"})
    db.execute("DELETE FROM offer_chat_threads WHERE id = ?", (thread_id,))
    db.commit()
    return thread_list(db, offer_id)
