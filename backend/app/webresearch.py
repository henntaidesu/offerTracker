"""Web search and page fetching for company background checks.

Searches DuckDuckGo (HTML endpoint) and Yahoo! JAPAN with a fixed set of Japanese queries,
fetches the pages that are about the company and returns their plain text. No API key needed.
"""
import hashlib
import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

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
    """'横河レンタ・リース株式会社' -> '横河レンタリース' (for matching page text)."""
    return re.sub(r"[\s・･\u3000.,、]", "", re.sub(LEGAL_FORMS, "", company))


def name_variants(company: str) -> list[str]:
    """Names a page may use for the company: the whole name and, for 'Parent Division' style names,
    each part. '株式会社テクノプロ テクノプロ・デザイン社' -> [テクノプロテクノプロデザイン社, テクノプロデザイン社, テクノプロ]"""
    parts = [core_name(x) for x in re.split(r"[\s\u3000]+", re.sub(LEGAL_FORMS, " ", company)) if x.strip()]
    variants = [core_name(company), *parts]
    return sorted({v for v in variants if len(v) >= 3}, key=len, reverse=True)


def mentions(company: str, *texts: str) -> bool:
    squashed = "".join(_squash(t) for t in texts)
    return any(v in squashed for v in name_variants(company))


def _squash(text: str) -> str:
    return re.sub(r"[\s・･　]", "", text)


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


class _Engine:
    """Serialises one search engine's requests with a minimum interval, backs off on 403 / 429 and
    rests the engine for a while when it keeps refusing."""

    def __init__(self, name: str, fn, interval: float):
        self.name, self.fn, self.interval = name, fn, interval
        self.lock, self.last, self.down_until = threading.Lock(), 0.0, 0.0

    def __call__(self, query: str) -> list[tuple[str, str]] | None:
        with self.lock:
            for wait in (0, 8, 25):
                if time.time() < self.down_until:
                    return None
                time.sleep(max(0.0, self.last + self.interval + wait - time.time()))
                self.last = time.time()
                try:
                    return self.fn(query)
                except urllib.error.HTTPError as e:
                    if e.code not in (403, 429, 503):
                        return None
                except EngineBlocked:
                    pass  # challenge page: back off and retry like a 403
                except (urllib.error.URLError, TimeoutError, OSError):
                    return None
            self.down_until = time.time() + 300
            return None


class EngineBlocked(Exception):
    """The engine answered 200 with a bot-challenge page instead of results."""


def _search_ddg(query: str) -> list[tuple[str, str]]:
    _, body = _get("https://html.duckduckgo.com/html/", urllib.parse.urlencode({"q": query, "kl": "jp-jp"}).encode())
    results = [
        (html.unescape(u), re.sub(r"<[^>]+>", "", html.unescape(t)).strip())
        for u, t in re.findall(r'class="result__a" href="([^"]+)">(.*?)</a>', body, re.S)
    ]
    if not results and "bots use DuckDuckGo" in body:
        raise EngineBlocked()
    return results


def _search_yahoo(query: str) -> list[tuple[str, str]]:
    _, body = _get("https://search.yahoo.co.jp/search?" + urllib.parse.urlencode({"p": query}))
    out = []
    for m in re.finditer(r'<a href="(https?://[^"]+)" class="sw-Card__titleInner".*?<h3[^>]*>(.*?)</h3>', body, re.S):
        out.append((html.unescape(m.group(1)), re.sub(r"<[^>]+>", "", html.unescape(m.group(2))).strip()))
    return out


ENGINES = [_Engine("DuckDuckGo", _search_ddg, 2.0), _Engine("Yahoo! JAPAN", _search_yahoo, 1.5)]


class SearchUnavailable(Exception):
    pass


def _cached(engine: _Engine, query: str) -> list[tuple[str, str]] | None:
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
    """Run every query on every engine (one thread per engine, each paced). -> results per query."""
    say = progress or (lambda *_: None)
    out: list[list[tuple[str, str]]] = [[] for _ in queries]
    answered = [0] * len(ENGINES)
    done = [0]
    lock = threading.Lock()

    def run(i_engine: int):
        engine = ENGINES[i_engine]
        for i, q in enumerate(queries):
            results = _cached(engine, q)
            with lock:
                if results is not None:
                    answered[i_engine] += 1
                    out[i] += results
                done[0] += 1
                say("research.stage_search", done[0], len(queries) * len(ENGINES))

    with ThreadPoolExecutor(len(ENGINES)) as pool:
        list(pool.map(run, range(len(ENGINES))))
    if not any(answered):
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
        if not host or NOT_OFFICIAL.search(host) or BLOCKED.search(url) or not mentions(company, title):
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
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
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


def gather(company: str, progress=None) -> list[dict]:
    """Search, crawl the official site, fetch and filter.
    -> [{n, url, title, topics, official, text, dispatch_licenses}], official-site pages first"""
    core = core_name(company)
    say = progress or (lambda *_: None)

    say("research.stage_search", 0, len(QUERIES) * len(ENGINES))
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
        try:
            final, body = _get(item["url"])
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return None
        title, text = page_text(body)
        if not mentions(company, title, text):
            return None  # page does not mention the company
        return {
            "url": final,
            "title": title or item["title"],
            "topics": sorted(item["topics"]),
            "official": False,
            "text": _focus(text, [company, core, *FOCUS_KEYS], PAGE_CHARS),
            "dispatch_licenses": sorted(set(m.replace(" ", "") for m in DISPATCH_LICENSE.findall(text)))[:3],
        }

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
