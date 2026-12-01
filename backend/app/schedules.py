import json
import sqlite3
from datetime import date, datetime, timedelta
from typing import get_args

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import ValidationError

from .database import add_coded_event, get_db, now_iso
from .i18n import get_lang
from .research import ResearchError, _chat, model_name
from .schemas import ACTIVE_STATUSES, ScheduleIn, ScheduleParseIn, SchedulePatch, ScheduleType

router = APIRouter(prefix="/api")

SCHEDULE_SELECT = (
    "SELECT s.*, o.company, o.position, o.status AS offer_status"
    " FROM schedules s JOIN offers o ON o.id = s.offer_id"
)
TEXT_FIELDS = {"location", "url", "note"}
NULLABLE_FIELDS = {"end_at", "remind_minutes"}  # sent as null = clear
# timeline event type a 日程 is recorded as
EVENT_TYPE = {"interview": "interview", "casual": "casual", "briefing": "casual", "test": "test"}
# the timeline entry of a 日程 (its title_params carry the schedule id)
EVENT_WHERE = "title_code = 'events.schedule_added' AND json_extract(title_params, '$.id') = ?"


def sync_event(db: sqlite3.Connection, schedule: dict) -> None:
    """Keep the 进展 entry of a 日程 in step with it (the form autosaves, so the first save is rarely the final one)."""
    db.execute(
        f"UPDATE events SET type = ?, title_params = ?, happened_at = ?, note = ? WHERE offer_id = ? AND {EVENT_WHERE}",
        (EVENT_TYPE.get(schedule["type"], "note"),
         json.dumps({"id": schedule["id"], "title": schedule["title"], "type": schedule["type"]}, ensure_ascii=False),
         schedule["start_at"], schedule["note"], schedule["offer_id"], schedule["id"]),
    )


def local_iso(dt: datetime | None) -> str | None:
    return dt.replace(tzinfo=None).isoformat(timespec="seconds") if dt else None


def schedule_dict(row) -> dict:
    out = dict(row)
    out["all_day"] = bool(out["all_day"])
    out["done"] = bool(out["done"])
    return out


def get_schedule(db: sqlite3.Connection, schedule_id: int) -> dict:
    row = db.execute(f"{SCHEDULE_SELECT} WHERE s.id = ?", (schedule_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.schedule_not_found"})
    return schedule_dict(row)


def offer_schedules(db: sqlite3.Connection, offer_id: int) -> list[dict]:
    return [schedule_dict(r) for r in db.execute(f"{SCHEDULE_SELECT} WHERE s.offer_id = ? ORDER BY s.start_at, s.id", (offer_id,))]


def normalize(values: dict) -> dict:
    """All-day schedules start at 00:00; their end (if any) is a later day at 00:00, otherwise none."""
    if values.get("all_day"):
        if values.get("start_at"):
            values["start_at"] = values["start_at"][:10] + "T00:00:00"
        end = values.get("end_at")
        values["end_at"] = end[:10] + "T00:00:00" if end and values.get("start_at") and end[:10] > values["start_at"][:10] else None
    return values


@router.get("/schedules")
def list_schedules(start: date, end: date, db: sqlite3.Connection = Depends(get_db)):
    """Everything the calendar shows between start and end (inclusive dates): schedules plus the
    reply deadlines of open offers and the deadlines of unsubmitted エントリーシート versions."""
    lo, hi = start.isoformat(), (end + timedelta(days=1)).isoformat()
    schedules = [
        schedule_dict(r)
        for r in db.execute(f"{SCHEDULE_SELECT} WHERE s.start_at >= ? AND s.start_at < ? ORDER BY s.start_at, s.id", (lo, hi))
    ]
    active_in = f"({','.join('?' * len(ACTIVE_STATUSES))})"
    deadlines = [
        {**dict(r), "kind": "offer"}
        for r in db.execute(
            f"SELECT id AS offer_id, company, position, deadline AS date, NULL AS sheet_id, NULL AS version_id, '' AS name"
            f" FROM offers WHERE deadline >= ? AND deadline < ? AND status IN {active_in}",
            (lo, hi, *ACTIVE_STATUSES),
        )
    ] + [
        {**dict(r), "kind": "es"}
        for r in db.execute(
            "SELECT v.offer_id, o.company, o.position, v.deadline AS date, v.sheet_id, v.id AS version_id,"
            " s.title || ' · ' || v.name AS name"
            " FROM es_versions v JOIN entry_sheets s ON s.id = v.sheet_id LEFT JOIN offers o ON o.id = v.offer_id"
            " WHERE v.deadline >= ? AND v.deadline < ? AND v.status = 'draft'",
            (lo, hi),
        )
    ]
    deadlines.sort(key=lambda d: d["date"])
    return {"schedules": schedules, "deadlines": deadlines}


@router.get("/schedules/upcoming")
def upcoming_schedules(days: int = 14, db: sqlite3.Connection = Depends(get_db)):
    """Unfinished schedules from the start of today on, for the reminders and the calendar's side list."""
    today = date.today()
    hi = (today + timedelta(days=max(1, min(days, 60)) + 1)).isoformat()
    return [
        schedule_dict(r)
        for r in db.execute(
            f"{SCHEDULE_SELECT} WHERE s.done = 0 AND s.start_at >= ? AND s.start_at < ? ORDER BY s.start_at, s.id",
            (today.isoformat(), hi),
        )
    ]


def check_offer(db: sqlite3.Connection, offer_id: int) -> None:
    if db.execute("SELECT 1 FROM offers WHERE id = ?", (offer_id,)).fetchone() is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})


def insert_schedule(db: sqlite3.Connection, offer_id: int, payload: ScheduleIn) -> int:
    """Stores a new 日程 (the caller commits) and returns its id."""
    data = payload.model_dump()
    data.update(start_at=local_iso(data["start_at"]), end_at=local_iso(data["end_at"]))
    data = normalize(data)
    data["offer_id"] = offer_id
    data["created_at"] = data["updated_at"] = now_iso()
    cols = ", ".join(data)
    schedule_id = db.execute(f"INSERT INTO schedules ({cols}) VALUES ({', '.join('?' * len(data))})", list(data.values())).lastrowid
    db.execute("UPDATE offers SET updated_at = ? WHERE id = ?", (data["updated_at"], offer_id))
    # a new 日程 also goes into the 进展 timeline, dated at its start
    add_coded_event(db, offer_id, EVENT_TYPE.get(data["type"], "note"), "events.schedule_added", data["start_at"],
                    {"id": schedule_id, "title": data["title"], "type": data["type"]}, note=data["note"])
    return schedule_id


@router.post("/offers/{offer_id}/schedules", status_code=201)
def create_schedule(offer_id: int, payload: ScheduleIn, db: sqlite3.Connection = Depends(get_db)):
    check_offer(db, offer_id)
    schedule_id = insert_schedule(db, offer_id, payload)
    db.commit()
    return get_schedule(db, schedule_id)


# ---------- reading 日程 out of a message ----------

NOTE_LANG = {"zh": "用简体中文写", "en": "write in English", "ja": "日本語で書く"}
WEEKDAYS = ("月", "火", "水", "木", "金", "土", "日")
PARSE_PROMPT = """你是求职日程助手。下面是一条来自公司「{company}」的消息或邮件，请找出其中已经确定、求职者需要出席或赶上的日程：面试、面谈、说明会、笔试 / 适性检查、实习、材料提交或回复的截止等。
规则：
- 只提取文中明确写出的日期，不要猜。让求职者从多个候选日期里挑选的（还没有确定），不要提取；已取消的也不要。
- 参考日期是这条消息的发送日：{ref}（{weekday}曜日）。文中日期没写年份时，取不早于参考日期的最近一年（注意跨年）；日期后括号里的星期可以用来核对年份。时间一律是日本当地时间。
- start_at 写成 YYYY-MM-DDTHH:MM；只有日期、没有时刻时写成 YYYY-MM-DD，并把 all_day 设为 true。文中只给了开始时刻时 end_at 为 null；给了结束时刻或时长（如「60分」）时算出 end_at。
- type 从这些里选一个：interview（面试 / 面接 / 选考面谈）、casual（カジュアル面談 / 座谈 / 说明性质的面谈）、briefing（说明会 / セミナー）、test（笔试 / 适性检查 / Web テスト）、internship（实习 / インターン）、deadline（材料提交、回复、报名等截止）、other。
- title 简短，沿用原文的叫法（如「一次面談」「会社説明会」），不要带公司名。
- location：线下写地址 / 会场，线上写会议平台名（如 Microsoft Teams）。url：会议链接，原样照抄，没有就空字符串。
- note（{note_lang}）：一两句话，写这项日程要准备或提交的东西和期限（如必要书类、持ち物、联系人、注意事项）。没有就空字符串。
- 一条消息里有几项日程就分别列出，例如「一次面谈」和「面谈前一天截止的材料提交」是两项。
- 没有可提取的日程时返回 {{"schedules": []}}。
只输出一个 JSON 对象：{{"schedules": [{{"type": "interview", "title": "一次面談", "start_at": "2026-12-07T13:00", "end_at": null, "all_day": false, "location": "Microsoft Teams", "url": "https://…", "note": "…"}}]}}"""


def read_when(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).strip()).replace(tzinfo=None)
    except ValueError:
        return None


def clip(item: dict, key: str, limit: int) -> str:
    return str(item.get(key) or "").strip()[:limit]


def schedule_from_answer(item) -> ScheduleIn | None:
    """One schedule of the model's answer, cleaned up; None when it cannot be one (no readable start, ...)."""
    if not isinstance(item, dict):
        return None
    start = read_when(item.get("start_at"))
    if start is None:
        return None
    all_day = bool(item.get("all_day")) or len(str(item["start_at"]).strip()) <= 10  # a date alone has no time
    end = read_when(item.get("end_at")) if item.get("end_at") else None
    if end is not None and end < start:
        end = None
    kind = item.get("type") if item.get("type") in get_args(ScheduleType) else "other"
    try:
        return ScheduleIn(
            type=kind, title=clip(item, "title", 300) or kind, start_at=start, end_at=end, all_day=all_day,
            location=clip(item, "location", 300), url=clip(item, "url", 1000), note=clip(item, "note", 5000),
        )
    except ValidationError:
        return None


def parse_schedules(company: str, payload: ScheduleParseIn, lang: str) -> list[ScheduleIn]:
    """DeepSeek reads the appointments out of the message; returns them as schedules, nothing is saved."""
    ref = payload.sent_at or datetime.now()
    system = PARSE_PROMPT.format(company=company, ref=ref.date().isoformat(), weekday=WEEKDAYS[ref.weekday()], note_lang=NOTE_LANG[lang])
    user = "\n\n".join(filter(None, [f"主题：{payload.subject.strip()}" if payload.subject.strip() else "", payload.text.strip()]))
    out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model_name(), temperature=0)
    items = out.get("schedules")
    found = (schedule_from_answer(i) for i in items) if isinstance(items, list) else ()
    return [s for s in found if s is not None]


@router.post("/offers/{offer_id}/schedules/parse")
def parse_offer_schedules(offer_id: int, payload: ScheduleParseIn, db: sqlite3.Connection = Depends(get_db),
                          lang: str = Depends(get_lang)):
    """Reads the 日程 out of a message / mail of this company (one DeepSeek call) and adds them. One that is already there
    (same start) is left alone, so reading the same message twice adds nothing: {created: [...], existing: n}."""
    row = db.execute("SELECT company FROM offers WHERE id = ?", (offer_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    try:
        found = parse_schedules(row["company"], payload, lang)
    except ResearchError as e:
        raise HTTPException(502, detail={"code": e.code, "params": e.params})
    have = {r["start_at"] for r in db.execute("SELECT start_at FROM schedules WHERE offer_id = ?", (offer_id,))}
    created = []
    for s in found:
        start = normalize({"all_day": s.all_day, "start_at": local_iso(s.start_at), "end_at": None})["start_at"]
        if start in have:
            continue
        have.add(start)
        created.append(insert_schedule(db, offer_id, s))
    db.commit()
    return {"created": [get_schedule(db, i) for i in created], "existing": len(found) - len(created)}


@router.patch("/schedules/{schedule_id}")
def update_schedule(schedule_id: int, payload: SchedulePatch, db: sqlite3.Connection = Depends(get_db)):
    current = get_schedule(db, schedule_id)
    changes = payload.model_dump(exclude_unset=True)
    for key in list(changes):
        if changes[key] is None and key not in NULLABLE_FIELDS:
            if key in TEXT_FIELDS:
                changes[key] = ""
            else:
                del changes[key]
    for key in ("start_at", "end_at"):
        if key in changes:
            changes[key] = local_iso(changes[key])
    merged = normalize({**current, **changes})
    if merged["end_at"] is not None and merged["end_at"] < merged["start_at"]:
        raise HTTPException(422, detail={"code": "errors.schedule_end_before_start"})
    if not changes:
        return current
    changes.update({k: merged[k] for k in ("start_at", "end_at")})
    changes["updated_at"] = now_iso()
    db.execute(f"UPDATE schedules SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?", [*changes.values(), schedule_id])
    sync_event(db, get_schedule(db, schedule_id))
    db.commit()
    return get_schedule(db, schedule_id)


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: int, db: sqlite3.Connection = Depends(get_db)):
    if db.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,)).rowcount == 0:
        raise HTTPException(404, detail={"code": "errors.schedule_not_found"})
    db.execute(f"DELETE FROM events WHERE {EVENT_WHERE}", (schedule_id,))
    db.commit()
    return Response(status_code=204)
