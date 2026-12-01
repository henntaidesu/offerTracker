"""Small urllib wrapper (no extra dependency, so the PyInstaller build stays as it is)."""
import json
import urllib.error
import urllib.parse
import urllib.request


class HttpError(Exception):
    def __init__(self, status: int, body: bytes, url: str):
        super().__init__(f"HTTP {status} {url}: {body[:300].decode('utf-8', 'replace')}")
        self.status = status
        self.body = body


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # redirects are followed by request() itself, for every method
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def request(method: str, url: str, headers: dict | None = None, body: bytes | str | None = None,
            timeout: int = 30) -> tuple[int, dict, bytes]:
    """-> (status, headers with lower-case names, body). 4xx/5xx raise HttpError; redirects are followed."""
    if isinstance(body, str):
        body = body.encode("utf-8")
    for _ in range(5):
        req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        try:
            with _opener.open(req, timeout=timeout) as res:
                return res.status, {k.lower(): v for k, v in res.headers.items()}, res.read()
        except urllib.error.HTTPError as e:
            data = e.read()
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                url = urllib.parse.urljoin(url, e.headers["Location"])
                continue
            raise HttpError(e.code, data, url) from None
    raise HttpError(310, b"too many redirects", url)


def json_request(method: str, url: str, headers: dict | None = None, payload=None, form: dict | None = None):
    headers = dict(headers or {})
    body = None
    if form is not None:
        body = urllib.parse.urlencode(form)
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif payload is not None:
        body = json.dumps(payload, ensure_ascii=False)
        headers["Content-Type"] = "application/json; charset=utf-8"
    status, _, data = request(method, url, headers, body)
    return json.loads(data) if data else None

