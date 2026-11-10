"""TechOffer unanswered-offer reader. Run as ``python -m app.sync.techoffer``.

Read-only: opens the unanswered list page and captures the JSON that page loads itself
(api.techoffer.jp/offer/nuser/unanswered/fetch). It never opens offer detail pages (which would
mark them as read) and never clicks anything.
"""
import re
import sys
import time
from datetime import date, timedelta

from .browser import LOGIN_TIMEOUT, emit, main

BASE = "https://app.techoffer.jp"
OFFER_URL = f"{BASE}/offer?type=unanswered"
FETCH_PATH = "/offer/nuser/unanswered/fetch"
LOGIN_MARKERS = ("/login", "/auth/callback", "/simple-regist", "/studyField", "accounts.google")
STATUS_LABEL = "未回答"


def parse_received(text) -> str | None:
    """'2026-11-10 12:09:00' / '2026/11/10' / ISO -> '2026-11-10T12:09:00'."""
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[ T](\d{1,2}):(\d{2}))?", str(text or ""))
    if not m:
        return None
    hh, mm = (int(m[4]), int(m[5])) if m[4] else (0, 0)
    return f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}T{hh:02d}:{mm:02d}:00"


def tag_names(tags) -> list[str]:
    """specialSelectionTags may be strings or objects; take whatever name-like field exists."""
    names = []
    for t in tags or []:
        if isinstance(t, dict):
            t = t.get("name") or t.get("label") or t.get("tagName") or t.get("title") or ""
        if t:
            names.append(str(t))
    return names


def normalize(raw: dict) -> dict | None:
    if not raw.get("id") or not raw.get("cuserName"):
        return None
    deadline = None
    try:
        if raw.get("offerLeft") is not None:
            deadline = (date.today() + timedelta(days=int(raw["offerLeft"]))).isoformat()
    except (TypeError, ValueError):
        pass
    tags = tag_names(raw.get("specialSelectionTags"))
    if raw.get("isHighlight"):
        tags.insert(0, "注目")
    reason = (raw.get("offerReason") or {}).get("content") or ""
    notes = "\n".join(x for x in (
        raw.get("title") or "",
        raw.get("cuserCatchphrase") or "",
        f"AI推薦文：{reason}" if reason else "",
    ) if x)
    return {
        "external_id": str(raw["id"]),
        "company": raw["cuserName"],
        "url": f"{BASE}/offer/{raw['id']}",
        "status_label": STATUS_LABEL,
        "position": raw.get("title") or "",
        "location": "",
        "deadline": deadline,
        "received_at": parse_received(raw.get("maxMessageRegist")),
        "tags": ", ".join(tags),
        "notes": notes,
    }


def read_offers(page) -> list[dict]:
    captured: dict = {}

    def on_response(resp):
        if FETCH_PATH in resp.url and resp.request.method == "GET" and resp.ok:
            try:
                body = resp.json()
            except Exception:
                return
            if isinstance(body.get("result"), list):
                captured["body"] = body

    page.context.on("response", on_response)
    # The SPA may redirect to /login only after the first paint, so keep (re)opening the list page
    # until its fetch succeeds; while a login page is showing, just wait for the user.
    deadline = time.time() + LOGIN_TIMEOUT
    last_goto = 0.0
    while "body" not in captured:
        if time.time() > deadline:
            raise RuntimeError("超时：未能读取到 TechOffer 未回答列表")
        if page.is_closed():
            raise RuntimeError("Chrome 窗口已关闭")
        url = page.url
        now = time.time()
        if any(k in url for k in LOGIN_MARKERS):
            emit("waiting_login", message="请在弹出的 Chrome 窗口中登录 TechOffer")
        elif now - last_goto > 3 and (not url.startswith(OFFER_URL) or now - last_goto > 20):
            emit("fetching", message="已登录，正在读取未回答 Offer…")
            page.goto(OFFER_URL, wait_until="load", timeout=45000)
            last_goto = time.time()
        page.wait_for_timeout(1000)

    raws = captured["body"]["result"]
    if raws:  # field names are reverse-engineered from the site bundle; log them for future fixes
        print(f"techoffer item keys: {sorted(raws[0])}", file=sys.stderr, flush=True)
    offers = [o for o in (normalize(r) for r in raws) if o]
    emit("fetching", message=f"已读取 {len(offers)} 条未回答 Offer")
    return offers


if __name__ == "__main__":
    main("techoffer_profile", OFFER_URL, BASE, LOGIN_MARKERS, read_offers, "TechOffer")
