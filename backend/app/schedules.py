import json
import re
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta
from typing import get_args
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import ValidationError

from .database import add_coded_event, get_db, now_iso
from .i18n import get_lang, output_rule
from .research import ResearchError, _chat, model_name
from .schemas import (ACTIVE_STATUSES, WAITING_LABELS, ScheduleIn, ScheduleParseIn, SchedulePatch, ScheduleType,
                      UnavailableDaysIn)
from .slack import notify_schedules

router = APIRouter(prefix="/api")

SCHEDULE_SELECT = (
    "SELECT s.*, o.company, o.position, o.status AS offer_status"
    " FROM schedules s JOIN offers o ON o.id = s.offer_id"
)
TEXT_FIELDS = {"location", "url", "note"}
NULLABLE_FIELDS = {"end_at", "remind_minutes"}  # sent as null = clear
# timeline event type a 日程 is recorded as
EVENT_TYPE = {"interview": "interview", "casual": "casual", "briefing": "casual", "test": "test", "aptitude": "test"}
# the timeline entry of a 日程 (its title_params carry the schedule id)
# offers that are over without a job (被拒绝 / 已拒绝 / 已结束): their 日程 leave the calendar and the reminders,
# they stay on the offer's own 日程 tab
DEAD_STATUSES = ("declined", "rejected", "closed")
LIVE_OFFER = f"o.status NOT IN ({','.join(repr(x) for x in DEAD_STATUSES)})"
# an offer (table offers, unaliased) answered on its site: its external_status is set and no longer one that waits,
# so its reply deadline is met (1 / 0)
REPLIED = "(" + " OR ".join(
    f"(external_source = '{site}' AND COALESCE(external_status, '') != ''"
    + "".join(f" AND external_status NOT LIKE '%{w}%'" for w in labels) + ")"
    for site, labels in WAITING_LABELS.items()
) + ")"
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
    out["due"] = bool(out["due"])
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
    """All-day schedules start at 00:00; their end (if any) is a later day at 00:00, otherwise none. A 截止 is a day with no end."""
    if values.get("due"):
        values["all_day"] = True
        values["end_at"] = None
    if values.get("all_day"):
        if values.get("start_at"):
            values["start_at"] = values["start_at"][:10] + "T00:00:00"
        end = values.get("end_at")
        values["end_at"] = end[:10] + "T00:00:00" if end and values.get("start_at") and end[:10] > values["start_at"][:10] else None
    return values


@router.get("/schedules")
def list_schedules(start: date, end: date, db: sqlite3.Connection = Depends(get_db)):
    """Everything the calendar shows between start and end (inclusive dates): schedules plus the
    reply deadlines of open offers and the deadlines of unsubmitted エントリーシート versions. A reply deadline of an
    offer already answered on its site comes with done = true."""
    lo, hi = start.isoformat(), (end + timedelta(days=1)).isoformat()
    schedules = [
        schedule_dict(r)
        # one that started earlier but runs into the range counts too (it shows on each of its days)
        for r in db.execute(f"{SCHEDULE_SELECT} WHERE {LIVE_OFFER} AND COALESCE(s.end_at, s.start_at) >= ? AND s.start_at < ?"
                            " ORDER BY s.start_at, s.id", (lo, hi))
    ]
    active_in = f"({','.join('?' * len(ACTIVE_STATUSES))})"
    deadlines = [
        {**dict(r), "kind": "offer", "done": bool(r["done"])}
        for r in db.execute(
            f"SELECT id AS offer_id, company, position, deadline AS date, NULL AS sheet_id, NULL AS version_id, '' AS name,"
            f" {REPLIED} AS done"
            f" FROM offers WHERE deadline >= ? AND deadline < ? AND status IN {active_in}",
            (lo, hi, *ACTIVE_STATUSES),
        )
    ] + [
        {**dict(r), "kind": "es", "done": False}
        for r in db.execute(
            "SELECT v.offer_id, o.company, o.position, v.deadline AS date, v.sheet_id, v.id AS version_id,"
            " s.title || ' · ' || v.name AS name"
            " FROM es_versions v JOIN entry_sheets s ON s.id = v.sheet_id LEFT JOIN offers o ON o.id = v.offer_id"
            " WHERE v.deadline >= ? AND v.deadline < ? AND v.status = 'draft'",
            (lo, hi),
        )
    ]
    deadlines.sort(key=lambda d: d["date"])
    unavailable = [dict(r) for r in db.execute(
        "SELECT date, note FROM unavailable_days WHERE date >= ? AND date < ? ORDER BY date", (lo, hi))]
    return {"schedules": schedules, "deadlines": deadlines, "unavailable": unavailable}


# ---------- 不能参加的日子 ----------

@router.put("/unavailable-days")
def mark_unavailable(payload: UnavailableDaysIn, db: sqlite3.Connection = Depends(get_db)):
    """Marks the days as 不能参加; with a note, it is set on each of them."""
    note = (payload.note or "").strip()
    db.executemany(
        "INSERT INTO unavailable_days (date, note, created_at) VALUES (?, ?, ?)"
        f" ON CONFLICT(date) DO UPDATE SET note = {'excluded.note' if payload.note is not None else 'note'}",
        [(d.isoformat(), note, now_iso()) for d in payload.dates])
    db.commit()
    return Response(status_code=204)


@router.post("/unavailable-days/remove")
def unmark_unavailable(payload: UnavailableDaysIn, db: sqlite3.Connection = Depends(get_db)):
    db.executemany("DELETE FROM unavailable_days WHERE date = ?", [(d.isoformat(),) for d in payload.dates])
    db.commit()
    return Response(status_code=204)


UNAVAILABLE_AHEAD = 90  # how many days ahead the AI is told of


def unavailable_lines(db: sqlite3.Connection) -> list[str]:
    """The coming days the user cannot make, for a prompt: a run of days with the same note is one line."""
    today = date.today()
    rows = db.execute("SELECT date, note FROM unavailable_days WHERE date >= ? AND date < ? ORDER BY date",
                      (today.isoformat(), (today + timedelta(days=UNAVAILABLE_AHEAD)).isoformat())).fetchall()
    runs: list[list] = []  # [first, last, note]
    for r in rows:
        day = date.fromisoformat(r["date"])
        if runs and runs[-1][1] + timedelta(days=1) == day and runs[-1][2] == r["note"]:
            runs[-1][1] = day
        else:
            runs.append([day, day, r["note"]])

    def label(d: date) -> str:
        return f"{d.isoformat()}({WEEKDAYS[d.weekday()]})"

    return [(label(a) if a == b else f"{label(a)}～{label(b)}") + (f"（{note}）" if note else "") for a, b, note in runs]


@router.get("/schedules/upcoming")
def upcoming_schedules(days: int = 14, db: sqlite3.Connection = Depends(get_db)):
    """Unfinished schedules of live offers from the start of today on (also those that started earlier and are still
    running today), for the reminders and the calendar's side list."""
    today = date.today()
    hi = (today + timedelta(days=max(1, min(days, 60)) + 1)).isoformat()
    return [
        schedule_dict(r)
        for r in db.execute(
            f"{SCHEDULE_SELECT} WHERE {LIVE_OFFER} AND s.done = 0 AND COALESCE(s.end_at, s.start_at) >= ? AND s.start_at < ?"
            " ORDER BY s.start_at, s.id",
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
    schedules_changed()
    notify_schedules(db, [schedule_id])  # Slack 通知
    return schedule_id


def schedules_changed() -> None:
    """实时同步: the connected calendars sync a few seconds later (after the caller's commit)."""
    from .calsync.engine import schedules_changed as notify  # calsync imports this module
    notify()


@router.post("/offers/{offer_id}/schedules", status_code=201)
def create_schedule(offer_id: int, payload: ScheduleIn, db: sqlite3.Connection = Depends(get_db)):
    check_offer(db, offer_id)
    schedule_id = insert_schedule(db, offer_id, payload)
    db.commit()
    return get_schedule(db, schedule_id)


# ---------- reading 日程 out of a message ----------

NOTE_LANG = {"zh": "用简体中文写", "en": "write in English", "ja": "日本語で書く"}
WEEKDAYS = ("月", "火", "水", "木", "金", "土", "日")
CALENDAR_DAYS = 35  # how far the date table handed to the model reaches
SKIPPED_LIMIT = 6  # how many left-out passages the model may explain
PAST_REASON = {"zh": "已经过去（{when}）", "en": "already past ({when})", "ja": "すでに過去です（{when}）"}
SCHEDULE_FIELDS = """- start_at 写成 YYYY-MM-DDTHH:MM；只有日期、没有时刻时写成 YYYY-MM-DD，并把 all_day 设为 true（截止日没写时刻就是这种）。文中只给了开始时刻时 end_at 为 null；给了结束时刻或时长（如「60分」）时算出 end_at。
- 一条消息里有几项就分别列出，即使截止日相同也要各列一项：例如「动画视聴」和「适性检查受検」都是 7 日以内，就是两项，各有各的 title 和 url；「一次面談」和「面谈前一天截止的材料提交」也是两项。
- type 从这些里选一个：interview（面试 / 面接 / 选考面谈）、casual（カジュアル面談 / 座谈 / 说明性质的面谈）、briefing（说明会 / セミナー）、test（笔试 / Web テスト / 编程测试，含它的受検期限）、aptitude（适性检查 / 適性検査 / SPI / 玉手箱 / 性格检查，含它的受検期限）、internship（实习 / インターン）、deadline（动画视聴、材料提交、回复、报名等其余截止）、other。
- title 简短，沿用原文的叫法（如「一次面談」「会社説明会」），不要带公司名。截止类要写明是什么的截止，如「適性検査 受検期限」「動画視聴 期限」「ES 提出期限」。
- 正文里的链接已换成 〈URL1 域名〉 这样的标记。url：这一项要打开的链接，只写标记的编号（如 "URL2"），不要自己拼链接；按原文上下文（如「【動画視聴URL】」「【適性検査受検URL】」）对应到各自的那一项，没有对应链接就空字符串。マイページ的登录链接不属于某一项，除非那一项本身就是登录 / 注册。note 里不要写链接。
- location：线下写地址 / 会场，线上写会议平台名（如 Microsoft Teams）。
- note（{note_lang}）：一两句话，写这项要准备或提交的东西和期限（如必要书类、持ち物、联系人、注意事项）；需要登录或受検时用的 ID / 受検番号也记在这里。没有就空字符串。
- quote：这一项在原文里的依据 —— 逐字摘抄原句（不改写、不翻译、不省略中间的字，链接标记照抄），30～150 字，要包含日期 / 时刻那一句。"""  # what one 日程 of an answer is made of; shared by the parse and the analysis prompts ({note_lang})
PARSE_PROMPT = """你是求职日程助手。下面是一条来自公司「{company}」的消息或邮件，请找出其中求职者需要出席或赶上的日程，每一项单独列出：面试、面谈、说明会、笔试、实习的时间，以及各种截止 —— 材料 / ES 提交，回复、报名、选择面谈日程，动画视聴，适性检查 / Web テスト 的受検期限，マイページ登録等。
规则：
- 日期只取文中写明、或能从文中确切换算出来的，不要猜。让求职者从多个候选日期里挑选的（还没有确定），候选日期本身不要提取；但「请在某日前回复 / 选择」的截止要提取。已取消的也不要。
- 参考日期是这条消息的发送日：{ref}（{weekday}曜日）。文中日期没写年份时，取不早于参考日期的最近一年（注意跨年）；日期后括号里的星期可以用来核对年份。时间一律是日本当地时间。
- 相对的期限要换算成具体日期，按下面的日历查，不要自己心算（「第 n 天」= 参考日期之后 n 天）：「本メール到着より7日以内」「7日以内に」「1週間以内」= 第 7 天；「本日中」= 第 0 天；「明日まで」= 第 1 天；「来週月曜」等照日历找；「月末」= 当月最后一天。「近日中」「今週中」「できるだけ早く」这类没有确定日子的不要提取。换算出来的，note 开头写明依据，如「原文：本メール到着より7日以内（按邮件发送日推算）」。
- 日历（第 n 天=日期）：{calendar}
{fields}
- reason（{note_lang}）：一句话说明这条消息里找到了什么、没找到什么，如「只列了候选日期，看不出求职者选了哪一天」。
- skipped：文中出现了日期 / 时间 / 期限相关内容、却没有提取的，每项 {{"quote": 原文原句（逐字摘抄）, "reason": 没提取的原因（{note_lang}）}}，如：几个候选日期里看不出求职者选了哪一个、「毎週水曜日」这类只有定期安排没有具体日期、已取消、「近日中」没有确定日子。最多 {skipped_limit} 项；没有这类内容时为空数组。
- 没有可提取的日程时 schedules 为空数组，reason 和 skipped 照常填写。
只输出一个 JSON 对象：{{"schedules": [{{"type": "interview", "title": "一次面談", "start_at": "2026-12-07T13:00", "end_at": null, "all_day": false, "location": "Microsoft Teams", "url": "URL1", "note": "…", "quote": "【日時】12月7日（月）13:00〜14:00 Microsoft Teams"}}, {{"type": "aptitude", "title": "適性検査 受検期限", "start_at": "2026-12-08", "end_at": null, "all_day": true, "location": "", "url": "URL2", "note": "…", "quote": "受検期限：12月8日（火）まで"}}], "reason": "找到 1 项面谈和 1 项适性检查期限", "skipped": [{{"quote": "12月10日（木）か12月11日（金）のいずれかをお選びください", "reason": "候选日期，求职者还没选定"}}]}}"""

URL_RE = re.compile(r"https?://[\x21-\x7e]+")  # ASCII only, so a following 。 or 」 is not taken along
URL_TAIL = ".,;:!?)]}>'\""
URL_MARK = re.compile(r"〈\s*URL(\d+)[^〉]*〉")


def mask_urls(text: str) -> tuple[str, list[str]]:
    """Links are swapped for 〈URL1 host〉 markers (a model copies a long tracking link wrongly, and it costs tokens);
    returns the text and the links, in the order of their numbers."""
    urls: list[str] = []

    def swap(m: re.Match) -> str:
        url = m.group().rstrip(URL_TAIL)
        if url not in urls:
            urls.append(url)
        return f"〈URL{urls.index(url) + 1} {urlsplit(url).hostname or ''}〉{m.group()[len(url):]}"

    return URL_RE.sub(swap, text), urls


def unmask(text: str, urls: list[str]) -> str:
    """A marker the model left in a text field becomes the link again."""
    return URL_MARK.sub(lambda m: urls[int(m.group(1)) - 1] if 0 < int(m.group(1)) <= len(urls) else "", text)


def answer_url(value, urls: list[str]) -> str:
    """The link of one answer item: a marker number ("URL2"); a link is only taken when it was in the message."""
    value = str(value or "").strip()
    if value in urls:
        return value
    m = re.match(r"〈?\s*URL\s*(\d+)", value)
    return urls[int(m.group(1)) - 1] if m and 0 < int(m.group(1)) <= len(urls) else ""


def calendar_hint(ref: date) -> str:
    days = (ref + timedelta(days=n) for n in range(CALENDAR_DAYS))
    return "，".join(f"{n}={d.isoformat()}({WEEKDAYS[d.weekday()]})" for n, d in enumerate(days))


def read_when(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).strip()).replace(tzinfo=None)
    except ValueError:
        return None


def clip(item: dict, key: str, limit: int, urls: list[str]) -> str:
    return unmask(str(item.get(key) or ""), urls).strip()[:limit]


ELLIPSIS = re.compile(r"…+|\.{3,}")


def fold(s: str) -> tuple[str, list[int]]:
    """s without white space, NFKC-folded (full-width 16：00 = 16:00), and the index in s of each folded character."""
    out, index = [], []
    for i, c in enumerate(s):
        for f in unicodedata.normalize("NFKC", c):
            if not f.isspace():
                out.append(f)
                index.append(i)
    return "".join(out), index


def locate(text: str, quote: str) -> list[int] | None:
    """Where a passage the model quoted stands in text: [start, end) in code points, or None when it is not found.
    White space and character width are ignored (a mail is hard-wrapped); a quote shortened with … spans from its first
    part to its last."""
    hay, index = fold(text)
    first = last = None
    for part in ELLIPSIS.split(quote):
        needle = fold(part)[0]
        if not needle:
            continue
        at = hay.find(needle, last or 0)
        if at < 0:
            return None
        if first is None:
            first = at
        last = at + len(needle)
    return None if first is None else [index[first], index[last - 1] + 1]


DUE_WORDS = ("期限", "締切", "締め切り", "〆切", "截止", "まで")


def is_due(kind: str, title: str) -> bool:
    """Whether a 日程 the model found is a 截止 (a point in time to be done by) rather than an appointment."""
    return kind == "deadline" or any(w in title for w in DUE_WORDS)


def schedule_from_answer(item, urls: list[str]) -> ScheduleIn | None:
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
    title = clip(item, "title", 300, urls) or kind
    try:
        return ScheduleIn(
            type=kind, title=title, start_at=start, end_at=end, all_day=all_day, due=is_due(kind, title),
            location=clip(item, "location", 300, urls), url=answer_url(item.get("url"), urls)[:1000],
            note=clip(item, "note", 5000, urls),
        )
    except ValidationError:
        return None


def parse_schedules(company: str, payload: ScheduleParseIn, lang: str) -> tuple[list[tuple[ScheduleIn, str, list[int] | None]], str, list[dict]]:
    """DeepSeek reads the appointments out of the message; returns (schedules each with the passage of the message it rests
    on and where that stands in payload.text, the model's one-line reason, the passages it left out with why), nothing is saved."""
    ref = payload.sent_at or datetime.now()
    system = PARSE_PROMPT.format(company=company, ref=ref.date().isoformat(), weekday=WEEKDAYS[ref.weekday()],
                                 calendar=calendar_hint(ref.date()), note_lang=NOTE_LANG[lang], skipped_limit=SKIPPED_LIMIT,
                                 fields=SCHEDULE_FIELDS.format(note_lang=NOTE_LANG[lang])) + output_rule(lang)
    text, urls = mask_urls(payload.text.strip())
    user = "\n\n".join(filter(None, [f"主题：{payload.subject.strip()}" if payload.subject.strip() else "", text]))
    out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model_name(), temperature=0)
    items = out.get("schedules")
    found = []
    for item in items if isinstance(items, list) else ():
        s = schedule_from_answer(item, urls)
        if s is not None:
            quote = clip(item, "quote", 600, urls)
            found.append((s, quote, locate(payload.text, quote) if quote else None))
    skipped = []
    for item in out.get("skipped") if isinstance(out.get("skipped"), list) else ():
        if isinstance(item, dict):
            quote, why = clip(item, "quote", 600, urls), clip(item, "reason", 300, urls)
            if quote or why:
                skipped.append({"quote": quote, "reason": why, "pos": locate(payload.text, quote) if quote else None})
    return found, clip(out, "reason", 300, urls), skipped[:SKIPPED_LIMIT]


def same_schedule(have: dict, new: dict) -> bool:
    """Whether a stored 日程 is the one just read. Same start is required; then the same type and title, or the same
    link (when both have one), or - without links - the same type or title. Two tasks due the same day stay two."""
    if have["start_at"] != new["start_at"]:
        return False
    if have["type"] == new["type"] and have["title"] == new["title"]:
        return True
    if have["url"] and new["url"]:
        return have["url"] == new["url"]
    return have["type"] == new["type"] or have["title"] == new["title"]


def is_past(schedule: dict, now: datetime) -> bool:
    """Whether a 日程 (start_at / end_at as local_iso gives them, all_day) is over: its end, or else its start, is behind
    now; an all-day one is over from the next day on. What was read out of a message and is over is not offered."""
    last = schedule["end_at"] or schedule["start_at"]
    return last[:10] < now.date().isoformat() if schedule["all_day"] else last < now.isoformat(timespec="seconds")


@router.post("/offers/{offer_id}/schedules/parse")
def parse_offer_schedules(offer_id: int, payload: ScheduleParseIn, db: sqlite3.Connection = Depends(get_db),
                          lang: str = Depends(get_lang)):
    """Reads the 日程 out of a message / mail of this company (one DeepSeek call) and returns them, soonest first, as
    {schedules: [...], reason, skipped: [...]}. Nothing is saved: the user confirms them (and may change them), then each kept
    one is created with POST /offers/{id}/schedules. duplicate = a 日程 that is already there (see same_schedule) or was listed
    before it. Every one carries quote (the passage of payload.text it rests on) and quote_pos ([start, end) of it in
    payload.text, in code points, null when it could not be found there); a 日程 that is over is not offered; skipped = [{quote, reason, pos}], the
    passages that mention a date or time but were not taken (the ones over included), with why; reason = what the model found in the message, in a line."""
    row = db.execute("SELECT company FROM offers WHERE id = ?", (offer_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    try:
        found, reason, skipped = parse_schedules(row["company"], payload, lang)
    except ResearchError as e:
        raise HTTPException(502, detail={"code": e.code, "params": e.params})
    have = [dict(r) for r in db.execute("SELECT start_at, type, title, url FROM schedules WHERE offer_id = ?", (offer_id,))]
    out, now = [], datetime.now()
    for s, quote, pos in sorted(found, key=lambda f: f[0].start_at):
        data = normalize({**s.model_dump(exclude={"done"}), "start_at": local_iso(s.start_at), "end_at": local_iso(s.end_at)})
        if is_past(data, now):  # not offered: it is over; the passage is listed with the ones left out, so the page can say why
            when = data["start_at"][:10] if data["all_day"] else data["start_at"][:16].replace("T", " ")
            skipped.append({"quote": quote, "reason": PAST_REASON[lang].format(when=when), "pos": pos})
            continue
        duplicate = any(same_schedule(h, data) for h in have)
        have.append(data)
        out.append({**data, "duplicate": duplicate, "quote": quote, "quote_pos": pos})
    return {"schedules": out, "reason": reason, "skipped": skipped}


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
    changes.update({k: merged[k] for k in ("start_at", "end_at", "all_day")})
    changes["updated_at"] = now_iso()
    db.execute(f"UPDATE schedules SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?", [*changes.values(), schedule_id])
    sync_event(db, get_schedule(db, schedule_id))
    db.commit()
    schedules_changed()
    return get_schedule(db, schedule_id)


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: int, db: sqlite3.Connection = Depends(get_db)):
    if db.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,)).rowcount == 0:
        raise HTTPException(404, detail={"code": "errors.schedule_not_found"})
    db.execute(f"DELETE FROM events WHERE {EVENT_WHERE}", (schedule_id,))
    db.commit()
    schedules_changed()
    return Response(status_code=204)
