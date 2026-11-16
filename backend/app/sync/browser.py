"""Shared helpers for scraper subprocesses (``python -m app.sync.<site>``).

Scrapers drive a normal, visible Chrome window on a dedicated profile and wait for the user to
log in by hand; when a login is stored in the settings, the login form is filled and sent once. They report through stdout as JSON lines: {"state": ..., "code": ..., "params": {...}},
ending with {"state": "result", "offers": [...]} or {"state": "error", "code": ..., "params": {...}}.
The code is a sync.* code (translated by the frontend); params are plain values.
"""
import json
import os
import sys
import time
from pathlib import Path
from typing import Callable

from playwright.sync_api import BrowserContext, Page, sync_playwright

from ..database import DATA_DIR

LOGIN_TIMEOUT = 15 * 60
EMAIL_INPUTS = ("input[type=email]", "input[autocomplete=username]", "input[name*=mail i]",
                "input[id*=mail i]", "input[name*=login i]", "input[type=text]")
SUBMIT_BUTTONS = ("button[type=submit]", "input[type=submit]")
AUTO_LOGIN_WAIT = 20  # seconds after sending the form before telling the user it did not work
_auto_login = {"sent_at": None, "reported": False}


class SyncError(Exception):
    """Raised inside a scraper's read(); run() reports it as an error event with this code."""

    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code = code
        self.params = params


def settings() -> dict:
    """User settings handed over by SyncJob (see database.DEFAULT_SETTINGS)."""
    return json.loads(os.environ.get("OFFER_SETTINGS") or "{}")


def known() -> dict:
    """What the DB already holds per external_id (written by SyncJob), so scrapers can skip it:
    {ext_id: {"postings_checked": bool, "messages_synced": bool, "message_ids": [str, ...],
              "last_message_at": ISO str | None}}"""
    path = os.environ.get("OFFER_KNOWN")
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return {}


def login_credentials() -> dict:
    """{"email": ..., "password": ...} from the settings page, handed over by SyncJob; may be empty."""
    try:
        return json.loads(os.environ.get("OFFER_LOGIN") or "{}")
    except ValueError:
        return {}


def _first_visible(page: Page, selectors: tuple[str, ...]):
    for sel in selectors:
        loc = page.locator(sel)
        for i in range(loc.count()):
            if loc.nth(i).is_visible():
                return loc.nth(i)
    return None


def try_auto_login(page: Page, site_label: str) -> bool:
    """Call while ``page`` shows a login page: fills in the stored email/password and sends the form.

    Sent at most once per sync, so a wrong password can't lock the account; after that the user
    logs in by hand as before. Google's own login pages are never touched. Returns False when no
    login is stored (the caller then shows its usual "please log in" status).
    """
    creds = login_credentials()
    if not (creds.get("email") and creds.get("password")):
        return False
    if _auto_login["sent_at"] is not None:
        if not _auto_login["reported"] and time.time() - _auto_login["sent_at"] > AUTO_LOGIN_WAIT:
            _auto_login["reported"] = True
            emit("waiting_login", "sync.auto_login_failed", {"site": site_label})
        return True
    if "accounts.google" in page.url:
        return True
    try:
        password = _first_visible(page, ("input[type=password]",))
        email = _first_visible(page, EMAIL_INPUTS)
        if not password or not email:  # form not rendered yet (or a Google-only page): try again next tick
            return True
        email.fill(creds["email"])
        password.fill(creds["password"])
        _auto_login["sent_at"] = time.time()
        emit("waiting_login", "sync.auto_login", {"site": site_label})
        submit = _first_visible(page, SUBMIT_BUTTONS)
        if submit:
            submit.click()
        else:
            password.press("Enter")
    except Exception:  # page navigated away mid-way etc.; the next tick looks again
        pass
    return True


def emit(state: str, code: str = "", params: dict | None = None, **data) -> None:
    print(json.dumps({"state": state, "code": code, "params": params or {}, **data}, ensure_ascii=False), flush=True)


def wait_for_login(ctx: BrowserContext, base_url: str, login_markers: tuple[str, ...],
                   site_label: str) -> Page | None:
    """Return the first tab that is on ``base_url`` and not on a login page; None if closed/timeout."""
    deadline = time.time() + LOGIN_TIMEOUT
    while time.time() < deadline:
        if not ctx.pages:
            return None
        for pg in ctx.pages:
            url = pg.url
            if url.startswith(base_url) and not any(k in url for k in login_markers):
                return pg
        for pg in ctx.pages:
            if any(k in pg.url for k in login_markers):
                try_auto_login(pg, site_label)
                break
        try:
            ctx.pages[0].wait_for_timeout(1000)  # pumps Playwright events; time.sleep() would not
        except Exception:
            pass
    return None


def run(profile_name: str, start_url: str, base_url: str, login_markers: tuple[str, ...],
        read: Callable[[Page], list[dict]], site_label: str) -> int:
    """Open Chrome, wait for login, call ``read(page)`` and emit its offers. Returns an exit code."""
    profile = DATA_DIR / profile_name
    profile.mkdir(parents=True, exist_ok=True)
    emit("starting", "sync.opening_chrome")
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(profile), channel="chrome", headless=False, no_viewport=True)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(start_url, wait_until="load", timeout=45000)
            page.bring_to_front()
            emit("waiting_login", "sync.waiting_login", {"site": site_label})
            page = wait_for_login(ctx, base_url, login_markers, site_label)
            if page is None:
                emit("error", "sync.login_incomplete")
                return 1
            emit("fetching", "sync.logged_in")
            emit("result", offers=read(page))
            return 0
        except SyncError as e:
            emit("error", e.code, e.params)
            return 1
        except Exception as e:  # window closed mid-way, network error, page layout changed …
            emit("error", "sync.read_failed", {"error": str(e)})
            return 1
        finally:
            try:
                ctx.close()
            except Exception:
                pass


def main(*args, **kwargs) -> None:
    sys.exit(run(*args, **kwargs))
