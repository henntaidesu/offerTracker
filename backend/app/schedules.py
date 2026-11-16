import json
import sqlite3
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response

from .database import add_coded_event, get_db, now_iso
from .schemas import ACTIVE_STATUSES, ScheduleIn, SchedulePatch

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


@router.post("/offers/{offer_id}/schedules", status_code=201)
def create_schedule(offer_id: int, payload: ScheduleIn, db: sqlite3.Connection = Depends(get_db)):
    if db.execute("SELECT 1 FROM offers WHERE id = ?", (offer_id,)).fetchone() is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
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
    db.commit()
    return get_schedule(db, schedule_id)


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
