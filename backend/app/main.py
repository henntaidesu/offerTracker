import asyncio
import json
import sqlite3
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .database import (IMAGES_DIR, add_coded_event, add_event, connect, event_dict, get_db, get_settings, init_db, now_iso,
                       save_settings)
from .i18n import get_lang
from .logos import cached_logo, forget_logo, load_logo
from .llm import router as ai_router
from .llm import status as ai_status
from .research import (batch_research, benchmark, benchmark_offer, clear_report, key_status, list_runs,
                       load_report, load_run, relative_score, research_jobs, save_api_key)
from .research import meta as research_meta
from .schemas import (ACTIVE_STATUSES, can_move, EventIn, ImageGroupIn, ImagePatch, MessagePatch, OfferIn,
                      OfferPatch, SettingsPatch, SetupIn)
from .entry_sheets import ensure_all_standard
from .analyze import analysis_dict
from .analyze import router as analyze_router
from .auto_ai import settings_saved
from .calsync import router as calendar_router
from .entry_sheets import router as entry_sheets_router
from .mail import apply_exclusions, offer_mails
from .mail import router as mail_router
from .media import MEDIA_MAX_BYTES, MEDIA_TYPES
from .media import cancel as cancel_media
from .media import router as media_router
from .outbox import router as outbox_router
from .outbox import start_outbox, stop_outbox
from .questions import router as questions_router
from .schedules import LIVE_OFFER, SCHEDULE_SELECT, offer_schedules, schedule_dict
from .site_action import router as site_action_router
from .schedules import router as schedules_router
from .sync import JOBS, login_status, save_login
from .sync.base import get_login
from .sync_tasks import router as sync_tasks_router
from .sync_tasks import start_scheduler, stop_scheduler
from .system import exit_if_restarting, start_update_checker, stop_update_checker
from .system import router as system_router

FRONTEND_DIST = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "frontend" / "dist"
TEXT_FIELDS = {"position", "source", "source_url", "location", "work_style", "contact", "next_action", "next_action_note", "next_action_type", "tags", "notes",
               "mypage_url", "mypage_account", "mypage_password"}
IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "image/bmp": ".bmp"}
IMAGE_MAX_BYTES = 20 * 1024 * 1024
SORTS = {
    "updated": "o.updated_at DESC",
    "received": "o.received_at IS NULL, o.received_at DESC, o.id DESC",
    "deadline": "o.deadline IS NULL, o.deadline ASC",
    "salary": "COALESCE(o.salary_max, o.salary_min) IS NULL, COALESCE(o.salary_max, o.salary_min) DESC",
    "rating": "o.rating DESC, o.updated_at DESC",
    "research": "research_score IS NULL, research_score DESC",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with connect() as conn:
        ensure_all_standard(conn)  # every sheet carries the built-in questions, including ones made before they existed
        apply_exclusions(conn)  # the stored mails agree with the list of excluded senders (also after an upgrade)
    start_scheduler()  # scheduled site syncs (settings page)
    start_outbox()  # replies waiting for their time (also the ones that fell due while the app was closed)
    start_update_checker()  # 自动检查更新 / 自动更新 (settings page → 系统管理)
    yield
    stop_outbox()
    stop_scheduler()
    stop_update_checker()
    exit_if_restarting()  # 更新系统: backend/serve.py starts the backend again with the new code


app = FastAPI(title="Offer Manager API", lifespan=lifespan)
app.include_router(entry_sheets_router)
app.include_router(schedules_router)
app.include_router(sync_tasks_router)
app.include_router(system_router)
app.include_router(calendar_router)
app.include_router(questions_router)
app.include_router(mail_router)
app.include_router(outbox_router)
app.include_router(site_action_router)
app.include_router(analyze_router)
app.include_router(media_router)
app.include_router(ai_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:10010", "http://127.0.0.1:10010"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def fetch_offer(db: sqlite3.Connection, offer_id: int) -> dict:
    row = db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    return dict(row)


def offer_detail(db: sqlite3.Connection, offer_id: int) -> dict:
    offer = fetch_offer(db, offer_id)
    offer["events"] = [
        event_dict(r)
        for r in db.execute(
            "SELECT * FROM events WHERE offer_id = ? ORDER BY happened_at DESC, id DESC", (offer_id,)
        )
    ]
    offer["postings"] = [  # raw site JSON (data) stays in the DB
        dict(r)
        for r in db.execute(
            "SELECT id, external_id, title, url, salary_monthly, summary, published_at, fetched_at "
            "FROM job_postings WHERE offer_id = ? ORDER BY salary_monthly DESC, id", (offer_id,)
        )
    ]
    offer["messages"] = [  # newest first
        {**dict(r), "unread": bool(r["unread"])}
        for r in db.execute(
            "SELECT id, direction, sender, category, body, sent_at, unread FROM messages WHERE offer_id = ? "
            "ORDER BY sent_at DESC, id DESC", (offer_id,)
        )
    ]
    offer["schedules"] = offer_schedules(db, offer_id)
    offer["emails"] = offer_mails(db, offer_id)
    offer["entry_versions"] = [  # エントリーシート versions tied to this offer
        dict(r)
        for r in db.execute(
            "SELECT v.id, v.name, v.status, v.deadline, s.id AS sheet_id, s.title AS sheet_title "
            "FROM es_versions v JOIN entry_sheets s ON s.id = v.sheet_id WHERE v.offer_id = ? ORDER BY v.id",
            (offer_id,),
        )
    ]
    # 逆質問 written for this company only (the 准备提问 button shows the count)
    offer["question_count"] = db.execute("SELECT COUNT(*) FROM interview_questions WHERE offer_id = ?", (offer_id,)).fetchone()[0]
    offer["image_groups"] = [
        dict(r) for r in db.execute("SELECT id, name FROM offer_image_groups WHERE offer_id = ? ORDER BY id", (offer_id,))
    ]
    # images, videos and audio recordings (mime tells them apart); analyzed = a video whose 视频分析 is done
    offer["images"] = [
        {**dict(r), "analyzed": bool(r["analyzed"])}
        for r in db.execute(
            "SELECT i.id, i.group_id, i.name, i.mime, i.size, i.created_at, a.result IS NOT NULL AS analyzed FROM offer_images i"
            " LEFT JOIN media_analyses a ON a.image_id = i.id WHERE i.offer_id = ? ORDER BY i.id", (offer_id,)
        )
    ]
    return offer


# ---------- offers ----------

# a schedule that is not done and not over yet: an all-day one lasts its whole (last) day; takes now twice
UPCOMING_SCHEDULE = (
    "s.done = 0 AND CASE WHEN s.all_day THEN substr(COALESCE(s.end_at, s.start_at), 1, 10) >= substr(?, 1, 10)"
    " ELSE COALESCE(s.end_at, s.start_at) >= ? END"
)
# what the company sent that is not opened yet: the messages a sync stored and the mails a fetch stored (the same two
# counts as the unread badges of the 消息 / 邮件 tabs on the offer page)
UNREAD_MESSAGES = "(SELECT COUNT(*) FROM messages m WHERE m.offer_id = o.id AND m.unread = 1)"
UNREAD_MAILS = "(SELECT COUNT(*) FROM emails m WHERE m.offer_id = o.id AND m.unread = 1)"


@app.get("/api/offers")
def list_offers(
    status: str | None = None,
    source: str | None = None,
    q: str | None = None,
    interest: str | None = None,
    sort: str = "received",
    db: sqlite3.Connection = Depends(get_db),
):
    sql = (
        "SELECT o.*, (SELECT COUNT(*) FROM events e WHERE e.offer_id = o.id) AS event_count,"
        " (SELECT r.score FROM company_reports r WHERE r.company = o.company) AS research_score,"
        " (SELECT json_extract(r.report, '$.dispatch.is_dispatch') FROM company_reports r"
        "  WHERE r.company = o.company) AS research_dispatch,"
        # latest past progress record; status / next events are left out since their own columns show them
        " (SELECT json_object('type', e.type, 'title', e.title, 'title_code', e.title_code,"
        "   'title_params', json(e.title_params), 'happened_at', e.happened_at)"
        "  FROM events e WHERE e.offer_id = o.id AND e.type NOT IN ('status', 'next') AND e.happened_at <= ?"
        "  ORDER BY e.happened_at DESC, e.id DESC LIMIT 1) AS latest_event,"
        # every schedule not yet over (an ongoing one still counts), soonest first; 截止 ones are left out, the list is
        # for the dated appointments (面试 / 说明会 / 笔试 ...)
        " (SELECT json_group_array(json(j)) FROM (SELECT json_object('id', s.id, 'type', s.type, 'title', s.title,"
        "   'start_at', s.start_at, 'end_at', s.end_at, 'all_day', s.all_day, 'due', s.due, 'location', s.location) AS j"
        f"  FROM schedules s WHERE s.offer_id = o.id AND s.type != 'deadline' AND {UPCOMING_SCHEDULE}"
        "  ORDER BY s.start_at, s.id)) AS upcoming_schedules,"
        f" {UNREAD_MESSAGES} AS unread_messages, {UNREAD_MAILS} AS unread_mails"
        " FROM offers o WHERE 1=1"
    )
    now = now_iso()
    params: list = [now, now, now]
    if status:
        statuses = [s for s in status.split(",") if s]
        sql += f" AND o.status IN ({','.join('?' * len(statuses))})"
        params += statuses
    if source:
        sql += " AND o.source = ?"
        params.append(source)
    if interest:
        sql += " AND o.interest = ?"
        params.append(interest)
    if q:
        sql += " AND (o.company LIKE ? OR o.position LIKE ? OR o.tags LIKE ? OR o.notes LIKE ? OR o.location LIKE ?)"
        params += [f"%{q}%"] * 5
    sql += f" ORDER BY {SORTS.get(sort, SORTS['received'])}"
    rows = [dict(r) for r in db.execute(sql, params)]
    bench = benchmark(db)
    for r in rows:
        r["latest_event"] = json.loads(r["latest_event"]) if r["latest_event"] else None
        r["upcoming_schedules"] = json.loads(r["upcoming_schedules"])
        r["research_relative"] = relative_score(r["research_score"], bench)
    return rows


@app.get("/api/offers/{offer_id}")
def get_offer(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    return offer_detail(db, offer_id)


@app.post("/api/offers", status_code=201)
def create_offer(payload: OfferIn, db: sqlite3.Connection = Depends(get_db)):
    data = payload.model_dump(mode="json")
    data["created_at"] = data["updated_at"] = now_iso()
    cols = ", ".join(data)
    marks = ", ".join("?" * len(data))
    offer_id = db.execute(f"INSERT INTO offers ({cols}) VALUES ({marks})", list(data.values())).lastrowid
    happened = f"{data['received_at']}T00:00:00" if data["received_at"] else data["created_at"]
    add_coded_event(db, offer_id, "status", "events.created", happened, {"status": data["status"]})
    db.commit()
    return offer_detail(db, offer_id)


@app.patch("/api/offers/{offer_id}")
def update_offer(offer_id: int, payload: OfferPatch, db: sqlite3.Connection = Depends(get_db)):
    current = fetch_offer(db, offer_id)
    changes = payload.model_dump(mode="json", exclude_unset=True)
    if "company" in changes and not changes["company"]:
        raise HTTPException(422, detail={"code": "errors.company_required"})
    if "status" in changes and changes["status"] is None:
        del changes["status"]
    for key in ("rating", "interest"):
        if changes.get(key) is None:
            changes.pop(key, None)
    if "status" in changes and not can_move(current["status"], changes["status"]):
        raise HTTPException(422, detail={
            "code": "errors.status_backward", "params": {"from": current["status"], "to": changes["status"]},
        })
    for key in TEXT_FIELDS & changes.keys():
        if changes[key] is None:
            changes[key] = ""
    merged = {**current, **changes}
    if merged["salary_min"] is not None and merged["salary_max"] is not None and merged["salary_min"] > merged["salary_max"]:
        raise HTTPException(422, detail={"code": "errors.salary_range"})
    if not changes:
        return offer_detail(db, offer_id)

    changes["updated_at"] = now_iso()
    assignments = ", ".join(f"{k} = ?" for k in changes)
    db.execute(f"UPDATE offers SET {assignments} WHERE id = ?", [*changes.values(), offer_id])
    if "status" in changes and changes["status"] != current["status"]:
        add_coded_event(
            db, offer_id, "status", "events.status_changed", changes["updated_at"],
            {"from": current["status"], "to": changes["status"]},
        )
    # 下一步行动 goes into the timeline: a new / changed one is recorded, clearing it marks the old one done
    keys = ("next_action", "next_action_at", "next_action_note", "next_action_type")
    nxt, nxt_at, nxt_note, nxt_type = (merged[k] for k in keys)
    if nxt and any(merged[k] != current[k] for k in keys):
        # kind = the record type the user typed (面试 / 笔试 / ...), shown as the timeline label
        add_coded_event(db, offer_id, "next", "events.next_action", changes["updated_at"],
                        {"text": nxt, "date": nxt_at or "", "kind": nxt_type}, note=nxt_note)
    elif not nxt and current["next_action"]:
        add_coded_event(db, offer_id, "next", "events.next_done", changes["updated_at"], {"text": current["next_action"]})
    db.commit()
    return offer_detail(db, offer_id)


@app.delete("/api/offers/{offer_id}", status_code=204)
def delete_offer(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    fetch_offer(db, offer_id)
    files = [r["filename"] for r in db.execute("SELECT filename FROM offer_images WHERE offer_id = ?", (offer_id,))]
    db.execute("DELETE FROM offers WHERE id = ?", (offer_id,))
    db.commit()
    for name in files:  # the rows went with the offer (cascade); the files have to be removed by hand
        (IMAGES_DIR / name).unlink(missing_ok=True)
    forget_logo(offer_id)
    return Response(status_code=204)


LOGO_SLOTS = asyncio.Semaphore(3)  # the first load of a list asks for every logo at once; few downloads at a time


@app.get("/api/offers/{offer_id}/logo")
async def offer_logo(offer_id: int):
    """The company's logo as a small PNG (made on the first request from the address the sync stored); 404 when it has none."""
    file = cached_logo(offer_id)
    if not file.exists():
        async with LOGO_SLOTS:
            file = await asyncio.to_thread(load_logo, offer_id)
    if file is None:
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    return FileResponse(file, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


# ---------- messages ----------

@app.post("/api/offers/{offer_id}/messages/read")
def read_offer_messages(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Marks every unread message of the company as read."""
    fetch_offer(db, offer_id)
    marked = db.execute("UPDATE messages SET unread = 0 WHERE offer_id = ? AND unread = 1", (offer_id,)).rowcount
    db.commit()
    return {"marked": marked}


@app.patch("/api/messages/{message_id}")
def update_message(message_id: int, payload: MessagePatch, db: sqlite3.Connection = Depends(get_db)):
    """Marks one message read (read true) or unread (false)."""
    if db.execute("UPDATE messages SET unread = ? WHERE id = ?", (0 if payload.read else 1, message_id)).rowcount == 0:
        raise HTTPException(404, detail={"code": "errors.message_not_found"})
    db.commit()
    return {"id": message_id, "unread": not payload.read}


# ---------- events ----------

@app.post("/api/offers/{offer_id}/events", status_code=201)
def create_event(offer_id: int, payload: EventIn, db: sqlite3.Connection = Depends(get_db)):
    fetch_offer(db, offer_id)
    add_event(db, offer_id, payload.type, payload.title,
              payload.happened_at.replace(tzinfo=None).isoformat(timespec="seconds"), payload.note)
    db.execute("UPDATE offers SET updated_at = ? WHERE id = ?", (now_iso(), offer_id))
    db.commit()
    return offer_detail(db, offer_id)


@app.delete("/api/events/{event_id}", status_code=204)
def delete_event(event_id: int, db: sqlite3.Connection = Depends(get_db)):
    if db.execute("DELETE FROM events WHERE id = ?", (event_id,)).rowcount == 0:
        raise HTTPException(404, detail={"code": "errors.event_not_found"})
    db.commit()
    return Response(status_code=204)


# ---------- images ----------

def fetch_image(db: sqlite3.Connection, image_id: int) -> dict:
    row = db.execute("SELECT * FROM offer_images WHERE id = ?", (image_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.image_not_found"})
    return dict(row)


def fetch_image_group(db: sqlite3.Connection, group_id: int) -> dict:
    row = db.execute("SELECT * FROM offer_image_groups WHERE id = ?", (group_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.image_group_not_found"})
    return dict(row)


def check_image_group(db: sqlite3.Connection, offer_id: int, group_id: int | None) -> None:
    """group_id must be None (未分组) or a group of this offer."""
    if group_id is not None and fetch_image_group(db, group_id)["offer_id"] != offer_id:
        raise HTTPException(404, detail={"code": "errors.image_group_not_found"})


@app.post("/api/offers/{offer_id}/image-groups", status_code=201)
def create_image_group(offer_id: int, payload: ImageGroupIn, db: sqlite3.Connection = Depends(get_db)):
    fetch_offer(db, offer_id)
    db.execute("INSERT INTO offer_image_groups (offer_id, name, created_at) VALUES (?, ?, ?)", (offer_id, payload.name, now_iso()))
    db.commit()
    return offer_detail(db, offer_id)


@app.patch("/api/image-groups/{group_id}")
def rename_image_group(group_id: int, payload: ImageGroupIn, db: sqlite3.Connection = Depends(get_db)):
    group = fetch_image_group(db, group_id)
    db.execute("UPDATE offer_image_groups SET name = ? WHERE id = ?", (payload.name, group_id))
    db.commit()
    return offer_detail(db, group["offer_id"])


@app.delete("/api/image-groups/{group_id}")
def delete_image_group(group_id: int, db: sqlite3.Connection = Depends(get_db)):
    """The group's images are kept and become 未分组."""
    group = fetch_image_group(db, group_id)
    db.execute("UPDATE offer_images SET group_id = NULL WHERE group_id = ?", (group_id,))
    db.execute("DELETE FROM offer_image_groups WHERE id = ?", (group_id,))
    db.commit()
    return offer_detail(db, group["offer_id"])


@app.post("/api/offers/{offer_id}/images", status_code=201)
async def upload_image(offer_id: int, request: Request, name: str = "", group_id: int | None = None,
                       db: sqlite3.Connection = Depends(get_db)):
    """The body is the raw image, video or audio file (Content-Type = its type), so no multipart parser is needed.
    It is written to disk as it comes in: a video can be a few GB."""
    fetch_offer(db, offer_id)
    check_image_group(db, offer_id, group_id)
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if mime in IMAGE_TYPES:
        ext, limit, too_large = IMAGE_TYPES[mime], IMAGE_MAX_BYTES, {"code": "errors.image_too_large", "params": {"mb": IMAGE_MAX_BYTES // 1024 // 1024}}
    elif mime in MEDIA_TYPES:
        ext, limit, too_large = MEDIA_TYPES[mime], MEDIA_MAX_BYTES, {"code": "errors.media_too_large", "params": {"gb": MEDIA_MAX_BYTES // 1024 ** 3}}
    else:
        raise HTTPException(415, detail={"code": "errors.image_type"})
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    filename = uuid.uuid4().hex + ext
    file, size = IMAGES_DIR / filename, 0
    try:
        with file.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, detail=too_large)
                f.write(chunk)
        if not size:
            raise HTTPException(422, detail={"code": "errors.image_empty"})
    except BaseException:  # too large, empty, or the upload broke off: nothing half-written is kept
        file.unlink(missing_ok=True)
        raise
    db.execute(
        "INSERT INTO offer_images (offer_id, group_id, filename, name, mime, size, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (offer_id, group_id, filename, name[:255], mime, size, now_iso()),
    )
    db.commit()
    return offer_detail(db, offer_id)


@app.get("/api/images/{image_id}")
def get_image(image_id: int, db: sqlite3.Connection = Depends(get_db)):
    image = fetch_image(db, image_id)
    file = IMAGES_DIR / image["filename"]
    if not file.is_file():
        raise HTTPException(404, detail={"code": "errors.image_not_found"})
    return FileResponse(file, media_type=image["mime"], headers={"Cache-Control": "private, max-age=31536000, immutable"})


@app.patch("/api/images/{image_id}")
def move_image(image_id: int, payload: ImagePatch, db: sqlite3.Connection = Depends(get_db)):
    """Moves the image to another group (null = 未分组)."""
    image = fetch_image(db, image_id)
    check_image_group(db, image["offer_id"], payload.group_id)
    db.execute("UPDATE offer_images SET group_id = ? WHERE id = ?", (payload.group_id, image_id))
    db.commit()
    return offer_detail(db, image["offer_id"])


@app.delete("/api/images/{image_id}", status_code=204)
def delete_image(image_id: int, db: sqlite3.Connection = Depends(get_db)):
    image = fetch_image(db, image_id)
    cancel_media(image_id)  # a 视频分析 under way stops
    db.execute("DELETE FROM offer_images WHERE id = ?", (image_id,))
    db.commit()
    try:
        (IMAGES_DIR / image["filename"]).unlink(missing_ok=True)
    except PermissionError:
        pass  # Windows: the speech model is still reading the video; the row is gone, the file stays behind
    return Response(status_code=204)


# ---------- settings ----------

@app.get("/api/settings")
def read_settings(db: sqlite3.Connection = Depends(get_db)):
    return {**get_settings(db), **key_status(db), **login_status(db, [*JOBS, "gmail"]), "ai": ai_status(db),
            "benchmark": benchmark(db)}


@app.post("/api/setup")
def first_setup(payload: SetupIn, db: sqlite3.Connection = Depends(get_db)):
    """First run: saves the AI output language and the degree; a second call is refused. Later changes of either go
    through PUT /api/settings. (The interface language is switched in the browser only.)"""
    before = get_settings(db)
    if before["locale"]:
        raise HTTPException(409, detail={"code": "errors.setup_done"})
    save_settings(db, {"locale": payload.locale, "degree": payload.degree})
    settings_saved(db, before, payload.locale)  # the automatic AI runs write in this language
    db.commit()
    return read_settings(db)


@app.put("/api/settings")
def update_settings(payload: SettingsPatch, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    before = get_settings(db)
    values = payload.model_dump(exclude_none=True)
    if (key := values.pop("deepseek_api_key", None)) is not None:
        save_api_key(db, key)
    for source, login in (values.pop("logins", None) or {}).items():
        save_login(db, source, login.get("email"), login.get("password"))
    if "benchmark_company" in values:
        values["benchmark_company"] = values["benchmark_company"].strip()
    save_settings(db, values)
    # the automatic AI runs write in the AI language: the one just picked, else the saved one (i18n.get_lang)
    settings_saved(db, before, values.get("locale") or lang)
    db.commit()
    return read_settings(db)


# ---------- site sync (OfferBox, …) ----------

def sync_job(source: str):
    if source not in JOBS:
        raise HTTPException(404, detail={"code": "errors.unknown_sync_source", "params": {"source": source}})
    return JOBS[source]


@app.get("/api/sync")
def sync_sources():
    return [job.snapshot() for job in JOBS.values()]


@app.get("/api/sync/{source}")
def sync_status(source: str):
    return sync_job(source).snapshot()


@app.post("/api/sync/{source}", status_code=202)
def sync_start(source: str):
    job = sync_job(source)
    if not job.start():
        raise HTTPException(409, detail={"code": "errors.sync_running"})
    return job.snapshot()


@app.delete("/api/sync/{source}")
def sync_cancel(source: str):
    job = sync_job(source)
    job.cancel()
    return job.snapshot()


# ---------- company research (DeepSeek) ----------

@app.get("/api/research/meta")
def research_info():
    return research_meta()


@app.get("/api/offers/{offer_id}/research")
def get_research(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    return load_report(db, fetch_offer(db, offer_id)["company"])


@app.delete("/api/offers/{offer_id}/research", status_code=204)
def clear_research(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Empties the company's report (offers of the same company share it); refused while a run is writing it."""
    company = fetch_offer(db, offer_id)["company"]
    if research_jobs.is_running(company):
        raise HTTPException(409, detail={"code": "errors.research_running"})
    clear_report(db, company)
    return Response(status_code=204)


@app.post("/api/offers/{offer_id}/research", status_code=202)
def run_research(offer_id: int, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """Starts a background run (web search + DeepSeek, a few minutes); poll .../research/status."""
    offer = fetch_offer(db, offer_id)
    if not research_jobs.start(offer, lang):
        raise HTTPException(409, detail={"code": "errors.research_running"})
    return research_jobs.snapshot(offer_id)


@app.get("/api/offers/{offer_id}/research/status")
def research_status(offer_id: int, known: str = ""):
    """known = comma-separated ids of finished AI calls the page already has; they are sent without their text."""
    return research_jobs.snapshot(offer_id, {int(x) for x in known.split(",") if x.strip().isdigit()})


@app.get("/api/offers/{offer_id}/research/live/{call_id}")
def research_live_call(offer_id: int, call_id: int):
    """Full prompt of one AI call of the running research."""
    messages = research_jobs.call_messages(offer_id, call_id)
    if messages is None:
        raise HTTPException(404, detail={"code": "errors.research_run_not_found"})
    return {"messages": messages}


@app.get("/api/offers/{offer_id}/research/runs")
def research_runs(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Earlier runs for this offer's company, newest first (without their logs)."""
    return list_runs(db, fetch_offer(db, offer_id)["company"])


@app.get("/api/research/runs/{run_id}")
def research_run(run_id: int, db: sqlite3.Connection = Depends(get_db)):
    """One run's full record: stage timeline and every DeepSeek exchange (prompt, reasoning, answer)."""
    run = load_run(db, run_id)
    if run is None:
        raise HTTPException(404, detail={"code": "errors.research_run_not_found"})
    return run


@app.post("/api/research/benchmark", status_code=202)
def run_benchmark_research(db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """Researches the benchmark company from settings, which need not be one of the offers; poll .../benchmark/status."""
    offer = benchmark_offer(db)
    if offer is None:
        raise HTTPException(400, detail={"code": "errors.benchmark_not_set"})
    if not research_jobs.start(offer, lang):
        raise HTTPException(409, detail={"code": "errors.research_running"})
    return research_jobs.snapshot(offer["id"])


@app.get("/api/research/benchmark/status")
def benchmark_research_status(known: str = "", db: sqlite3.Connection = Depends(get_db)):
    offer = benchmark_offer(db)
    if offer is None:
        return {"running": False, "code": "", "params": {}}
    return research_jobs.snapshot(offer["id"], {int(x) for x in known.split(",") if x.strip().isdigit()})


@app.get("/api/research/benchmark")
def get_benchmark_research(db: sqlite3.Connection = Depends(get_db)):
    """The report of the benchmark company (None until it is researched)."""
    company = get_settings(db)["benchmark_company"]
    return load_report(db, company) if company else None


@app.delete("/api/research/benchmark", status_code=204)
def clear_benchmark_research(db: sqlite3.Connection = Depends(get_db)):
    company = get_settings(db)["benchmark_company"]
    if not company:
        raise HTTPException(400, detail={"code": "errors.benchmark_not_set"})
    if research_jobs.is_running(company):
        raise HTTPException(409, detail={"code": "errors.research_running"})
    clear_report(db, company)
    return Response(status_code=204)


@app.get("/api/research/benchmark/runs")
def benchmark_research_runs(db: sqlite3.Connection = Depends(get_db)):
    company = get_settings(db)["benchmark_company"]
    return list_runs(db, company) if company else []


@app.get("/api/research/benchmark/live/{call_id}")
def benchmark_research_live_call(call_id: int, db: sqlite3.Connection = Depends(get_db)):
    offer = benchmark_offer(db)
    messages = research_jobs.call_messages(offer["id"], call_id) if offer else None
    if messages is None:
        raise HTTPException(404, detail={"code": "errors.research_run_not_found"})
    return {"messages": messages}


@app.get("/api/research/batch")
def research_batch_status():
    return batch_research.snapshot()


@app.post("/api/research/batch", status_code=202)
def research_batch_start(refresh: bool = False, lang: str = Depends(get_lang)):
    if not batch_research.start(refresh, lang):
        raise HTTPException(409, detail={"code": "errors.batch_research_running"})
    return batch_research.snapshot()


@app.post("/api/research/batch/{offer_id}", status_code=202)
def research_batch_enqueue(offer_id: int, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """Adds one offer to the research queue; queued offers run one after another, not in parallel."""
    batch_research.enqueue([fetch_offer(db, offer_id)], lang)
    return batch_research.snapshot()


@app.delete("/api/research/batch")
def research_batch_cancel():
    batch_research.cancel()
    return batch_research.snapshot()


# ---------- dashboard ----------

@app.get("/api/stats")
def stats(db: sqlite3.Connection = Depends(get_db)):
    """The overview: what there is to do now, not statistics. The to-dos of every open offer, the days ahead, who wrote,
    who is being waited for, and what got stuck (failed replies, drafts, mails without a company)."""
    today = date.today()
    now = datetime.now()
    active_in = f"({','.join('?' * len(ACTIVE_STATUSES))})"

    offers = {
        r["id"]: dict(r)
        for r in db.execute(
            f"""SELECT o.id, o.company, o.position, o.status, o.source, o.logo, o.interest, o.deadline,
                       o.next_action, o.next_action_at,
                       {UNREAD_MESSAGES} AS unread_messages, {UNREAD_MAILS} AS unread_mails,
                       max(COALESCE((SELECT MAX(m.sent_at) FROM messages m WHERE m.offer_id = o.id AND m.unread = 1), ''),
                           COALESCE((SELECT MAX(m.sent_at) FROM emails m WHERE m.offer_id = o.id AND m.unread = 1), '')) AS latest_at
                FROM offers o"""
        )
    }
    active = {i: o for i, o in offers.items() if o["status"] in ACTIVE_STATUSES}
    analyses = {r["offer_id"]: analysis_dict(r) for r in db.execute("SELECT * FROM message_analyses")}
    open_todos = {
        i: [{k: x.get(k) for k in ("id", "title", "kind", "priority", "due", "created_at")} for x in a["actions"] if not x["confirmed_at"]]
        for i, a in analyses.items()
    }

    def company(o: dict) -> dict:
        return {"offer_id": o["id"], **{k: o[k] for k in ("company", "position", "status", "source", "logo", "interest")}}

    # every open to-do of the open offers: what the AI 分析 found, and the 下一步行动 typed in by hand
    todos = []
    for i, o in active.items():
        todos += [{**company(o), **x, "manual": False} for x in open_todos.get(i, [])]
        if o["next_action"]:
            todos.append({**company(o), "id": "next", "title": o["next_action"], "kind": "other", "priority": "medium",
                          "due": o["next_action_at"], "created_at": None, "manual": True})

    # the days ahead: unfinished 日程 of live offers (two weeks), the reply deadlines of open offers and the deadlines
    # of unsubmitted エントリーシート (a month)
    agenda = [
        schedule_dict(r)
        for r in db.execute(
            f"{SCHEDULE_SELECT} WHERE {LIVE_OFFER} AND s.done = 0 AND s.start_at >= ? AND s.start_at < ? ORDER BY s.start_at, s.id",
            (today.isoformat(), (today + timedelta(days=15)).isoformat()),
        )
    ]
    month = (today + timedelta(days=31)).isoformat()
    deadlines = [
        {"kind": "offer", "offer_id": o["id"], "company": o["company"], "date": o["deadline"], "name": o["position"]}
        for o in active.values() if o["deadline"] and today.isoformat() <= o["deadline"][:10] < month
    ] + [
        {**dict(r), "kind": "es"}
        for r in db.execute(
            "SELECT v.offer_id, o.company, v.deadline AS date, v.sheet_id, v.id AS version_id, s.title || ' · ' || v.name AS name"
            " FROM es_versions v JOIN entry_sheets s ON s.id = v.sheet_id LEFT JOIN offers o ON o.id = v.offer_id"
            " WHERE v.deadline >= ? AND v.deadline < ? AND v.status = 'draft'",
            (today.isoformat(), month),
        )
    ]

    # companies with something unread, the one written last first, each with its open to-dos (None: not analyzed yet)
    unread_rows = sorted((o for o in offers.values() if o["unread_messages"] + o["unread_mails"] > 0),
                         key=lambda o: o["latest_at"], reverse=True)
    unread = {
        "companies": len(unread_rows),
        "messages": sum(o["unread_messages"] for o in unread_rows),
        "mails": sum(o["unread_mails"] for o in unread_rows),
        "items": [
            {"id": o["id"], **{k: o[k] for k in ("company", "position", "status", "source", "logo", "interest",
                                                 "unread_messages", "unread_mails", "latest_at")},
             "todos": open_todos.get(o["id"])}
            for o in unread_rows
        ],
    }

    # whose turn it is: the last word of each open offer (messages and mails together). Mine last, or something the
    # analysis says is awaited -> the company is being waited for, since last_at
    mine = (get_login(db, "gmail").get("email") or "").strip().lower()
    last: dict[int, dict] = {}
    for r in db.execute(
        """SELECT offer_id, direction = 'out' AS out, MAX(sent_at) AS at FROM messages WHERE sent_at IS NOT NULL GROUP BY 1, 2
           UNION ALL
           SELECT offer_id, sender_addr = ? AS out, MAX(sent_at) AS at FROM emails
           WHERE offer_id IS NOT NULL AND sent_at IS NOT NULL GROUP BY 1, 2""",
        (mine or "\0",),
    ):
        seen = last.setdefault(r["offer_id"], {"in": "", "out": ""})
        key = "out" if r["out"] else "in"
        seen[key] = max(seen[key], r["at"])
    waiting = []
    for i, o in active.items():
        a = analyses.get(i)
        lines = [w for w in a["waiting"] if w not in (a.get("waiting_confirmed") or {})] if a else []
        seen = last.get(i, {"in": "", "out": ""})
        my_turn_passed = bool(seen["out"]) and seen["out"] >= seen["in"]
        if not lines and not my_turn_passed:
            continue
        if open_todos.get(i) and not my_turn_passed:
            continue  # the ball is on my side: it is among the to-dos
        last_at = max(seen["in"], seen["out"]) or None
        waiting.append({**company(o), "waiting": lines, "last_at": last_at, "mine_last": my_turn_passed,
                        "days": (now - datetime.fromisoformat(last_at)).days if last_at else None})
    waiting.sort(key=lambda w: w["last_at"] or "")

    # what got stuck on the way
    failed = [
        {"id": r["id"], "offer_id": r["offer_id"], "kind": r["kind"], "company": offers[r["offer_id"]]["company"]}
        for r in db.execute("SELECT id, offer_id, kind FROM outbox WHERE status = 'failed' ORDER BY id DESC")
        if r["offer_id"] in offers
    ]
    drafts = [
        {"id": r["id"], "offer_id": r["offer_id"], "kind": r["kind"], "company": offers[r["offer_id"]]["company"]}
        for r in db.execute("SELECT id, offer_id, kind FROM outbox WHERE status = 'draft' ORDER BY id DESC")
        if r["offer_id"] in offers
    ]
    scheduled = db.execute("SELECT COUNT(*) FROM outbox WHERE status IN ('pending', 'sending')").fetchone()[0]
    mails = db.execute(
        "SELECT COALESCE(SUM(unread), 0) AS unread, COUNT(*) AS total FROM emails WHERE offer_id IS NULL AND ignored = 0 AND excluded = 0"
    ).fetchone()
    unanalyzed = [company(o) for o in active.values()
                  if o["id"] not in analyses and (last.get(o["id"]) or {}).get("in")]

    return {
        "total": len(offers),
        "active": len(active),
        "unread": unread,
        "todos": todos,
        "agenda": agenda,
        "deadlines": deadlines,
        "waiting": waiting,
        "stuck": {
            "failed": failed,
            "drafts": drafts,
            "scheduled": scheduled,
            "unassigned_mails": mails["total"],
            "unassigned_unread": mails["unread"],
            "unanalyzed": unanalyzed,
        },
    }


# ---------- serve built frontend (production) ----------

if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, detail={"code": "errors.not_found"})
        file = FRONTEND_DIST / full_path
        if full_path and file.is_file() and FRONTEND_DIST in file.resolve().parents:
            return FileResponse(file)
        return FileResponse(FRONTEND_DIST / "index.html")
