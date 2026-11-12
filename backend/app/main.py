import sqlite3
import sys
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .database import add_event, connect, get_db, get_settings, init_db, now_iso, save_settings
from .research import ResearchError, batch_research, key_status, list_models, load_report, research_jobs, save_api_key
from .research import meta as research_meta
from .schemas import ACTIVE_STATUSES, STATUS_LABELS, can_move, EventIn, OfferIn, OfferPatch, SettingsPatch
from .entry_sheets import ensure_all_standard
from .entry_sheets import router as entry_sheets_router
from .sync import JOBS

FRONTEND_DIST = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "frontend" / "dist"
TEXT_FIELDS = {"position", "source", "source_url", "location", "work_style", "contact", "next_action", "tags", "notes"}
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
    yield


app = FastAPI(title="Offer Manager API", lifespan=lifespan)
app.include_router(entry_sheets_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:10010", "http://127.0.0.1:10010"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def fetch_offer(db: sqlite3.Connection, offer_id: int) -> dict:
    row = db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Offer 不存在")
    return dict(row)


def offer_detail(db: sqlite3.Connection, offer_id: int) -> dict:
    offer = fetch_offer(db, offer_id)
    offer["events"] = [
        dict(r)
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
    offer["messages"] = [
        dict(r)
        for r in db.execute(
            "SELECT id, direction, sender, category, body, sent_at FROM messages WHERE offer_id = ? "
            "ORDER BY sent_at, id", (offer_id,)
        )
    ]
    offer["entry_versions"] = [  # エントリーシート versions tied to this offer
        dict(r)
        for r in db.execute(
            "SELECT v.id, v.name, v.status, v.deadline, s.id AS sheet_id, s.title AS sheet_title "
            "FROM es_versions v JOIN entry_sheets s ON s.id = v.sheet_id WHERE v.offer_id = ? ORDER BY v.id",
            (offer_id,),
        )
    ]
    return offer


# ---------- offers ----------

@app.get("/api/offers")
def list_offers(
    status: str | None = None,
    source: str | None = None,
    q: str | None = None,
    favorite: bool = False,
    sort: str = "received",
    db: sqlite3.Connection = Depends(get_db),
):
    sql = (
        "SELECT o.*, (SELECT COUNT(*) FROM events e WHERE e.offer_id = o.id) AS event_count,"
        " (SELECT r.score FROM company_reports r WHERE r.company = o.company) AS research_score,"
        " (SELECT json_extract(r.report, '$.dispatch.is_dispatch') FROM company_reports r"
        "  WHERE r.company = o.company) AS research_dispatch"
        " FROM offers o WHERE 1=1"
    )
    params: list = []
    if status:
        statuses = [s for s in status.split(",") if s]
        sql += f" AND o.status IN ({','.join('?' * len(statuses))})"
        params += statuses
    if source:
        sql += " AND o.source = ?"
        params.append(source)
    if favorite:
        sql += " AND o.favorite = 1"
    if q:
        sql += " AND (o.company LIKE ? OR o.position LIKE ? OR o.tags LIKE ? OR o.notes LIKE ? OR o.location LIKE ?)"
        params += [f"%{q}%"] * 5
    sql += f" ORDER BY {SORTS.get(sort, SORTS['received'])}"
    return [dict(r) for r in db.execute(sql, params)]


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
    add_event(db, offer_id, "status", f"录入 Offer（{STATUS_LABELS[data['status']]}）", happened)
    db.commit()
    return offer_detail(db, offer_id)


@app.patch("/api/offers/{offer_id}")
def update_offer(offer_id: int, payload: OfferPatch, db: sqlite3.Connection = Depends(get_db)):
    current = fetch_offer(db, offer_id)
    changes = payload.model_dump(mode="json", exclude_unset=True)
    if "company" in changes and not changes["company"]:
        raise HTTPException(422, "公司名不能为空")
    if "status" in changes and changes["status"] is None:
        del changes["status"]
    for key in ("rating", "favorite"):
        if changes.get(key) is None:
            changes.pop(key, None)
    if "status" in changes and not can_move(current["status"], changes["status"]):
        raise HTTPException(
            422, f"状态只能向前推进：不能从「{STATUS_LABELS[current['status']]}」改为「{STATUS_LABELS[changes['status']]}」"
        )
    for key in TEXT_FIELDS & changes.keys():
        if changes[key] is None:
            changes[key] = ""
    merged = {**current, **changes}
    if merged["salary_min"] is not None and merged["salary_max"] is not None and merged["salary_min"] > merged["salary_max"]:
        raise HTTPException(422, "最低月收不能高于最高月收")
    if not changes:
        return offer_detail(db, offer_id)

    changes["updated_at"] = now_iso()
    assignments = ", ".join(f"{k} = ?" for k in changes)
    db.execute(f"UPDATE offers SET {assignments} WHERE id = ?", [*changes.values(), offer_id])
    if "status" in changes and changes["status"] != current["status"]:
        add_event(
            db, offer_id, "status",
            f"状态：{STATUS_LABELS[current['status']]} → {STATUS_LABELS[changes['status']]}",
            changes["updated_at"],
        )
    db.commit()
    return offer_detail(db, offer_id)


@app.delete("/api/offers/{offer_id}", status_code=204)
def delete_offer(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    fetch_offer(db, offer_id)
    db.execute("DELETE FROM offers WHERE id = ?", (offer_id,))
    db.commit()
    return Response(status_code=204)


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
        raise HTTPException(404, "记录不存在")
    db.commit()
    return Response(status_code=204)


# ---------- settings ----------

@app.get("/api/settings")
def read_settings(db: sqlite3.Connection = Depends(get_db)):
    return {**get_settings(db), **key_status()}


@app.put("/api/settings")
def update_settings(payload: SettingsPatch, db: sqlite3.Connection = Depends(get_db)):
    values = payload.model_dump(exclude_none=True)
    if (key := values.pop("deepseek_api_key", None)) is not None:
        save_api_key(db, key)
    save_settings(db, values)
    db.commit()
    return read_settings(db)


# ---------- site sync (OfferBox, …) ----------

def sync_job(source: str):
    if source not in JOBS:
        raise HTTPException(404, f"未知的同步来源：{source}")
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
        raise HTTPException(409, "同步正在进行中")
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


@app.get("/api/research/models")
def research_models():
    try:
        return {"models": list_models()}
    except ResearchError as e:
        raise HTTPException(502, str(e))


@app.get("/api/offers/{offer_id}/research")
def get_research(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    return load_report(db, fetch_offer(db, offer_id)["company"])


@app.post("/api/offers/{offer_id}/research", status_code=202)
def run_research(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Starts a background run (web search + DeepSeek, a few minutes); poll .../research/status."""
    offer = fetch_offer(db, offer_id)
    if not research_jobs.start(offer):
        raise HTTPException(409, "这家公司的背调正在进行中")
    return research_jobs.snapshot(offer_id)


@app.get("/api/offers/{offer_id}/research/status")
def research_status(offer_id: int):
    return research_jobs.snapshot(offer_id)


@app.get("/api/research/batch")
def research_batch_status():
    return batch_research.snapshot()


@app.post("/api/research/batch", status_code=202)
def research_batch_start(refresh: bool = False):
    if not batch_research.start(refresh):
        raise HTTPException(409, "批量背调正在进行中")
    return batch_research.snapshot()


@app.delete("/api/research/batch")
def research_batch_cancel():
    batch_research.cancel()
    return batch_research.snapshot()


# ---------- dashboard ----------

@app.get("/api/stats")
def stats(db: sqlite3.Connection = Depends(get_db)):
    today = date.today()
    active_in = f"({','.join('?' * len(ACTIVE_STATUSES))})"

    by_status = {s: 0 for s in STATUS_LABELS}
    for r in db.execute("SELECT status, COUNT(*) AS n FROM offers GROUP BY status"):
        by_status[r["status"]] = r["n"]

    by_source = [
        dict(r)
        for r in db.execute(
            """SELECT source, COUNT(*) AS total,
                      SUM(status IN ('casual','interviewing','offered','accepted')) AS progressed,
                      SUM(status IN ('offered','accepted')) AS offered
               FROM offers GROUP BY source ORDER BY total DESC"""
        )
    ]

    # received per month, last 6 months (zero-filled)
    months = []
    y, m = today.year, today.month
    for _ in range(6):
        months.append(f"{y:04d}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    months.reverse()
    counts = {
        r["m"]: r["n"]
        for r in db.execute(
            "SELECT substr(COALESCE(received_at, created_at), 1, 7) AS m, COUNT(*) AS n FROM offers GROUP BY m"
        )
    }
    monthly = [{"month": mo, "count": counts.get(mo, 0)} for mo in months]

    upcoming = [
        dict(r)
        for r in db.execute(
            """SELECT e.*, o.company, o.position FROM events e JOIN offers o ON o.id = e.offer_id
               WHERE e.happened_at >= ? AND e.type != 'status' ORDER BY e.happened_at LIMIT 8""",
            (datetime.now().isoformat(timespec="seconds"),),
        )
    ]
    deadlines = [
        dict(r)
        for r in db.execute(
            f"""SELECT id, company, position, status, deadline FROM offers
                WHERE deadline >= ? AND status IN {active_in} ORDER BY deadline LIMIT 8""",
            (today.isoformat(), *ACTIVE_STATUSES),
        )
    ]
    actions = [
        dict(r)
        for r in db.execute(
            f"""SELECT id, company, position, status, next_action, next_action_at FROM offers
                WHERE next_action != '' AND status IN {active_in}
                ORDER BY next_action_at IS NULL, next_action_at LIMIT 8""",
            ACTIVE_STATUSES,
        )
    ]
    week_ago = date.fromordinal(today.toordinal() - 7).isoformat()
    new_this_week = db.execute(
        "SELECT COUNT(*) FROM offers WHERE COALESCE(received_at, substr(created_at, 1, 10)) >= ?", (week_ago,)
    ).fetchone()[0]

    return {
        "total": sum(by_status.values()),
        "active": sum(by_status[s] for s in ACTIVE_STATUSES),
        "new_this_week": new_this_week,
        "by_status": by_status,
        "by_source": by_source,
        "monthly": monthly,
        "upcoming": upcoming,
        "deadlines": deadlines,
        "actions": actions,
    }


# ---------- serve built frontend (production) ----------

if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        file = FRONTEND_DIST / full_path
        if full_path and file.is_file() and FRONTEND_DIST in file.resolve().parents:
            return FileResponse(file)
        return FileResponse(FRONTEND_DIST / "index.html")
