"""Shared helpers for scraper subprocesses (``python -m app.sync.<site>``).

Scrapers drive a normal, visible Chrome window on a dedicated profile and wait for the user to
log in by hand. They report through stdout as JSON lines: {"state": ..., "message": ...}, ending
with {"state": "result", "offers": [...]} or {"state": "error", "message": ...}.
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


def emit(state: str, **data) -> None:
    print(json.dumps({"state": state, **data}, ensure_ascii=False), flush=True)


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
    emit("starting", message="正在打开 Chrome…")
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(profile), channel="chrome", headless=False, no_viewport=True)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(start_url, wait_until="load", timeout=45000)
            page.bring_to_front()
            emit("waiting_login", message=f"请在弹出的 Chrome 窗口中登录 {site_label}")
            page = wait_for_login(ctx, base_url, login_markers)
            if page is None:
                emit("error", message="未完成登录（窗口已关闭或超时）")
                return 1
            emit("fetching", message="已登录，正在读取 Offer 列表…")
            emit("result", offers=read(page))
            return 0
        except Exception as e:  # window closed mid-way, network error, page layout changed …
            emit("error", message=f"读取失败：{e}")
            return 1
        finally:
            try:
                ctx.close()
            except Exception:
                pass


def main(*args, **kwargs) -> None:
    sys.exit(run(*args, **kwargs))
