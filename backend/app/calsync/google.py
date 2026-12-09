"""Google Calendar over its REST API, with an OAuth client of the user's own (type "Desktop app")."""
import base64
import hashlib
import html
import re
import secrets
import time
import urllib.parse
from datetime import datetime, timedelta

from .net import HttpError, json_request

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3"
SCOPE = "https://www.googleapis.com/auth/calendar"


class AuthError(Exception):
    """The stored authorization is gone (revoked, expired): the user has to connect again."""


# ---------- OAuth (authorization code + PKCE, loopback redirect to this app) ----------

def auth_request(client_id: str, redirect_uri: str) -> tuple[str, dict]:
    """-> (the URL to open, what the callback needs to finish: state + PKCE verifier + redirect)."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    query = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPE,
             "access_type": "offline", "prompt": "consent", "state": state,
             "code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{AUTH_URL}?{urllib.parse.urlencode(query)}", {"state": state, "verifier": verifier, "redirect_uri": redirect_uri}


def exchange_code(cfg: dict, code: str, pending: dict) -> dict:
    """-> the token fields to store."""
    tok = json_request("POST", TOKEN_URL, form={
        "client_id": cfg["client_id"], "client_secret": cfg.get("client_secret", ""), "code": code,
        "code_verifier": pending["verifier"], "grant_type": "authorization_code", "redirect_uri": pending["redirect_uri"]})
    if not tok.get("refresh_token"):
        raise AuthError("no refresh token")
    return {"refresh_token": tok["refresh_token"], "access_token": tok["access_token"],
            "expires_at": time.time() + int(tok.get("expires_in", 3600)) - 60}


# ---------- conversion ----------

def html_to_text(text: str) -> str:
    """Google's web editor stores descriptions as HTML."""
    if not re.search(r"<(br|p|div|a|b|i|u|span|ul|li)\b", text or "", re.I):
        return text or ""
    text = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def to_local(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)


def parse(ev: dict) -> dict:
    """A Google event as a remote event dict (see engine.py)."""
    s, e = ev.get("start", {}), ev.get("end", {})
    all_day = "date" in s
    if all_day:
        start = datetime.fromisoformat(s["date"])
        last = datetime.fromisoformat(e["date"]) - timedelta(days=1) if e.get("date") else start
        end = last if last.date() > start.date() else None
    else:
        start = to_local(s["dateTime"]) if s.get("dateTime") else None
        end = to_local(e["dateTime"]) if e.get("dateTime") else None
    private = ev.get("extendedProperties", {}).get("private", {})
    rem = ev.get("reminders", {})
    overrides = [o["minutes"] for o in rem.get("overrides", []) if "minutes" in o]
    marker = private.get("offerManagerScheduleId", "")
    return {
        "id": ev["id"], "etag": ev.get("etag", ""),
        "title": ev.get("summary", ""),
        "start": start.isoformat(timespec="seconds") if start else None,
        "end": end.isoformat(timespec="seconds") if end else None,
        "all_day": all_day,
        "location": ev.get("location", ""),
        "description": html_to_text(ev.get("description", "")),
        "url": private.get("offerManagerUrl") or ev.get("hangoutLink", ""),
        "remind": min(overrides) if overrides else None,
        "updated": to_local(ev["updated"]).isoformat(timespec="seconds") if ev.get("updated") else None,
        "schedule_id": int(marker) if str(marker).isdigit() else None,
        "recurring": bool(ev.get("recurringEventId") or ev.get("recurrence")),
        "cancelled": ev.get("status") == "cancelled",
    }


def body(ev: dict) -> dict:
    start = datetime.fromisoformat(ev["start"])
    if ev["all_day"]:
        last = datetime.fromisoformat(ev["end"]) if ev.get("end") else start
        times = {"start": {"date": start.date().isoformat()}, "end": {"date": (last + timedelta(days=1)).date().isoformat()}}
    else:
        end = datetime.fromisoformat(ev["end"]) if ev.get("end") else start + timedelta(hours=1)
        times = {"start": {"dateTime": start.astimezone().isoformat()}, "end": {"dateTime": end.astimezone().isoformat()}}
    overrides = [{"method": "popup", "minutes": int(ev["remind"])}] if ev.get("remind") is not None else []
    return {"summary": ev["title"], "location": ev.get("location", ""), "description": ev.get("description", ""), **times,
            "reminders": {"useDefault": False, "overrides": overrides},
            "extendedProperties": {"private": {"offerManagerScheduleId": str(ev.get("schedule_id") or ""),
                                               "offerManagerUrl": ev.get("url", "")}}}


# ---------- client ----------

class GoogleCalendar:
    name = "google"

    def __init__(self, cfg: dict, save):
        self.cfg = cfg
        self.save = save  # stores cfg again (a refreshed access token)

    def _token(self) -> str:
        if self.cfg.get("access_token") and self.cfg.get("expires_at", 0) > time.time():
            return self.cfg["access_token"]
        try:
            tok = json_request("POST", TOKEN_URL, form={
                "client_id": self.cfg["client_id"], "client_secret": self.cfg.get("client_secret", ""),
                "refresh_token": self.cfg["refresh_token"], "grant_type": "refresh_token"})
        except HttpError as e:
            if e.status in (400, 401):
                raise AuthError(str(e)) from None
            raise
        self.cfg.update(access_token=tok["access_token"], expires_at=time.time() + int(tok.get("expires_in", 3600)) - 60)
        self.save(self.cfg)
        return self.cfg["access_token"]

    def _call(self, method: str, path: str, payload=None, query: dict | None = None):
        url = API + path + (f"?{urllib.parse.urlencode(query)}" if query else "")
        try:
            return json_request(method, url, {"Authorization": f"Bearer {self._token()}"}, payload=payload)
        except HttpError as e:
            if e.status == 401:
                raise AuthError(str(e)) from None
            raise

    def _events(self) -> str:
        return f"/calendars/{urllib.parse.quote(self.cfg['calendar_id'], safe='')}/events"

    def account(self) -> str:
        primary = self._call("GET", "/calendars/primary")
        return primary.get("id", "")

    def calendars(self) -> list[dict]:
        items = self._call("GET", "/users/me/calendarList", query={"minAccessRole": "writer"}).get("items", [])
        return [{"id": c["id"], "name": c.get("summaryOverride") or c.get("summary", c["id"]), "primary": bool(c.get("primary"))}
                for c in items]

    def create_calendar(self, name: str) -> dict:
        cal = self._call("POST", "/calendars", payload={"summary": name})
        return {"id": cal["id"], "name": cal.get("summary", name), "primary": False}

    def list(self, lo: datetime, hi: datetime) -> list[dict]:
        out, token = [], None
        while True:
            query = {"timeMin": lo.astimezone().isoformat(), "timeMax": hi.astimezone().isoformat(), "singleEvents": "true",
                     "showDeleted": "true", "maxResults": "2500"}
            if token:
                query["pageToken"] = token
            page = self._call("GET", self._events(), query=query)
            out += [parse(e) for e in page.get("items", []) if e.get("start") or e.get("status") == "cancelled"]
            token = page.get("nextPageToken")
            if not token:
                return [e for e in out if e["start"] or e["cancelled"]]

    def get(self, rid: str) -> dict | None:
        try:
            ev = parse(self._call("GET", f"{self._events()}/{urllib.parse.quote(rid, safe='')}"))
        except HttpError as e:
            if e.status in (404, 410):
                return None
            raise
        return None if ev["cancelled"] else ev

    def create(self, ev: dict) -> dict:
        return parse(self._call("POST", self._events(), payload=body(ev)))

    def update(self, remote: dict, ev: dict) -> dict:
        return parse(self._call("PATCH", f"{self._events()}/{urllib.parse.quote(remote['id'], safe='')}", payload=body(ev)))

    def delete(self, rid: str, etag: str = "") -> None:
        try:
            self._call("DELETE", f"{self._events()}/{urllib.parse.quote(rid, safe='')}")
        except HttpError as e:
            if e.status not in (404, 410):
                raise
