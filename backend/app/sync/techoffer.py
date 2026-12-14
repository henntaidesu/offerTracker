"""TechOffer offer reader. Run as ``python -m app.sync.techoffer``.

Read-only (never clicks or sends anything). The offer list page loads every category itself
(api.techoffer.jp/offer/nuser/{unanswered,hold,inProgress,screening,ended}/fetch); those responses
are captured. An offer page (/offer/{id}, which marks the offer as read) is opened only when its
job conditions have not been stored yet or the list shows a message newer than the stored ones;
its own fetch (offer/nuser/fetch?offer_id=) carries the messages and the 初任給 / 待遇 text.
"""
import re
import sys
import time
import unicodedata
from datetime import date, timedelta

from .browser import LOGIN_TIMEOUT, SyncError, emit, known, main, settings, try_auto_login

BASE = "https://app.techoffer.jp"
OFFER_URL = f"{BASE}/offer?type=unanswered"
LIST_PATH = "/offer/nuser/{}/fetch"
DETAIL_PATH = "/offer/nuser/fetch?offer_id="
# login now happens on TECH OCEAN ID (account.techocean.app/sign-in?...), not on app.techoffer.jp itself
LOGIN_MARKERS = ("/login", "/sign-in", "account.techocean.app", "/auth/callback", "/simple-regist", "/studyField",
                 "accounts.google")

# list category -> status label (later categories override earlier ones for the same offer)
CATEGORIES = [("unanswered", "未回答"), ("hold", "保留"), ("screening", "受諾済み"),
              ("inProgress", "受諾済み"), ("ended", "終了")]
FINISHED_LABELS = ("終了", "辞退")
EXTRA_WAIT = 4  # seconds to keep collecting list responses after the first one arrives

# settings.degree -> words that introduce that degree's 初任給 in the free-text 待遇 field
DEGREE_WORDS = {
    "master": ("大学院修了", "大学院卒", "院了", "院卒", "修士了", "修士卒", "修士", "大学院"),
    "bachelor": ("大学卒", "大卒", "学部卒", "学士", "大学"),
    "doctor": ("博士了", "博士卒", "博士"),
}
AMOUNT = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{5,7})円|(\d{2,3}(?:\.\d+)?)万")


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


def normalize(raw: dict, status_label: str) -> dict | None:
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
        raw.get("specialSelectionRoute") or "",
        f"AI推薦文：{reason}" if reason else "",
    ) if x)
    return {
        "external_id": str(raw["id"]),
        "company": raw["cuserName"],
        "url": f"{BASE}/offer/{raw['id']}",
        "status_label": status_label,
        "position": raw.get("title") or "",
        "location": "",
        "deadline": deadline,
        "received_at": parse_received(raw.get("maxMessageRegist")),
        "tags": ", ".join(tags),
        "notes": notes,
        "logo": raw.get("cuserImage") if str(raw.get("cuserImage") or "").startswith("http") else "",
        "_latest_message": parse_received(raw.get("maxMessageRegist")),
    }


def salary_from_text(text: str, degree: str) -> int | None:
    """Monthly 円 for the degree out of free text like '大学院修了：251,500円' / '修士了 月給25万円'."""
    t = unicodedata.normalize("NFKC", re.sub(r"[ 　]", "", text or ""))
    for word in DEGREE_WORDS.get(degree, ()):
        for m in re.finditer(re.escape(word), t):
            if degree == "bachelor" and t[m.end():m.end() + 1] == "院":  # 大学 inside 大学院
                continue
            if degree == "master" and "博士" in t[max(0, m.start() - 4):m.end() + 4]:
                continue
            a = AMOUNT.search(t[m.end():m.end() + 40])
            if not a:
                continue
            yen = int(a[1].replace(",", "")) if a[1] else round(float(a[2]) * 10000)
            if 100_000 <= yen <= 2_000_000:  # a monthly figure, not an annual one / noise
                return yen
    return None


def posting_from_detail(offer_id: str, d: dict, degree: str) -> dict:
    sections = [("待遇・福利厚生", d.get("welfare")), ("勤務環境", d.get("workEnvironment")),
                ("募集対象", d.get("recruitmentTarget")), ("選考フロー", d.get("recruitmentFlow")),
                ("主な仕事", d.get("mainWork"))]
    summary = "\n\n".join(f"■ {name}\n{text.strip()}" for name, text in sections if text and text.strip())
    return {
        "external_id": offer_id,
        "title": d.get("offerTitle") or d.get("cuserName") or "",
        "url": f"{BASE}/offer/{offer_id}",
        "salary_monthly": salary_from_text(d.get("welfare") or "", degree),
        "summary": summary,
        "data": d,  # only `result`; the response's app-auth block (tokens) is never kept
        "published_at": None,
    }


def messages_from_detail(offer_id: str, d: dict) -> list[dict]:
    out = []
    for m in d.get("messages") or []:
        incoming = m.get("ownerType") != "nUser"
        events = [e.get("eventTitle") for e in m.get("event") or [] if e.get("eventTitle")]
        body = "\n\n".join(x for x in (m.get("messageTitle"), m.get("message"),
                                       *(f"［活动］{e}" for e in events)) if x)
        out.append({
            "external_id": f"{offer_id}-{m.get('messageId')}",
            "direction": "in" if incoming else "out",
            "sender": (d.get("cuserName") or "") if incoming else "我",
            "category": "活动邀请" if events else "",
            "body": body,
            "sent_at": parse_received(m.get("messageRegist")),
        })
    return out


def read_detail(page, offer_id: str) -> dict:
    with page.expect_response(lambda r: DETAIL_PATH + offer_id in r.url and r.ok, timeout=30000) as info:
        page.goto(f"{BASE}/offer/{offer_id}", wait_until="load", timeout=45000)
    return info.value.json().get("result") or {}


def capture_lists(page) -> dict[str, list]:
    captured: dict[str, list] = {}
    paths = {LIST_PATH.format(name): name for name, _ in CATEGORIES}

    def on_response(resp):
        if resp.request.method != "GET" or not resp.ok:
            return
        name = next((n for p, n in paths.items() if p in resp.url), None)
        if not name:
            return
        try:
            body = resp.json()
        except Exception:
            return
        # some categories answer {"result": [...]}, others (inProgress, ended) a bare list; an empty category may answer
        # {"result": null} (unanswered once every offer has been answered)
        if isinstance(body, list):
            captured[name] = body
        elif isinstance(body, dict) and "result" in body and isinstance(body["result"], (list, type(None))):
            captured[name] = body["result"] or []

    page.context.on("response", on_response)
    # The SPA may redirect to /login only after the first paint, so keep (re)opening the list page
    # until its fetches succeed; while a login page is showing, just wait for the user. The list page does not fetch
    # every category (hold is not among them), so once the first list has come in the others get EXTRA_WAIT seconds.
    deadline = time.time() + LOGIN_TIMEOUT
    last_goto = 0.0
    first_at = None
    while True:
        if captured and first_at is None:
            first_at = time.time()
        if len(captured) == len(paths) or (first_at and time.time() - first_at > EXTRA_WAIT):
            break
        if time.time() > deadline:
            raise SyncError("sync.list_timeout")
        if page.is_closed():
            raise SyncError("sync.window_closed")
        url = page.url
        now = time.time()
        if any(k in url for k in LOGIN_MARKERS):
            if not try_auto_login(page, "TechOffer"):
                emit("waiting_login", "sync.waiting_login", {"site": "TechOffer"})
        elif first_at is None and now - last_goto > 3 and (not url.startswith(OFFER_URL) or now - last_goto > 20):
            emit("fetching", "sync.logged_in")
            page.goto(OFFER_URL, wait_until="load", timeout=45000)
            last_goto = time.time()
        page.wait_for_timeout(1000)
    return captured


def read_offers(page) -> list[dict]:
    lists = capture_lists(page)
    offers: dict[str, dict] = {}
    for name, label in CATEGORIES:
        for raw in lists.get(name) or []:
            unofficial = raw.get("isAcceptedUnofficialOffer") or raw.get("isUnofficialOffer")
            item = normalize(raw, "内定" if unofficial else label)
            if not item:
                continue
            prev = offers.get(item["external_id"])
            if prev:  # later categories win for the label; keep earlier non-empty fields (deadline …)
                for k, v in item.items():
                    if v and (k == "status_label" or not prev.get(k)):
                        prev[k] = v
            else:
                offers[item["external_id"]] = item
    if lists.get("unanswered"):  # field names are reverse-engineered; log them for future fixes
        print(f"techoffer item keys: {sorted(lists['unanswered'][0])}", file=sys.stderr, flush=True)
    breakdown = ", ".join(f"{k} {len(v)}" for k, v in lists.items())
    emit("fetching", "sync.offers_loaded", {"count": len(offers), "breakdown": breakdown})

    degree = settings().get("degree", "master")
    seen = known()
    todo = []
    for o in offers.values():
        state = seen.get(o["external_id"], {})
        stored = (state.get("last_message_at") or "")[:16]
        newer = bool(o["_latest_message"]) and o["_latest_message"][:16] > stored
        finished = any(k in o["status_label"] for k in FINISHED_LABELS)
        if not state.get("postings_checked") or (newer and not (finished and state.get("messages_synced"))):
            todo.append(o)
    for i, item in enumerate(todo, 1):
        emit("fetching", "sync.reading_details", {"index": i, "total": len(todo), "company": item["company"]})
        try:
            detail = read_detail(page, item["external_id"])
        except Exception as e:  # one offer failing shouldn't lose the whole sync
            emit("fetching", "sync.detail_failed", {"company": item["company"], "error": str(e)})
            continue
        posting = posting_from_detail(item["external_id"], detail, degree)
        item.update(
            postings=[posting], postings_checked=True,
            salary_min=posting["salary_monthly"], salary_max=posting["salary_monthly"],
            messages=messages_from_detail(item["external_id"], detail), messages_checked=True,
        )
        if not item["location"]:
            item["location"] = " ".join(x for x in (detail.get("cuserAdds"), detail.get("cuserAddSub")) if x)
    for o in offers.values():
        o.pop("_latest_message", None)
    return list(offers.values())


if __name__ == "__main__":
    main("techoffer_profile", OFFER_URL, BASE, LOGIN_MARKERS, read_offers, "TechOffer")
