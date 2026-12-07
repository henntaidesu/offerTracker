"""OfferBox offer-list reader. Run as ``python -m app.sync.offerbox``.

Read-only (never clicks or sends anything). Reads the offer list tabs, each company's 募集要項
(hiring conditions, incl. starting salary) once, and the message threads. Opening a thread marks
it as read on OfferBox; threads of finished offers are opened only once. Offer detail pages are
never opened.
"""
import base64
import re
from datetime import date, timedelta
from urllib.parse import urljoin

from .browser import emit, known, main, settings

BASE = "https://app.offerbox.jp"
LIST_TABS = ("waiting", "approved", "all")  # waiting first: it carries the reply-deadline labels
LOGIN_MARKERS = ("slogin", "sadduser", "sgooglelogin", "ssocial", "accounts.google")
MAX_PAGES = 30
MAX_POSTINGS = 5  # 募集要項 per company
MAX_MESSAGE_PAGES = 10  # 20 messages per page
LOGO_MAX = 300 * 1024  # a logo thumbnail is a few KB; a bigger file is not taken
# settings.degree -> substrings of OfferBox's salary.items[].school_type
SCHOOL_TYPES = {"bachelor": ("大卒", "学部", "大学"), "master": ("修士",), "doctor": ("博士",)}
WAITING_LABELS = ("承認待ち", "再オファー", "保留")  # site_action.SITES['offerbox']['waiting']
APPROVED_LABEL = "承認済み"
SKIP_SALARY_LABELS =("辞退", "取り消し", "取消", "期限切れ", "終了", "見送")  # don't bother with dead offers
# OfferBox mixes its own notices (【OfferBox LIVE】イベント情報 …) into the offer list; real offers link here
OFFER_HREF = re.compile(r"/v2/(?:soffer/offerapprove|smessage/index)/\d+")
NOTICE_MARKERS = ("OfferBox", "イベント情報")

PARSE_JS = r"""
() => [...document.querySelectorAll('ul.offer-list > li')].map(li => {
  const text = (sel) => (li.querySelector(sel)?.textContent || '').replace(/\s+/g, ' ').trim();
  return {
    href: li.querySelector('a[href]')?.href || '',
    labels: [...li.querySelectorAll('.labels .label')].map(e => ({
      cls: e.className, text: e.textContent.replace(/\s+/g, ' ').trim(),
    })),
    company: text('.link-list__tit'),
    business: text('.company-detail-business'),
    hq: text('.company-detail-prefecture dd'),
    listing: text('.company-detail-listing dd'),
    work_location: text('.company-detail-work-location .matched') || text('.company-detail-work-location dd'),
    work_location_more: text('.company-detail-work-location .work-location-count'),
    title: text('.link-list__title'),
    body: text('.link-list__body'),
    date: text('.link-list__date-inline'),
    logo: li.querySelector('.offer-list__logo img')?.src || '',
  };
})
"""

NEXT_PAGE_JS = r"""
() => {
  const a = document.querySelector('.pagination a[rel="next"], .pagination li.next a, a[rel="next"]');
  return a && a.href && !a.closest('.disabled') ? a.href : null;
}
"""


def parse_deadline(label: str) -> str | None:
    """'返信期限 あと4日' / '返信期限 本日' / '返信期限 2026/11/14' -> ISO date."""
    if not label:
        return None
    if m := re.search(r"(\d{4})[/年-](\d{1,2})[/月-](\d{1,2})", label):
        return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
    if m := re.search(r"あと\s*(\d+)\s*日", label):
        return (date.today() + timedelta(days=int(m[1]))).isoformat()
    if "本日" in label or "今日" in label:
        return date.today().isoformat()
    if "明日" in label:
        return (date.today() + timedelta(days=1)).isoformat()
    return None


def parse_received(text: str) -> str | None:
    """'2026/11/10 12:09' -> '2026-11-10T12:09:00'."""
    m = re.search(r"(\d{4})/(\d{1,2})/(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?", text or "")
    if not m:
        return None
    hh, mm = (int(m[4]), int(m[5])) if m[4] else (0, 0)
    return f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}T{hh:02d}:{mm:02d}:00"


def is_notice(raw: dict) -> bool:
    head = f"{raw['company']} {raw['title']}"
    return not OFFER_HREF.search(raw["href"]) or any(k in head for k in NOTICE_MARKERS)


def normalize(raw: dict) -> dict | None:
    if is_notice(raw):
        return None
    # company id: the logo path is /upload/c/<yyyymm>/<company_id>_..., the link ends with an id too
    m = re.search(r"/upload/c/\d+/(\d+)_", raw["logo"]) or re.search(r"/(\d+)/?(?:[?#].*)?$", raw["href"])
    if not m or not raw["company"]:
        return None
    status_label = deadline_label = meeting = ""
    for label in raw["labels"]:
        if "label-deadline" in label["cls"]:
            deadline_label = label["text"]
        elif "offerMeetingWay" in label["cls"]:
            meeting = label["text"]
        elif not status_label:
            status_label = label["text"]
    location = raw["work_location"]
    if raw["work_location_more"] and raw["work_location_more"] not in location:
        location = f"{location} {raw['work_location_more']}"
    notes = "\n".join(x for x in (
        raw["title"],
        raw["body"],
        f"业种：{raw['business']}" if raw["business"] else "",
        f"总部：{raw['hq']}" if raw["hq"] else "",
        f"上市区分：{raw['listing']}" if raw["listing"] else "",
    ) if x)
    return {
        "external_id": m[1],
        "company": raw["company"],
        "url": raw["href"],
        "status_label": status_label,
        "position": raw["title"],
        "location": location.strip(),
        "deadline": parse_deadline(deadline_label),
        "received_at": parse_received(raw["date"]),
        "tags": ", ".join(x for x in (meeting, raw["business"], raw["listing"]) if x),
        "notes": notes,
        "logo": raw["logo"],
    }


def yen(n) -> str:
    return f"{int(n):,}円" if n else "—"


def salary_for(cond: dict, degree: str) -> dict | None:
    """Pick the salary row for the user's degree out of a hiring-conditions JSON."""
    needles = SCHOOL_TYPES.get(degree, ())
    for row in (cond.get("salary") or {}).get("items") or []:
        if any(n in (row.get("school_type") or "") for n in needles):
            return row
    return None


def monthly_yen(row: dict) -> int | None:
    """Salary row -> monthly 円 (月給 total incl. fixed allowances/overtime; 年俸 is divided by 12)."""
    total = row.get("total_salary") or row.get("base_salary")
    if not total:
        return None
    return round(total / 12) if "年" in (row.get("salary_type") or "") else int(total)


def describe_condition(cond: dict, row: dict | None) -> str:
    sal = cond.get("salary") or {}
    hours = cond.get("work_hours") or {}
    lines = [f"■ {cond.get('title') or '募集要項'}"]
    if row:
        parts = [f"基本給 {yen(row.get('base_salary'))}"]
        if row.get("fixed_allowance"):
            parts.append(f"固定手当 {yen(row['fixed_allowance'])}")
        if row.get("fixed_overtime_pay"):
            parts.append(f"固定残業代 {yen(row['fixed_overtime_pay'])}（{row.get('fixed_overtime_hours') or '?'}h）")
        lines.append(f"{row.get('school_type')}：{row.get('salary_type') or ''} {yen(row.get('total_salary'))}"
                     f"（{' + '.join(parts)}）")
    else:
        lines.append("初任給：未找到对应学历的薪资")
    if sal.get("bonus"):
        lines.append(f"賞与：{sal['bonus']} {sal.get('bonus_details') or ''}".strip())
    if sal.get("salary_raise"):
        lines.append(f"昇給：{sal['salary_raise']} {sal.get('salary_raise_details') or ''}".strip())
    holiday = cond.get("holiday") or {}
    if holiday.get("annual_holiday"):
        lines.append(f"年間休日：{holiday['annual_holiday']}日（{holiday.get('holiday_type') or ''}）")
    if hours.get("working_time"):
        lines.append(f"勤務時間：{hours['working_time']}，月平均残業 {hours.get('monthly_average_overtime_hours') or '?'}h")
    return "\n".join(lines)


def read_postings(page, company_id: str, degree: str) -> dict:
    """Open the company's 募集要項 list and each posting; return postings + salary fields for the item."""
    page.goto(f"{BASE}/sworkingcondition/list/{company_id}", wait_until="load", timeout=45000)
    links = page.eval_on_selector_all(
        "a[href*='/hiring-condition/']", "els => [...new Set(els.map(e => e.href))]"
    )[:MAX_POSTINGS]
    postings = []
    for link in (urljoin(BASE, l) for l in links):
        # the posting page fetches its own JSON; capture that response instead of calling the API ourselves
        with page.expect_response(lambda r: "/hiring-conditions/" in r.url and r.status == 200, timeout=20000) as info:
            page.goto(link, wait_until="load", timeout=45000)
        cond = info.value.json()
        row = salary_for(cond, degree)
        posting_id = re.search(r"/hiring-condition/(\d+)", link)
        postings.append({
            "external_id": posting_id[1] if posting_id else link,
            "title": cond.get("title") or "",
            "url": link,
            "salary_monthly": monthly_yen(row) if row else None,
            "summary": describe_condition(cond, row),
            "data": cond,
            "published_at": parse_received(cond.get("published_at_datetime") or ""),
        })
    monthlies = [p["salary_monthly"] for p in postings if p["salary_monthly"]]
    return {
        "postings": postings,
        "postings_checked": True,
        "salary_min": min(monthlies) if monthlies else None,
        "salary_max": max(monthlies) if monthlies else None,
    }


def read_messages(page, company_id: str, known_ids: set[str]) -> dict:
    """Open the company's message thread and collect messages newer than the ones already stored.

    The thread page loads page 1 (newest first) itself; older pages are requested only while no
    already-stored message has been reached.
    """
    with page.expect_response(
        lambda r: "/api/messages" in r.url and f"companyId={company_id}" in r.url and r.status == 200, timeout=20000
    ) as info:
        page.goto(f"{BASE}/v2/smessage/index/{company_id}", wait_until="load", timeout=45000)
    payload = info.value.json()
    company = (payload.get("conversation") or {}).get("companyName") or ""
    messages, page_no = [], 1
    while True:
        reached_known = False
        for m in payload.get("data") or []:
            mid = str(m.get("id"))
            if mid in known_ids:
                reached_known = True
                break
            incoming = m.get("sender") != "S"
            messages.append({
                "external_id": mid,
                "direction": "in" if incoming else "out",
                "sender": company if incoming else "我",
                "category": m.get("disp") or "",
                "body": m.get("message") or "",
                "sent_at": parse_received(m.get("posttime") or "") or (m.get("posttime") or "").replace("/", "-"),
            })
        last_page = (payload.get("meta") or {}).get("lastPage") or 1
        if reached_known or page_no >= min(last_page, MAX_MESSAGE_PAGES):
            break
        page_no += 1
        resp = page.request.get(f"{BASE}/v3/student/api/messages?companyId={company_id}&page={page_no}")
        if not resp.ok:
            break
        payload = resp.json()
    return {"messages": messages, "messages_checked": True}


def keep_logos(page, bodies: dict[str, bytes]) -> None:
    """Keeps the bytes of the company logos the list pages load for their own display: OfferBox serves them only to the
    logged-in session, so the backend cannot fetch them by their address."""
    def on_response(resp):
        try:
            if resp.ok and "/upload/c/" in resp.url and resp.url not in bodies:
                body = resp.body()
                if 0 < len(body) <= LOGO_MAX:
                    bodies[resp.url] = body
        except Exception:  # no body for this response (e.g. served from the cache): read_logo asks again
            pass

    page.on("response", on_response)


def read_logo(page, url: str, bodies: dict[str, bytes]) -> str:
    """A company's logo image as base64, or '': what the list page loaded, else read through the logged-in session."""
    body = bodies.get(url)
    if body is None:
        try:
            resp = page.context.request.get(url, headers={"Referer": page.url}, timeout=15000)
            body = resp.body() if resp.ok else b""
        except Exception:  # one logo failing must not cost the sync
            body = b""
    return base64.b64encode(body).decode() if 0 < len(body) <= LOGO_MAX else ""


def read_offers(page) -> list[dict]:
    offers: dict[str, dict] = {}
    tabs_of: dict[str, set[str]] = {}  # external_id -> the list tabs it was seen in
    logo_bodies: dict[str, bytes] = {}
    keep_logos(page, logo_bodies)
    for tab in LIST_TABS:
        url = f"{BASE}/v2/soffer?type={tab}"
        for _ in range(MAX_PAGES):
            page.goto(url, wait_until="load", timeout=45000)
            page.wait_for_timeout(800)
            for raw in page.evaluate(PARSE_JS):
                item = normalize(raw)
                if not item:
                    continue
                prev = offers.get(item["external_id"])
                if prev is None:
                    offers[item["external_id"]] = item
                else:  # keep the first copy, fill gaps from later tabs
                    for k, v in item.items():
                        if v and not prev.get(k):
                            prev[k] = v
                tabs_of.setdefault(item["external_id"], set()).add(tab)
            emit("fetching", "sync.fetching_list", {"tab": tab, "count": len(offers)})
            url = page.evaluate(NEXT_PAGE_JS)
            if not url:
                break

    # answered on OfferBox itself: the offer left the 承認待ち tab for the 承認済み one, whose cards may carry no status
    # label (or still the old 再オファー one) — without this the offer would keep waiting for a reply here
    for ext_id, item in offers.items():
        tabs = tabs_of.get(ext_id, set())
        label = item["status_label"]
        if "approved" in tabs and "waiting" not in tabs and (not label or any(k in label for k in WAITING_LABELS)):
            item["status_label"] = APPROVED_LABEL

    degree = settings().get("degree", "master")
    seen = known()
    finished = lambda o: any(k in o["status_label"] for k in SKIP_SALARY_LABELS)  # noqa: E731
    state = lambda o: seen.get(o["external_id"], {})  # noqa: E731

    # logos: only for the companies whose thumbnail is not stored yet
    for item in offers.values():
        if item.get("logo") and not state(item).get("logo_cached"):
            item["logo_data"] = read_logo(page, item["logo"], logo_bodies)

    # 募集要項: once per company — companies already read are skipped
    todo = [o for o in offers.values() if not finished(o) and not state(o).get("postings_checked")]
    for i, item in enumerate(todo, 1):
        emit("fetching", "sync.reading_postings", {"index": i, "total": len(todo), "company": item["company"]})
        try:
            item.update(read_postings(page, item["external_id"], degree))
        except Exception as e:  # one company's page failing shouldn't lose the whole sync
            emit("fetching", "sync.posting_failed", {"company": item["company"], "error": str(e)})

    # messages: active threads every sync (only new messages are kept); finished threads only once
    todo = [o for o in offers.values() if not finished(o) or not state(o).get("messages_synced")]
    for i, item in enumerate(todo, 1):
        emit("fetching", "sync.reading_messages", {"index": i, "total": len(todo), "company": item["company"]})
        try:
            item.update(read_messages(page, item["external_id"], set(state(item).get("message_ids") or [])))
        except Exception as e:
            emit("fetching", "sync.message_failed", {"company": item["company"], "error": str(e)})
    return list(offers.values())


if __name__ == "__main__":
    main("offerbox_profile", f"{BASE}/v2/sindex", BASE, LOGIN_MARKERS, read_offers, "OfferBox")
