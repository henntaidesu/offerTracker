"""Apple (iCloud) calendars over CalDAV, signed in with the Apple ID and an app-specific password."""
import base64
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from . import ical
from .net import HttpError, request

ICLOUD = "https://caldav.icloud.com/"
NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav", "a": "http://apple.com/ns/ical/"}


class AuthError(Exception):
    """Apple ID / app-specific password refused."""


def _xml(body: bytes) -> ET.Element:
    return ET.fromstring(body)


class CalDavCalendar:
    name = "icloud"

    def __init__(self, cfg: dict, save=None):
        self.cfg = cfg
        token = base64.b64encode(f"{cfg['apple_id']}:{cfg['password']}".encode()).decode()
        self.auth = {"Authorization": f"Basic {token}", "User-Agent": "offerManager-calendar-sync"}

    def _req(self, method: str, url: str, body: str | None = None, headers: dict | None = None, depth: str | None = None):
        h = {**self.auth, **(headers or {})}
        if depth is not None:
            h["Depth"] = depth
        if body is not None and "Content-Type" not in h:
            h["Content-Type"] = "application/xml; charset=utf-8"
        try:
            return request(method, url, h, body)
        except HttpError as e:
            if e.status in (401, 403) and method in ("PROPFIND",):
                raise AuthError(str(e)) from None
            raise

    def _propfind(self, url: str, props: str, depth: str = "0") -> list[tuple[str, ET.Element]]:
        body = f'<?xml version="1.0" encoding="utf-8"?><d:propfind {self._ns()}><d:prop>{props}</d:prop></d:propfind>'
        _, _, data = self._req("PROPFIND", url, body, depth=depth)
        out = []
        for resp in _xml(data).findall("d:response", NS):
            href = urllib.parse.urljoin(url, resp.findtext("d:href", "", NS))
            for ps in resp.findall("d:propstat", NS):
                if "200" in ps.findtext("d:status", "", NS):
                    out.append((href, ps.find("d:prop", NS)))
        return out

    @staticmethod
    def _ns() -> str:
        return 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/"'

    # ---------- discovery ----------

    def home(self) -> str:
        """The calendar home URL (found once, then kept in cfg)."""
        if self.cfg.get("home"):
            return self.cfg["home"]
        found = self._propfind(ICLOUD, "<d:current-user-principal/>")
        principal = next((urllib.parse.urljoin(ICLOUD, p.findtext("d:current-user-principal/d:href", "", NS))
                          for _, p in found if p.find("d:current-user-principal/d:href", NS) is not None), None)
        if not principal:
            raise AuthError("no principal")
        found = self._propfind(principal, "<c:calendar-home-set/>")
        home = next((urllib.parse.urljoin(principal, p.findtext("c:calendar-home-set/d:href", "", NS))
                     for _, p in found if p.find("c:calendar-home-set/d:href", NS) is not None), None)
        if not home:
            raise AuthError("no calendar home")
        self.cfg["home"] = home
        return home

    def account(self) -> str:
        self.home()
        return self.cfg["apple_id"]

    def calendars(self) -> list[dict]:
        out = []
        for href, prop in self._propfind(self.home(), "<d:displayname/><d:resourcetype/><c:supported-calendar-component-set/>", "1"):
            if prop.find("d:resourcetype/c:calendar", NS) is None:
                continue
            comps = prop.find("c:supported-calendar-component-set", NS)
            if comps is not None and len(comps) and not any(c.get("name") == "VEVENT" for c in comps):
                continue  # a reminders (VTODO) list
            out.append({"id": href, "name": prop.findtext("d:displayname", "", NS) or href.rstrip("/").rsplit("/", 1)[-1],
                        "primary": False})
        return out

    def create_calendar(self, name: str) -> dict:
        """A new event calendar in the calendar home, named ``name``."""
        href = urllib.parse.urljoin(self.home(), f"{uuid.uuid4()}/")
        body = (f'<?xml version="1.0" encoding="utf-8"?><c:mkcalendar {self._ns()}><d:set><d:prop>'
                f"<d:displayname>{escape(name)}</d:displayname>"
                '<c:supported-calendar-component-set><c:comp name="VEVENT"/></c:supported-calendar-component-set>'
                "</d:prop></d:set></c:mkcalendar>")
        self._req("MKCALENDAR", href, body)
        return {"id": href, "name": name, "primary": False}

    # ---------- events ----------

    def _event(self, href: str, etag: str, text: str) -> dict | None:
        ev = ical.parse_event(text)
        if ev is None:
            return None
        return {**ev, "id": href, "etag": etag, "raw": text}

    def list(self, lo: datetime, hi: datetime) -> list[dict]:
        stamp = lambda d: d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
        body = (f'<?xml version="1.0" encoding="utf-8"?><c:calendar-query {self._ns()}>'
                "<d:prop><d:getetag/><c:calendar-data/></d:prop>"
                '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">'
                f'<c:time-range start="{stamp(lo)}" end="{stamp(hi)}"/>'
                "</c:comp-filter></c:comp-filter></c:filter></c:calendar-query>")
        url = self.cfg["calendar_id"]
        _, _, data = self._req("REPORT", url, body, depth="1")
        out = []
        for resp in _xml(data).findall("d:response", NS):
            href = urllib.parse.urljoin(url, resp.findtext("d:href", "", NS))
            prop = resp.find("d:propstat/d:prop", NS)
            text = prop.findtext("c:calendar-data", "", NS) if prop is not None else ""
            if text and (ev := self._event(href, prop.findtext("d:getetag", "", NS), text)):
                out.append(ev)
        return out

    def get(self, rid: str) -> dict | None:
        try:
            _, headers, data = self._req("GET", rid)
        except HttpError as e:
            if e.status in (404, 410):
                return None
            raise
        ev = self._event(rid, headers.get("etag", ""), data.decode("utf-8", "replace"))
        return None if ev is None or ev["cancelled"] else ev

    def _put(self, href: str, text: str, headers: dict) -> dict:
        _, res_headers, _ = self._req("PUT", href, text, {"Content-Type": "text/calendar; charset=utf-8", **headers})
        if res_headers.get("etag"):  # what the server stored is what was sent
            return self._event(href, res_headers["etag"], text)
        return self.get(href)  # no ETag in the answer: read it back

    def create(self, ev: dict) -> dict:
        uid, text = ical.new_calendar(ev)
        href = urllib.parse.urljoin(self.cfg["calendar_id"], urllib.parse.quote(uid.split("@")[0]) + ".ics")
        return self._put(href, text, {"If-None-Match": "*"})

    def update(self, remote: dict, ev: dict) -> dict:
        headers = {"If-Match": remote["etag"]} if remote.get("etag") else {}
        return self._put(remote["id"], ical.update_calendar(remote["raw"], ev), headers)

    def delete(self, rid: str, etag: str = "") -> None:
        try:
            self._req("DELETE", rid)
        except HttpError as e:
            if e.status not in (404, 410):
                raise
