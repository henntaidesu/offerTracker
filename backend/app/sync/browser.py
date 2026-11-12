"""Shared helpers for scraper subprocesses (``python -m app.sync.<site>``).

Scrapers drive a normal, visible Chrome window on a dedicated profile and wait for the user to
log in by hand. They report through stdout as JSON lines: {"state": ..., "code": ..., "params": {...}},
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


def emit(state: str, code: str = "", params: dict | None = None, **data) -> None:
    print(json.dumps({"state": state, "code": code, "params": params or {}, **data}, ensure_ascii=False), flush=True)


def wait_for_login(ctx: BrowserContext, base_url: str, login_markers: tuple[str, ...]) -> Page | None:
    """Return the first tab that is on ``base_url`` and not on a login page; None if closed/timeout."""
    deadline = time.time() + LOGIN_TIMEOUT
    while time.time() < deadline:
        if not ctx.pages:
            return None
        for pg in ctx.pages:
            url = pg.url
            if url.startswith(base_url) and not any(k in url for k in login_markers):
                return pg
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
            page = wait_for_login(ctx, base_url, login_markers)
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
