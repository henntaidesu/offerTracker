"""定时同步: scheduled site syncs and mail fetches (settings page). A background thread starts them when their task is due."""
import sqlite3
import threading
import traceback
from datetime import datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import ValidationError

from .auto_ai import run_auto
from .calsync.engine import JOBS as CALENDAR_JOBS
from .database import connect, get_db, now_iso
from .mail import mail_fetch, read_cursor
from .schemas import SyncTaskIn, SyncTaskPatch
from .slack import remind_due
from .sync import JOBS
from .sync.base import get_login

router = APIRouter(prefix="/api")

TICK = 30  # seconds between looks at the tasks
_stop = threading.Event()
_thread: threading.Thread | None = None


def anchor(task) -> datetime:
    """When the task last started counting: its last run, or the moment it was armed if that is later."""
    armed = datetime.fromisoformat(task["armed_at"])
    return max(datetime.fromisoformat(task["last_run_at"]), armed) if task["last_run_at"] else armed


def next_run(task, now: datetime) -> datetime:
    """When the task is due next; at or before ``now`` = due now.

    Daily tasks run at their time of day, and a run missed earlier today (app closed, PC asleep) is made up for as soon
    as the app is back; runs missed on earlier days are not.
    """
    last = anchor(task)
    if task["mode"] == "interval":
        return last + timedelta(minutes=task["interval_minutes"])
    hh, mm = map(int, task["daily_time"].split(":"))
    slot = datetime.combine(now.date(), time(hh, mm))
    return slot if last < slot else slot + timedelta(days=1)


def start_source(db, source: str) -> bool:
    """Starts the sync of a site, the fetch of new mail ("gmail") or a calendar sync; False = nothing was started."""
    if source == "gmail":
        login = get_login(db, "gmail")
        # like the 获取新邮件 button: needs the saved login, and the first (whole inbox) fetch has to be done by hand
        if not (login.get("email") and login.get("password")) or read_cursor(db) is None:
            return False
        return mail_fetch.start("new")
    if source.startswith("calendar_"):
        job = CALENDAR_JOBS.get(source.removeprefix("calendar_"))
        return job.start() if job else False  # not connected / no calendar picked: the job state says so
    job = JOBS.get(source)
    return job.start(scheduled=True) if job else False  # headless only: never pops up a Chrome window


def source_state(source: str) -> dict:
    """The latest run of a source (a site sync or the mail fetch), whoever started it."""
    if source == "gmail":
        return mail_fetch.snapshot()
    if source.startswith("calendar_") and (job := CALENDAR_JOBS.get(source.removeprefix("calendar_"))):
        return job.snapshot()
    return JOBS[source].snapshot() if source in JOBS else {}


def run_due(now: datetime) -> None:
    db = connect()
    try:
        for task in db.execute("SELECT * FROM sync_tasks WHERE enabled = 1 ORDER BY id").fetchall():
            if next_run(task, now) > now:
                continue
            start_source(db, task["source"])  # False also when a run is going on already (by hand, or another task): it counts as this run
            db.execute("UPDATE sync_tasks SET last_run_at = ? WHERE id = ?", (now.isoformat(timespec="seconds"), task["id"]))
            db.commit()
    finally:
        db.close()


def _loop() -> None:
    while not _stop.wait(TICK):
        try:
            run_due(datetime.now())
        except Exception:  # a broken tick must not end the schedule
            traceback.print_exc()
        run_auto()  # 自动 AI 分析 / 自动背调 of what the syncs above (or ones by hand) brought in
        try:
            remind_due()  # Slack 通知: 日程 whose reminder time has come
        except Exception:
            traceback.print_exc()


def start_scheduler() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="sync-scheduler", daemon=True)
    _thread.start()


def stop_scheduler() -> None:
    _stop.set()


def task_dict(row, now: datetime) -> dict:
    out = dict(row)
    out["enabled"] = bool(out["enabled"])
    out["next_run_at"] = next_run(row, now).isoformat(timespec="seconds") if out["enabled"] else None
    snap = source_state(row["source"])
    # how the latest run of this source went (by hand or scheduled), so a stuck login shows up on the settings page
    out["job"] = {k: snap.get(k) for k in ("state", "code", "params", "finished_at")}
    return out


def get_task(db: sqlite3.Connection, task_id: int):
    row = db.execute("SELECT * FROM sync_tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.sync_task_not_found"})
    return row


def schedule_columns(task: SyncTaskIn) -> dict:
    """The columns a task's schedule is stored in; the one its mode does not use is cleared."""
    return {"source": task.source, "mode": task.mode, "enabled": int(task.enabled),
            "interval_minutes": task.interval_minutes if task.mode == "interval" else None,
            "daily_time": task.daily_time if task.mode == "daily" else None}


@router.get("/sync-tasks")
def list_sync_tasks(db: sqlite3.Connection = Depends(get_db)):
    now = datetime.now()
    return [task_dict(r, now) for r in db.execute("SELECT * FROM sync_tasks ORDER BY id")]


@router.post("/sync-tasks", status_code=201)
def create_sync_task(payload: SyncTaskIn, db: sqlite3.Connection = Depends(get_db)):
    cols = schedule_columns(payload)
    task_id = db.execute(
        f"INSERT INTO sync_tasks ({', '.join(cols)}, armed_at) VALUES ({', '.join('?' * len(cols))}, ?)",
        [*cols.values(), now_iso()],
    ).lastrowid
    db.commit()
    return task_dict(get_task(db, task_id), datetime.now())


@router.patch("/sync-tasks/{task_id}")
def update_sync_task(task_id: int, payload: SyncTaskPatch, db: sqlite3.Connection = Depends(get_db)):
    row = get_task(db, task_id)
    try:  # the patch may leave a mode without its interval / time of day
        merged = SyncTaskIn.model_validate({**dict(row), "enabled": bool(row["enabled"]),
                                            **payload.model_dump(exclude_unset=True)})
    except ValidationError:
        raise HTTPException(422, detail={"code": "errors.invalid_sync_task"})
    cols = schedule_columns(merged)
    # a task that is switched on again or given another schedule counts from now, not from its old last run
    if cols["enabled"] and (not row["enabled"] or any(row[k] != v for k, v in cols.items())):
        cols["armed_at"] = now_iso()
    db.execute(f"UPDATE sync_tasks SET {', '.join(f'{k} = ?' for k in cols)} WHERE id = ?", [*cols.values(), task_id])
    db.commit()
    return task_dict(get_task(db, task_id), datetime.now())


@router.delete("/sync-tasks/{task_id}", status_code=204)
def delete_sync_task(task_id: int, db: sqlite3.Connection = Depends(get_db)):
    get_task(db, task_id)
    db.execute("DELETE FROM sync_tasks WHERE id = ?", (task_id,))
    db.commit()
    return Response(status_code=204)
