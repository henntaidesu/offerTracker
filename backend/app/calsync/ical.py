"""Just enough iCalendar (RFC 5545) for one VEVENT per object, as iCloud CalDAV stores them.

Remote events are handled as plain dicts (see engine.py, "remote event"); times there are local and naive,
like the schedules table: YYYY-MM-DDTHH:MM:SS, all-day = 00:00:00 with an inclusive end day (None = one day).
"""
import re
import uuid
from datetime import date, datetime, timedelta, timezone

MARKER = "X-OFFERMANAGER-SCHEDULE-ID"  # set on events this app wrote: the schedule id they came from
URL_MARKER = "X-OFFERMANAGER-URL"
# properties this app writes; on an update they are replaced, everything else in the event is kept
MANAGED = {"SUMMARY", "DTSTART", "DTEND", "DURATION", "LOCATION", "DESCRIPTION", "URL", "LAST-MODIFIED", "DTSTAMP",
           "SEQUENCE", MARKER, URL_MARKER}


# ---------- lines ----------

def unfold(text: str) -> list[str]:
    out: list[str] = []
    for line in re.split(r"\r\n|\n|\r", text):
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        elif line:
            out.append(line)
    return out


def fold(line: str) -> str:
    """Lines longer than 75 octets continue on the next line after a space; never splits a UTF-8 character."""
    parts, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > (75 if not parts else 74):
            parts.append(cur)
            cur, size = "", 0
        cur += ch
        size += n
    parts.append(cur)
    return "\r\n ".join(parts)


def split_line(line: str) -> tuple[str, dict, str]:
    """NAME;P=V;P2="x:y":value -> (NAME, {P: V, ...}, value)."""
    quoted, i = False, 0
    for i, ch in enumerate(line):
        if ch == '"':
            quoted = not quoted
        elif ch == ":" and not quoted:
            break
    head, value = line[:i], line[i + 1:]
    name, *params = re.findall(r'(?:[^;"]|"[^"]*")+', head)
    out = {}
    for p in params:
        k, _, v = p.partition("=")
        out[k.upper()] = v.strip('"')
    return name.upper(), out, value


def unescape(value: str) -> str:
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), value)


def escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\n").replace("\n", "\\n")


# ---------- values ----------

def parse_dt(value: str, params: dict) -> tuple[datetime, bool]:
    """-> (local naive datetime, is_date)."""
    value = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value[:8], "%Y%m%d"), True
    dt = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        return dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None), False
    if tzid := params.get("TZID"):
        try:
            from zoneinfo import ZoneInfo
            return dt.replace(tzinfo=ZoneInfo(tzid)).astimezone().replace(tzinfo=None), False
        except Exception:  # an unknown zone name (e.g. a Windows one): take the time as local
            pass
    return dt, False


def parse_duration(value: str) -> timedelta | None:
    m = re.fullmatch(r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value.strip())
    if not m:
        return None
    sign = -1 if m.group(1) == "-" else 1
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    return sign * timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)


def utc_stamp(dt: datetime | None = None) -> str:
    return (dt or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


# ---------- event <-> dict ----------

def parse_event(text: str) -> dict | None:
    """The first VEVENT of an iCalendar object as a remote event dict (without id / etag); None = no VEVENT."""
    props: dict[str, tuple[dict, str]] = {}
    alarm_trigger = None
    depth = []
    for line in unfold(text):
        name, params, value = split_line(line)
        if name == "BEGIN":
            depth.append(value.upper())
            continue
        if name == "END":
            if depth and depth[-1] == "VEVENT":
                break
            if depth:
                depth.pop()
            continue
        if depth[-1:] == ["VEVENT"]:
            props.setdefault(name, (params, value))
        elif depth[-2:] == ["VEVENT", "VALARM"] and name == "TRIGGER" and alarm_trigger is None and params.get("VALUE") != "DATE-TIME":
            alarm_trigger = value
    if "DTSTART" not in props:
        return None
    start, all_day = parse_dt(props["DTSTART"][1], props["DTSTART"][0])
    end = None
    if "DTEND" in props:
        end, _ = parse_dt(props["DTEND"][1], props["DTEND"][0])
    elif "DURATION" in props and (dur := parse_duration(props["DURATION"][1])):
        end = start + dur
    if all_day:  # iCalendar's end day is exclusive, the app's inclusive (None = a one-day event)
        last = (end - timedelta(days=1)) if end else start
        end = last if last.date() > start.date() else None
    remind = None
    if alarm_trigger and (dur := parse_duration(alarm_trigger)) is not None and dur <= timedelta(0):
        remind = int(-dur.total_seconds() // 60)
    updated = None
    for key in ("LAST-MODIFIED", "DTSTAMP"):
        if key in props:
            try:
                updated = parse_dt(props[key][1], props[key][0])[0].isoformat(timespec="seconds")
                break
            except ValueError:
                pass
    text_of = lambda k: unescape(props[k][1]) if k in props else ""  # noqa: E731
    marker = props.get(MARKER, ({}, ""))[1].strip()
    return {
        "uid": props.get("UID", ({}, ""))[1],
        "title": text_of("SUMMARY"),
        "start": start.isoformat(timespec="seconds"),
        "end": end.isoformat(timespec="seconds") if end else None,
        "all_day": all_day,
        "location": text_of("LOCATION"),
        "description": text_of("DESCRIPTION"),
        "url": text_of(URL_MARKER) or props.get("URL", ({}, ""))[1],
        "remind": remind,
        "updated": updated,
        "schedule_id": int(marker) if marker.isdigit() else None,
        "recurring": "RRULE" in props or "RECURRENCE-ID" in props or "RDATE" in props,
        "cancelled": props.get("STATUS", ({}, ""))[1].upper() == "CANCELLED",
    }


def event_lines(ev: dict, sequence: int = 0) -> list[str]:
    """The properties this app writes for a remote event dict (see engine.payload)."""
    start = datetime.fromisoformat(ev["start"])
    lines = []
    if ev["all_day"]:
        last = datetime.fromisoformat(ev["end"]) if ev.get("end") else start
        lines += [f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{last + timedelta(days=1):%Y%m%d}"]
    else:
        end = datetime.fromisoformat(ev["end"]) if ev.get("end") else start + timedelta(hours=1)
        lines += [f"DTSTART:{utc_stamp(start.astimezone())}", f"DTEND:{utc_stamp(end.astimezone())}"]
    now = utc_stamp()
    lines += [f"SUMMARY:{escape(ev['title'])}", f"DTSTAMP:{now}", f"LAST-MODIFIED:{now}", f"SEQUENCE:{sequence}"]
    if ev.get("location"):
        lines.append(f"LOCATION:{escape(ev['location'])}")
    if ev.get("description"):
        lines.append(f"DESCRIPTION:{escape(ev['description'])}")
    if ev.get("url"):
        lines += [f"URL:{ev['url']}", f"{URL_MARKER}:{escape(ev['url'])}"]
    if ev.get("schedule_id"):
        lines.append(f"{MARKER}:{ev['schedule_id']}")
    if ev.get("remind") is not None:
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{escape(ev['title'])}",
                  f"TRIGGER:-PT{int(ev['remind'])}M", "END:VALARM"]
    return lines


def new_calendar(ev: dict) -> tuple[str, str]:
    """A new iCalendar object for a remote event dict -> (uid, text)."""
    uid = f"{uuid.uuid4()}@offermanager"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//offerManager//Calendar Sync//EN", "CALSCALE:GREGORIAN",
             "BEGIN:VEVENT", f"UID:{uid}", *event_lines(ev), "END:VEVENT", "END:VCALENDAR"]
    return uid, "\r\n".join(fold(x) for x in lines) + "\r\n"


def update_calendar(raw: str, ev: dict) -> str:
    """The stored object with the properties of the first VEVENT this app writes replaced; attendees, the time zone
    definitions etc. are kept. Its alarms are replaced by the app's reminder."""
    out, depth, done, sequence = [], [], False, 0
    lines = unfold(raw)
    for line in lines:
        name, _, value = split_line(line)
        if name == "SEQUENCE" and value.strip().isdigit():
            sequence = int(value.strip()) + 1
            break
    for line in lines:
        name, _, value = split_line(line)
        in_event = not done and depth[-1:] == ["VEVENT"]
        if name == "BEGIN":
            depth.append(value.upper())
            if not done and depth[-2:] == ["VEVENT", "VALARM"]:
                continue
        elif name == "END":
            closing = depth.pop() if depth else ""
            if not done and closing == "VALARM" and depth[-1:] == ["VEVENT"]:
                continue
            if not done and closing == "VEVENT":
                out += event_lines(ev, sequence)
                done = True
        elif not done and "VALARM" in depth and "VEVENT" in depth:
            continue
        elif in_event and name in MANAGED:
            continue
        out.append(line)
    return "\r\n".join(fold(x) for x in out) + "\r\n"
