"""Web search and page fetching for company background checks.

Searches Google (in Chrome via Playwright) with a fixed set of Japanese queries,
fetches the pages that are about the company and returns their plain text. No API key needed.
"""
import hashlib
import html
import http.client
import json
import random
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

from playwright.sync_api import Error as PlaywrightError, Page, sync_playwright

from .database import DATA_DIR

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
TIMEOUT = 20
MAX_BYTES = 3_000_000
MAX_PAGES = 30
SEARCH_CACHE = DATA_DIR / "search_cache"
SEARCH_CACHE_TTL = 24 * 3600
PAGE_CHARS = 16_000  # text per page handed to the extractor

# (topic, query); {c} is the company name
QUERIES = [
    ("官网", "{c} 公式サイト 会社概要"),
    ("官网", "{c} 採用サイト 新卒"),
    ("待遇", "{c} 新卒 初任給 賞与"),
    ("待遇", "{c} 採用データ 募集要項"),
    ("住房", "{c} 住宅手当 社宅 寮"),
    ("住房", "{c} 家賃補助 借上社宅 福利厚生"),
    ("工作", "{c} 平均残業時間 有給休暇取得率 年間休日"),
    ("人员", "{c} 離職率 平均勤続年数 平均年齢"),
    ("口碑", "{c} 口コミ 評判 年収"),
    ("公司", "{c} 会社概要 売上高 従業員数"),
    ("派遣", "{c} 労働者派遣事業 許可番号"),
    ("派遣", "{c} SES 客先常駐 派遣"),
]

# sites that carry the details we want; earlier = preferred when there are more pages than MAX_PAGES
PREFERRED_SITES = [
    "job.mynavi.jp", "job.rikunabi.com", "shokuba.mhlw.go.jp", "onecareer.jp", "openwork.jp",
    "syukatsu-kaigi.jp", "jobtalk.jp", "career-tasu.jp", "en-hyouban.com", "unistyle.jp", "offerbox.jp",
    "doda.jp", "en-japan.com", "type.jp", "green-japan.com", "wantedly.com", "kaisha-hyouban.com",
]
# job aggregators and search noise: their pages list many companies, not this one
BLOCKED = re.compile(
    r"stanby\.com|indeed\.com|duckduckgo|yahoo\.co\.jp|lycorp|bing\.com|google\.|youtube\.com|"
    r"twitter\.com|x\.com|facebook\.com|instagram\.com|baitoru|townwork|kyujinbox|\.pdf($|\?)"
)
# hosts that are never a company's own site (recruit media, review sites, news, databases)
NOT_OFFICIAL = re.compile(
    r"wikipedia|nikkei|prtimes|linkedin|baseconnect|houjin|salesnow|musubu|alarmbox|tsr-net|tdb\.co|"
    r"mynavi|rikunabi|r-agent|doda|en-japan|en-hyouban|openwork|jobtalk|onecareer|syukatsu|career-tasu|"
    r"unistyle|offerbox|techoffer|wantedly|green-japan|type\.jp|bizreach|mhlw\.go|xn--|minkabu|kabutan|"
    r"yahoo|irbank|buffett-code|ullet|note\.com|qiita|zenn|hatena|ameblo|navitime|mapion|itp\.ne"
)
MAX_OFFICIAL_PAGES = 14
# a job portal's page about one company: /job/39878/, /company/39876/, /company_info/10881.html; such a portal can
# live on any domain (長野県就活ナビ on shinmai.co.jp), so these never count as the company's own site
PORTAL_PAGE = re.compile(r"/(?:company|companies|corp|kigyo|job|jobs|detail)(?:_?info)?/\d{3,}", re.I)
# official-site links worth following, matched against url + anchor text
OFFICIAL_LINK = re.compile(
    r"会社概要|企業情報|会社情報|会社案内|事業|サービス|製品|沿革|採用|リクルート|新卒|募集要項|福利厚生|制度|"
    r"働き方|働く環境|数字|データ|社員|キャリア|研修|IR|決算|業績|about|company|corporate|outline|profile|"
    r"business|service|recruit|career|benefit|welfare|number|data|ir/|financ",
    re.I,
)
OFFICIAL_SKIP = re.compile(
    r"contact|inquiry|privacy|policy|sitemap|news|topics|press|faq|login|entry|form|cookie|"
    r"お問い合わせ|問合せ|ニュース|お知らせ|プライバシー|個人情報|サイトマップ|エントリー",
    re.I,
)
# crawl order on the official site: recruit / welfare / numbers first, then company outline, then the rest
OFFICIAL_PRIORITY = [
    r"福利厚生|benefit|welfare|制度|手当|社宅|寮",
    r"数字|number|data|データ",
    r"募集要項|requirement|新卒|newgrad|freshers|採用|recruit",
    r"会社概要|outline|profile|企業情報|会社情報|about|company|corporate",
    r"事業|business|service|サービス|製品|product",
    r"IR|決算|業績|financ",
]


def _official_priority(url: str) -> int:
    return next((i for i, pat in enumerate(OFFICIAL_PRIORITY) if re.search(pat, url, re.I)), len(OFFICIAL_PRIORITY))


DISPATCH_LICENSE = re.compile(r"派\s?\d{2}\s?[-－‐]\s?\d{6}")


LEGAL_FORMS = r"株式会社|（株）|\(株\)|有限会社|合同会社|Co\.,?\s*Ltd\.?|Inc\.?"


def core_name(company: str) -> str:
    """'横河レンタ・リース株式会社' -> '横河レンタリース' (for matching page text); full-width 'Ｗ２' -> 'W2'."""
    return re.sub(r"[\s・･\u3000.,、]", "", re.sub(LEGAL_FORMS, "", unicodedata.normalize("NFKC", company)))


def name_variants(company: str) -> list[str]:
    """Names a page may use for the company: the whole name and, for 'Parent Division' style names,
    each part. '株式会社テクノプロ テクノプロ・デザイン社' -> [テクノプロテクノプロデザイン社, テクノプロデザイン社, テクノプロ]"""
    parts = [core_name(x) for x in re.split(r"[\s\u3000]+", re.sub(LEGAL_FORMS, " ", company)) if x.strip()]
    # a short whole name still counts ('W2株式会社' -> 'W2'); short parts of a longer name are too loose
    core = core_name(company)
    return sorted({v for v in [core, *parts] if len(v) >= 3 or (v == core and len(v) >= 2)}, key=len, reverse=True)


def mentions(company: str, *texts: str) -> bool:
    squashed = "".join(_squash(t) for t in texts)
    return any(_name_in(v, squashed) for v in name_variants(company))


def _name_in(name: str, text: str) -> bool:
    """A short latin name ('W2') must stand alone, so it doesn't match inside 'AW23'."""
    if len(name) >= 3 or not name.isascii():
        return name in text
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text, re.I) is not None


def _squash(text: str) -> str:
    return re.sub(r"[\s・･　]", "", unicodedata.normalize("NFKC", text))


# an unreachable / misbehaving page is skipped; http.client.HTTPException covers e.g. "got more than 100 headers"
FETCH_ERRORS = (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, ValueError)


def _get(url: str, data: bytes | None = None) -> tuple[str, str]:
    """-> (final url, decoded body)."""
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept-Language": "ja,en;q=0.7"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        raw = res.read(MAX_BYTES)
        charset = res.headers.get_content_charset()
        final = res.geturl()
    if not charset:
        m = re.search(rb'charset=["\']?([\w-]+)', raw[:4000])
        charset = m.group(1).decode() if m else "utf-8"
    try:
        return final, raw.decode(charset, "replace")
    except LookupError:
        return final, raw.decode("utf-8", "replace")


GOOGLE_PROFILE = DATA_DIR / "google_profile"  # Chrome profile for searching; keeps the cookies a passed check earns
GOOGLE_INTERVAL = (2.0, 4.0)  # seconds between two searches, randomised
GOTO_INTERVAL = 1.0  # seconds between resolving two result links; faster gets them answered with a delay
VERIFY_TIMEOUT = 5 * 60  # how long the user has to pass Google's "unusual traffic" check
_google_lock = threading.Lock()  # one Chrome per profile, so research runs search one at a time

# result links on a Google results page: <a href> around an <h3> title, and the shown address (<cite>, "https://host › path");
# the href is mostly a /goto redirect
RESULTS_JS = """() => [...document.querySelectorAll('#search a:has(h3)')]
  .map(a => [a.href, a.querySelector('h3').innerText.trim(), a.querySelector('cite')?.innerText ?? ''])"""


class SearchUnavailable(Exception):
    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


def _blocked(page: Page) -> bool:
    """Google's bot check (/sorry/) or consent page instead of results."""
    url = page.url
    return "/sorry/" in url or "consent.google." in url or page.locator("#captcha-form, iframe[src*='recaptcha']").count() > 0


class _Google:
    """Google search in Chrome (Playwright, own profile; plain HTTP gets no results without JavaScript).
    Chrome starts headless on the first search that is not cached. When Google asks for a human check, Chrome is
    reopened as a visible window for the user to pass it, and the rest of the run keeps that window."""

    name = "Google"

    def __init__(self, progress):
        self.say = progress
        self.pw = self.ctx = self.page = None
        self.visible = False
        self.last = 0.0
        self.targets: dict[tuple[str, str], str | None] = {}  # (title, cite) -> resolved url, across this run's queries

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._close()
        if self.pw:
            self.pw.stop()

    def _close(self):
        if self.ctx:
            try:
                self.ctx.close()
            except PlaywrightError:
                pass
        self.ctx = self.page = None

    def _open(self, visible: bool):
        self._close()
        GOOGLE_PROFILE.mkdir(parents=True, exist_ok=True)
        try:
            self.pw = self.pw or sync_playwright().start()
            self.ctx = self.pw.chromium.launch_persistent_context(
                str(GOOGLE_PROFILE), channel="chrome", headless=not visible, no_viewport=visible, locale="ja-JP",
                args=["--disable-blink-features=AutomationControlled"])
        except PlaywrightError as e:
            raise SearchUnavailable("research.search_browser_failed", reason=str(e).strip().splitlines()[0]) from e
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        self.visible = visible

    def _verify(self, url: str):
        """Let the user pass the check in a visible window; raises when they don't within VERIFY_TIMEOUT."""
        if not self.visible:
            self._open(True)
            self.page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT * 1000)
            if not _blocked(self.page):
                return
        self.say("research.stage_search_verify", 0, 0)
        self.page.bring_to_front()
        deadline = time.time() + VERIFY_TIMEOUT
        while time.time() < deadline:
            self.page.wait_for_timeout(1000)  # pumps Playwright events; time.sleep() would not
            if not _blocked(self.page):
                return
        raise SearchUnavailable("research.search_verify_failed")

    def __call__(self, query: str) -> list[tuple[str, str]] | None:
        if self.ctx is None:
            self._open(False)
        time.sleep(max(0.0, self.last + random.uniform(*GOOGLE_INTERVAL) - time.time()))
        self.last = time.time()
        url = "https://www.google.com/search?" + urllib.parse.urlencode({"q": query, "hl": "ja", "gl": "jp", "num": 10})
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT * 1000)
            if _blocked(self.page):
                self._verify(url)
            try:
                self.page.wait_for_selector("#search", timeout=10_000)
            except PlaywrightError:
                return []  # a page without results: nothing found for this query
            rows = self.page.evaluate(RESULTS_JS)
        except PlaywrightError as e:
            if self.ctx is None or self.page.is_closed():
                raise SearchUnavailable("research.search_verify_failed") from e  # the window was closed
            return None
        seen, out = set(), []
        for href, title, cite in rows:
            if BLOCKED.search(cite.split(" ")[0]):
                continue  # not worth resolving: gather() drops these anyway
            key = (title, cite)
            if key not in self.targets:
                self.targets[key] = self._target(href)
            href = self.targets[key]
            if not href or "google." in urllib.parse.urlsplit(href).netloc or href in seen:
                continue
            seen.add(href)
            out.append((href, title))
        return out

    def _target(self, href: str) -> str | None:
        """The page a result link leads to: Google links through /goto (opaque, answered with a redirect) or /url?q=."""
        parts = urllib.parse.urlsplit(href)
        if "google." not in parts.netloc:
            return href
        if parts.path == "/url":
            return (urllib.parse.parse_qs(parts.query).get("q") or [None])[0]
        if parts.path != "/goto":
            return None
        # resolved too fast, /goto answers 200 with a delayed meta refresh instead of the redirect: wait it out once
        for _ in range(2):
            time.sleep(GOTO_INTERVAL)
            try:
                res = self.ctx.request.get(href, max_redirects=0, timeout=TIMEOUT * 1000, headers={"Referer": self.page.url})
                if res.headers.get("location"):
                    return res.headers["location"]
                m = re.search(r'content="(\d+);url=', res.text()[:2000])
            except PlaywrightError:
                return None
            if not m or int(m.group(1)) > 8:
                return None
            time.sleep(int(m.group(1)))
        return None


def _cached(engine: _Google, query: str) -> list[tuple[str, str]] | None:
    path = SEARCH_CACHE / (hashlib.sha1(f"{engine.name}|{query}".encode()).hexdigest() + ".json")
    try:
        if time.time() - path.stat().st_mtime < SEARCH_CACHE_TTL:
            return [tuple(r) for r in json.loads(path.read_text(encoding="utf-8"))]
    except (OSError, ValueError):
        pass
    results = engine(query)
    if results:
        SEARCH_CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    return results


def search_all(queries: list[str], progress=None) -> list[list[tuple[str, str]]]:
    """Run every query on Google, one after another. -> results per query."""
    say = progress or (lambda *_: None)
    out: list[list[tuple[str, str]]] = [[] for _ in queries]
    answered = 0
    with _google_lock, _Google(say) as google:
        for i, q in enumerate(queries):
            results = _cached(google, q)
            if results is not None:
                answered += 1
                out[i] = results
            say("research.stage_search", i + 1, len(queries))
    if not answered:
        raise SearchUnavailable("research.search_unavailable")
    return out


def _site_rank(url: str) -> int:
    host = urllib.parse.urlparse(url).netloc
    return next((i for i, s in enumerate(PREFERRED_SITES) if host.endswith(s)), len(PREFERRED_SITES))


def _expand(url: str) -> list[str]:
    """A Mynavi company page also has an outline and an employment page with the numbers."""
    m = re.match(r"https://job\.mynavi\.jp/(\d\d)/pc/search/corp(\d+)/", url)
    if m:
        base = f"https://job.mynavi.jp/{m.group(1)}/pc/search/corp{m.group(2)}/"
        return [base + "outline.html", base + "employment.html"]
    return []


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "iframe"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "dt", "dd", "th", "td", "section", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip, self.title, self._in_title = [], 0, "", False
        self.links, self._href, self._anchor = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._anchor = dict(attrs).get("href"), []
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            self.links.append((self._href, "".join(self._anchor).strip()))
            self._href = None
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in ("td", "th", "dt"):
            self.parts.append(" ")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)
            if self._href:
                self._anchor.append(data)


def _parse(body: str) -> _Text:
    parser = _Text()
    try:
        parser.feed(body)
    except Exception:  # malformed markup: keep whatever was parsed
        pass
    return parser


def page_text(body: str, parser: _Text | None = None) -> tuple[str, str]:
    parser = parser or _parse(body)
    text = re.sub(r"[ \t　]+", " ", "".join(parser.parts))
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    return parser.title.strip(), text


def _host(url: str) -> str:
    return urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")


def _site(host: str) -> str:
    """Registered domain: recruit.example.co.jp -> example.co.jp."""
    labels = host.split(".")
    keep = 3 if re.search(r"\.(co|or|ne|ac|go|ed|lg)\.jp$", host) else 2
    return ".".join(labels[-keep:])


def find_official(company: str, results: list[tuple[int, str, str]]) -> str | None:
    """The company's own host: the one that most often appears with the company name in the result title.
    results: [(rank, url, title)]"""
    votes: dict[str, list[int]] = {}
    for rank, url, title in results:
        host = _host(url)
        if (not host or NOT_OFFICIAL.search(host) or BLOCKED.search(url) or PORTAL_PAGE.search(url)
                or not mentions(company, title)):
            continue
        votes.setdefault(_site(host), []).append(rank)
    if not votes:
        return None
    return min(votes, key=lambda h: (-len(votes[h]), min(votes[h])))


def crawl_official(site: str, seeds: list[str], progress=None) -> list[dict]:
    """Breadth-first over the official site (any subdomain of `site`) from its top page and the seed
    pages, following only company / business / recruit / welfare links."""
    say = progress or (lambda *_: None)
    queue = list(dict.fromkeys([*seeds, f"https://www.{site}/", f"https://{site}/"]))
    seen, pages, texts = set(), [], set()

    def fetch(url):
        try:
            return _get(url)
        except FETCH_ERRORS:
            return None

    while queue and len(pages) < MAX_OFFICIAL_PAGES:
        batch = [u for u in queue[:8] if u not in seen]
        queue = queue[8:]
        seen.update(batch)
        with ThreadPoolExecutor(8) as pool:
            for got in pool.map(fetch, batch):
                if not got or len(pages) >= MAX_OFFICIAL_PAGES:
                    continue
                final, body = got
                if _site(_host(final)) != site:
                    continue  # redirected off-site
                parser = _parse(body)
                title, text = page_text(body, parser)
                if len(text) > 200 and text[:2000] not in texts:
                    texts.add(text[:2000])
                    pages.append({"url": final, "title": title, "text": text})
                    say("research.stage_crawl_site", len(pages), MAX_OFFICIAL_PAGES)
                for href, anchor in parser.links:
                    link = urllib.parse.urljoin(final, href).split("#")[0]
                    if (link.startswith("http") and _site(_host(link)) == site and link not in seen
                            and link not in queue
                            and not re.search(r"\.(pdf|jpe?g|png|gif|zip|xlsx?|docx?)$|/en/|/english/", link, re.I)
                            and not OFFICIAL_SKIP.search(link + " " + anchor)
                            and OFFICIAL_LINK.search(link + " " + anchor)):
                        queue.append(link)
        queue.sort(key=_official_priority)
    return pages


def _focus(text: str, keys: list[str], limit: int) -> str:
    """Long pages: keep the windows around the company name and pay / welfare keywords."""
    if len(text) <= limit:
        return text
    hits = sorted({m.start() for k in keys for m in re.finditer(re.escape(k), text)})
    spans, size = [], 1200
    for h in hits:
        a, b = max(0, h - size // 2), h + size // 2
        if spans and a <= spans[-1][1]:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    out = "\n…\n".join(text[a:b] for a, b in spans)
    return (out or text)[:limit]


FOCUS_KEYS = ["初任給", "賞与", "ボーナス", "住宅", "社宅", "寮", "家賃", "手当", "残業", "休日", "有給", "離職",
              "勤続", "平均年齢", "従業員", "売上", "派遣", "常駐", "SES", "口コミ", "評価", "福利厚生", "年収"]


def _fetch(company: str, item: dict, keys: list[str]) -> dict | None:
    """One search result -> page dict, or None when it is unreachable or does not mention the company."""
    try:
        final, body = _get(item["url"])
    except FETCH_ERRORS:
        return None
    title, text = page_text(body)
    if not mentions(company, title, text):
        return None  # page does not mention the company
    return {
        "url": final,
        "title": title or item["title"],
        "topics": sorted(item["topics"]),
        "official": False,
        "text": _focus(text, [company, core_name(company), *keys], PAGE_CHARS),
        "dispatch_licenses": sorted(set(m.replace(" ", "") for m in DISPATCH_LICENSE.findall(text)))[:3],
    }


def gather(company: str, progress=None) -> list[dict]:
    """Search, crawl the official site, fetch and filter.
    -> [{n, url, title, topics, official, text, dispatch_licenses}], official-site pages first"""
    core = core_name(company)
    say = progress or (lambda *_: None)

    say("research.stage_search", 0, len(QUERIES))
    results = search_all([q.format(c=company) for _, q in QUERIES], progress)
    batches = [(topic, r) for (topic, _), r in zip(QUERIES, results)]
    found: dict[str, dict] = {}
    raw = [(rank, url, title) for _, results in batches for rank, (url, title) in enumerate(results)]
    official = find_official(company, raw)
    for topic, results in batches:
        for rank, (url, title) in enumerate(results):
            url = url.split("#")[0]
            if not url.startswith("http") or BLOCKED.search(url):
                continue
            if official and _site(_host(url)) == official:
                continue  # official pages are crawled separately below
            # skip results that are clearly about another company
            if not mentions(company, title) and _site_rank(url) == len(PREFERRED_SITES) and rank > 4:
                continue
            item = found.setdefault(url, {"url": url, "title": title, "topics": set(), "hits": 0, "best": rank})
            item["topics"].add(topic)
            item["hits"] += 1
            item["best"] = min(item["best"], rank)
            for extra in _expand(url):
                found.setdefault(extra, {"url": extra, "title": title, "topics": {"待遇"}, "hits": 2, "best": 0})

    # make sure every topic (housing in particular) keeps some pages
    ranked = sorted(found.values(), key=lambda i: (-i["hits"], _site_rank(i["url"]), i["best"]))
    chosen, per_topic = [], {}
    for item in ranked:
        if any(per_topic.get(t, 0) < 3 for t in item["topics"]):
            chosen.append(item)
            for t in item["topics"]:
                per_topic[t] = per_topic.get(t, 0) + 1
    chosen += [i for i in ranked if i not in chosen]
    chosen = chosen[: MAX_PAGES + 8]  # some will be dropped as unreachable / unrelated

    def fetch(item):
        return _fetch(company, item, FOCUS_KEYS)

    pages, seen = [], set()
    if official:
        say("research.stage_crawl_site", 0, MAX_OFFICIAL_PAGES)
        seeds = list(dict.fromkeys(u.split("#")[0] for _, u, _ in raw if _site(_host(u)) == official))
        for page in crawl_official(official, seeds, progress):
            seen.add(page["url"])
            pages.append({
                "url": page["url"], "title": page["title"], "topics": ["官网"], "official": True,
                "text": _focus(page["text"], [company, core, *FOCUS_KEYS], PAGE_CHARS),
                "dispatch_licenses": sorted(set(m.replace(" ", "") for m in DISPATCH_LICENSE.findall(page["text"])))[:3],
            })
    n_official = len(pages)

    say("research.stage_fetch_pages", 0, len(chosen))
    with ThreadPoolExecutor(8) as pool:
        for i, page in enumerate(pool.map(fetch, chosen), 1):
            say("research.stage_fetch_pages", i, len(chosen))
            if page and page["url"] not in seen and len(pages) < n_official + MAX_PAGES:
                seen.add(page["url"])
                pages.append(page)
    for n, page in enumerate(pages, 1):
        page["n"] = n
    return pages


# follow-up search for the required items the report is missing: topic -> (queries, focus keywords)
FOLLOWUP = {
    "salary": (["{c} 新卒 初任給 基本給 募集要項", "{c} 新卒 給与 月給 固定残業代"],
               ["初任給", "基本給", "月給", "月額", "固定残業", "みなし残業", "給与", "大卒", "院卒", "修士"]),
    "allowances": (["{c} 諸手当 一覧 福利厚生", "{c} 募集要項 手当 新卒"],
                   ["手当", "諸手当", "支給", "補助", "月額", "円"]),
    "bonus": (["{c} 賞与 ヶ月分 実績", "{c} ボーナス 年2回 支給実績 新卒", "{c} 年収 賞与 口コミ"],
              ["賞与", "ボーナス", "ヶ月", "か月", "年収", "決算", "寸志", "業績", "月給", "基本給"]),
    "housing": (["{c} 住宅手当 金額 新卒", "{c} 社宅 寮 家賃 自己負担", "{c} 家賃補助 借上社宅 口コミ"],
                ["住宅", "社宅", "寮", "家賃", "借上", "住居", "転勤", "勤務地", "自己負担"]),
}
MAX_FOLLOWUP_PAGES = 12


def gather_followup(company: str, topics: list[str], skip: set[str], progress=None) -> list[dict]:
    """Search only for the given FOLLOWUP topics and fetch the result pages not already in skip (urls).
    -> pages like gather(), without n; the caller numbers them after its own"""
    jobs = [(t, q.format(c=company)) for t in topics for q in FOLLOWUP[t][0]]
    results = search_all([q for _, q in jobs], progress)
    found: dict[str, dict] = {}
    for (topic, _), results_of in zip(jobs, results):
        for rank, (url, title) in enumerate(results_of):
            url = url.split("#")[0]
            if not url.startswith("http") or BLOCKED.search(url) or url in skip:
                continue
            if not mentions(company, title) and _site_rank(url) == len(PREFERRED_SITES) and rank > 4:
                continue
            item = found.setdefault(url, {"url": url, "title": title, "topics": set(), "hits": 0, "best": rank})
            item["topics"].add(topic)
            item["hits"] += 1
            item["best"] = min(item["best"], rank)
    # every missing topic keeps a couple of pages, the rest go by hits and site
    ranked = sorted(found.values(), key=lambda i: (-i["hits"], _site_rank(i["url"]), i["best"]))
    chosen, per_topic = [], {}
    for item in ranked:
        if any(per_topic.get(t, 0) < 3 for t in item["topics"]):
            chosen.append(item)
            for t in item["topics"]:
                per_topic[t] = per_topic.get(t, 0) + 1
    chosen = (chosen + [i for i in ranked if i not in chosen])[: MAX_FOLLOWUP_PAGES + 4]
    keys = [k for t in topics for k in FOLLOWUP[t][1]]
    pages = []
    with ThreadPoolExecutor(8) as pool:
        for page in pool.map(lambda item: _fetch(company, item, keys), chosen):
            if page and page["url"] not in skip and len(pages) < MAX_FOLLOWUP_PAGES:
                skip.add(page["url"])
                pages.append(page)
    return pages
