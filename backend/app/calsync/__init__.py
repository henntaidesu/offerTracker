"""日历同步: 日程 <-> Google Calendar / iCloud calendar (settings page). See engine.py for how a sync decides."""
import html
import sqlite3
import time
import traceback

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ..database import get_db
from . import google
from .caldav import AuthError as CalDavAuthError
from .engine import JOBS, PROVIDERS, clear_links, connected, get_config, make_client, recent_deleted, save_config
from .net import HttpError

router = APIRouter(prefix="/api/calendar")

_pending: dict[str, dict] = {}  # OAuth state -> what the Google callback needs; lives a few minutes


class GoogleClientIn(BaseModel):
    client_id: str = Field(max_length=300)
    client_secret: str = Field("", max_length=300)


class ICloudIn(BaseModel):
    apple_id: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class TargetIn(BaseModel):
    calendar_id: str = Field(min_length=1, max_length=1000)
    name: str = Field("", max_length=300)


class NewCalendarIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class AutoSyncIn(BaseModel):
    enabled: bool


def check_provider(provider: str) -> None:
    if provider not in PROVIDERS:
        raise HTTPException(404, detail={"code": "errors.calendar_unknown"})


def status(db, provider: str) -> dict:
    cfg = get_config(db, provider)
    out = {"connected": connected(cfg, provider), "account": cfg.get("account", ""),
           "calendar_id": cfg.get("calendar_id", ""), "calendar_name": cfg.get("calendar_name", ""),
           "last_synced_at": cfg.get("last_synced_at"), "auto_sync": bool(cfg.get("auto_sync")),
           "job": JOBS[provider].snapshot(), "recent_deleted": recent_deleted(db, provider)}
    if provider == "google":
        out.update(client_id=cfg.get("client_id", ""), client_secret=cfg.get("client_secret", ""))
    else:
        out.update(apple_id=cfg.get("apple_id", ""))
    return out


def remote_error(e: Exception) -> HTTPException:
    """An error talking to the calendar, for the settings page."""
    if isinstance(e, (google.AuthError, CalDavAuthError)) or (isinstance(e, HttpError) and e.status in (401, 403)):
        return HTTPException(400, detail={"code": "errors.calendar_auth_failed"})
    traceback.print_exc()
    return HTTPException(502, detail={"code": "errors.calendar_request_failed", "params": {"error": str(e)[:300]}})


@router.get("")
def calendar_status(db: sqlite3.Connection = Depends(get_db)):
    return {p: status(db, p) for p in PROVIDERS}


# ---------- Google ----------

@router.put("/google/client")
def save_google_client(payload: GoogleClientIn, db: sqlite3.Connection = Depends(get_db)):
    cfg = get_config(db, "google")
    if payload.client_id.strip() != cfg.get("client_id"):  # another OAuth client: its tokens do not carry over
        for k in ("refresh_token", "access_token", "expires_at", "account"):
            cfg.pop(k, None)
    cfg.update(client_id=payload.client_id.strip(), client_secret=payload.client_secret.strip())
    save_config(db, "google", cfg)
    db.commit()
    return status(db, "google")


@router.post("/google/auth")
def google_auth(request: Request, db: sqlite3.Connection = Depends(get_db)):
    """-> {url}: the Google consent page; it comes back to /api/calendar/google/callback on this same host."""
    cfg = get_config(db, "google")
    if not cfg.get("client_id"):
        raise HTTPException(400, detail={"code": "errors.calendar_no_client"})
    host = request.headers.get("host") or f"{request.url.hostname}:{request.url.port}"
    redirect_uri = f"http://{host}/api/calendar/google/callback"
    url, pending = google.auth_request(cfg["client_id"], redirect_uri)
    now = time.time()
    for k in [k for k, v in _pending.items() if v["at"] < now - 900]:
        del _pending[k]
    _pending[pending["state"]] = {**pending, "at": now}
    return {"url": url}


PAGE = """<!doctype html><meta charset="utf-8"><title>offerManager</title>
<body style="font:15px system-ui,sans-serif;display:grid;place-items:center;height:90vh;color:#333">
<div style="text-align:center">{body}</div><script>setTimeout(() => window.close(), 3000)</script></body>"""


@router.get("/google/callback", response_class=HTMLResponse, include_in_schema=False)
def google_callback(state: str = "", code: str = "", error: str = "", db: sqlite3.Connection = Depends(get_db)):
    pending = _pending.pop(state, None)
    if error or not code or pending is None:
        msg = "Google 授权未完成 · Authorization was not completed · 認証が完了しませんでした"
        return HTMLResponse(PAGE.format(body=f"<p>✗ {msg}</p><p><small>{html.escape(error)}</small></p>"), status_code=400)
    cfg = get_config(db, "google")
    try:
        cfg.update(google.exchange_code(cfg, code, pending))
        client = make_client(db, "google", cfg)
        cfg["account"] = client.account()
        if not cfg.get("calendar_id"):
            cfg.update(calendar_id="primary", calendar_name=cfg["account"])
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        msg = "连接 Google 日历失败 · Could not connect Google Calendar · Google カレンダーに接続できませんでした"
        return HTMLResponse(PAGE.format(body=f"<p>✗ {msg}</p><p><small>{html.escape(str(e)[:300])}</small></p>"),
                            status_code=400)
    save_config(db, "google", cfg)
    db.commit()
    msg = "已连接 Google 日历，可以关闭此窗口 · Google Calendar connected, you can close this window · Google カレンダーに接続しました。このウィンドウを閉じてください"
    return HTMLResponse(PAGE.format(body=f"<p>✓ {msg}</p>"))


# ---------- iCloud ----------

@router.post("/icloud/connect")
def icloud_connect(payload: ICloudIn, db: sqlite3.Connection = Depends(get_db)):
    """Checks the Apple ID + app-specific password by finding the calendars, then stores them."""
    cfg = {**get_config(db, "icloud"), "apple_id": payload.apple_id.strip(), "password": payload.password.strip()}
    cfg.pop("home", None)
    client = make_client(db, "icloud", cfg)
    try:
        cfg["account"] = client.account()
        calendars = client.calendars()
    except Exception as e:  # noqa: BLE001
        raise remote_error(e)
    if cfg.get("calendar_id") not in {c["id"] for c in calendars}:
        clear_links(db, "icloud")
        first = calendars[0] if calendars else {"id": "", "name": ""}
        cfg.update(calendar_id=first["id"], calendar_name=first["name"])
    save_config(db, "icloud", cfg)
    db.commit()
    return status(db, "icloud")


# ---------- both ----------

@router.get("/{provider}/calendars")
def list_calendars(provider: str, db: sqlite3.Connection = Depends(get_db)):
    check_provider(provider)
    cfg = get_config(db, provider)
    if not connected(cfg, provider):
        raise HTTPException(400, detail={"code": "errors.calendar_not_connected"})
    try:
        return make_client(db, provider, cfg).calendars()
    except Exception as e:  # noqa: BLE001
        raise remote_error(e)


def retarget(db, provider: str, calendar_id: str, name: str) -> dict:
    """Another calendar to sync with: the links to the old one are dropped (its events stay there)."""
    cfg = get_config(db, provider)
    if calendar_id != cfg.get("calendar_id"):
        clear_links(db, provider)
        cfg.pop("last_synced_at", None)
        JOBS[provider].forget()
    cfg.update(calendar_id=calendar_id, calendar_name=name)
    save_config(db, provider, cfg)
    db.commit()
    return status(db, provider)


@router.post("/{provider}/calendars")
def create_calendar(provider: str, payload: NewCalendarIn, db: sqlite3.Connection = Depends(get_db)):
    """A new calendar in the account, which becomes the one to sync with."""
    check_provider(provider)
    cfg = get_config(db, provider)
    if not connected(cfg, provider):
        raise HTTPException(400, detail={"code": "errors.calendar_not_connected"})
    try:
        cal = make_client(db, provider, cfg).create_calendar(payload.name.strip())
    except Exception as e:  # noqa: BLE001
        raise remote_error(e)
    return retarget(db, provider, cal["id"], cal["name"])


@router.put("/{provider}/target")
def set_target(provider: str, payload: TargetIn, db: sqlite3.Connection = Depends(get_db)):
    check_provider(provider)
    return retarget(db, provider, payload.calendar_id, payload.name)


@router.put("/{provider}/auto")
def set_auto_sync(provider: str, payload: AutoSyncIn, db: sqlite3.Connection = Depends(get_db)):
    """实时同步: a schedule added / edited / deleted here is synced a few seconds later."""
    check_provider(provider)
    cfg = get_config(db, provider)
    cfg["auto_sync"] = payload.enabled
    save_config(db, provider, cfg)
    db.commit()
    return status(db, provider)


@router.post("/{provider}/sync")
def start_sync(provider: str, db: sqlite3.Connection = Depends(get_db)):
    check_provider(provider)
    JOBS[provider].start()  # False = already running, or not ready: the job state says which
    return status(db, provider)


@router.delete("/{provider}")
def disconnect(provider: str, db: sqlite3.Connection = Depends(get_db)):
    """Forgets the sign-in and the links; the events already in the calendar and the schedules here both stay.
    Google keeps the OAuth client, so connecting again is one click."""
    check_provider(provider)
    cfg = get_config(db, provider)
    keep = {"client_id", "client_secret", "auto_sync"} if provider == "google" else {"apple_id", "auto_sync"}
    save_config(db, provider, {k: v for k, v in cfg.items() if k in keep})
    clear_links(db, provider)
    db.commit()
    return status(db, provider)
