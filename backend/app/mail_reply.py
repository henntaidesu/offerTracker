"""How an answer or a forward is put together, the way Gmail's web client does it.

- 回复 goes to the Reply-To of the mail (else its sender); 全部回复 also to everyone it went to (To) and keeps its Cc, the
  user's own address left out. Answering one's own sent mail writes to its receivers again.
- The subject gets "Re: " / "Fwd: " unless it starts with one already.
- In-Reply-To = the Message-ID of the mail answered, References = its References plus that ID: every mail program threads
  the answer, the receiver's and the user's own Gmail alike.
- The mail answered is quoted under the text: an attribution line ("2026年12月8日(火) 8:57 名前 <addr>:") and its text with
  "> " in front of each line; a forward has Gmail's "---------- Forwarded message ---------" block. Both are also sent as
  HTML in Gmail's own markup (gmail_quote), so a Gmail receiver folds the quote away as it does for Gmail's mails.
- The From shows the user's name (settings mail_from_name, else the 氏名 of the エントリーシート).

Mails stored before Reply-To / References were kept (both NULL) get them from Gmail the first time they are answered.
"""
import html
import re
import sqlite3
from datetime import datetime
from email.headerregistry import Address
from email.utils import getaddresses
from html.parser import HTMLParser

from .database import get_settings
from .mailbox import find_message, open_all_mail, read_reply_headers
from .mailbox import connect as imap_connect
from .sync.base import get_login

MAX_REFS = 20  # References kept: the first (the start of the thread) and the latest ones, as RFC 5322 suggests
KANA = re.compile(r"[぀-ヿ]")
CJK = re.compile(r"[一-鿿]")
URL = re.compile(r"https?://[^\s<>\"'()\[\]（）「」『』、。，]+")
JA_WEEKDAYS = "月火水木金土日"
ZH_WEEKDAYS = "一二三四五六日"
EN_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
EN_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
QUOTE_STYLE = "margin:0px 0px 0px 0.8ex;border-left:1px solid rgb(204,204,204);padding-left:1ex"


# ---------- addresses ----------

def entries(header: str | None) -> list[tuple[str, str]]:
    """'Name <a@b>, c@d' -> [('Name', 'a@b'), ('', 'c@d')]; a list the strict parser cannot read gives []."""
    value = re.sub(r"\s*[,;\n][\s,;]*", ", ", header or "").strip(" ,")
    return [(n.strip(), a.strip()) for n, a in getaddresses([value]) if a.strip()] if value else []


def fmt(name: str, addr: str) -> str:
    try:
        return str(Address(display_name=name, addr_spec=addr)) if name else addr
    except (ValueError, IndexError):
        return addr


def recipients(mail: dict, mine: str, everyone: bool) -> tuple[str, str]:
    """(To, Cc) of an answer to mail: 回复 (everyone False) or 全部回复."""
    mine = (mine or "").strip().lower()
    if mail.get("sent"):
        to, cc = entries(mail.get("to_addr")), entries(mail.get("cc_addr")) if everyone else []
    else:
        to = entries(mail.get("reply_to")) or [(mail.get("sender_name") or "", mail.get("sender_addr") or "")]
        cc = []
        if everyone:
            to += entries(mail.get("to_addr"))
            cc = entries(mail.get("cc_addr"))
    seen = {mine}
    out: list[list[str]] = [[], []]
    for i, group in enumerate((to, cc)):
        for name, addr in group:
            if addr and addr.lower() not in seen:
                seen.add(addr.lower())
                out[i].append(fmt(name, addr))
    if not out[0] and to:  # a mail to oneself: the answer goes to oneself
        out[0] = [fmt(*to[0])]
    return ", ".join(out[0]), ", ".join(out[1])


def has_others(mail: dict, mine: str) -> bool:
    """Would 全部回复 reach more people than 回复?"""
    return recipients(mail, mine, True) != recipients(mail, mine, False)


# ---------- subject, thread ----------

def reply_subject(subject: str) -> str:
    return subject if re.match(r"\s*re\s*[:：]", subject or "", re.I) else f"Re: {subject or ''}".strip()


def forward_subject(subject: str) -> str:
    return subject if re.match(r"\s*fwd?\s*[:：]", subject or "", re.I) else f"Fwd: {subject or ''}".strip()


def real_id(mid: str) -> str:
    """The Message-ID as a header writes it; '' for the made-up one of a mail stored without (uid-…)."""
    mid = (mid or "").strip()
    if not mid or mid.startswith("uid-"):
        return ""
    return mid if mid.startswith("<") else f"<{mid}>"


def references(mail: dict) -> str:
    """References of an answer to mail: its own References and its Message-ID."""
    ids = re.findall(r"<[^<>\s]+>", mail.get("refs") or "")
    if own := real_id(mail.get("message_id")):
        ids.append(own)
    ids = list(dict.fromkeys(ids))
    if len(ids) > MAX_REFS:
        ids = ids[:1] + ids[-(MAX_REFS - 1):]
    return " ".join(ids)


# ---------- the quote ----------

def language(mail: dict) -> str:
    """ja / zh / en: the language the attribution is written in, the one of the mail answered."""
    text = f"{mail.get('subject') or ''}\n{(mail.get('body') or '')[:2000]}"
    return "ja" if KANA.search(text) else "zh" if CJK.search(text) else "en"


def when(sent_at: str | None, lang: str) -> str:
    try:
        dt = datetime.fromisoformat(sent_at or "")
    except ValueError:
        return ""
    if lang == "ja":
        return f"{dt.year}年{dt.month}月{dt.day}日({JA_WEEKDAYS[dt.weekday()]}) {dt.hour}:{dt.minute:02d}"
    if lang == "zh":
        return f"{dt.year}年{dt.month}月{dt.day}日周{ZH_WEEKDAYS[dt.weekday()]} {dt.hour:02d}:{dt.minute:02d}"
    hour = dt.hour % 12 or 12
    return (f"{EN_WEEKDAYS[dt.weekday()]}, {EN_MONTHS[dt.month - 1]} {dt.day}, {dt.year} at {hour}:{dt.minute:02d} "
            f"{'AM' if dt.hour < 12 else 'PM'}")


def author(mail: dict, mine: str, my_name: str) -> tuple[str, str]:
    if mail.get("sent"):
        return my_name, mine
    return mail.get("sender_name") or "", mail.get("sender_addr") or ""


def attribution(mail: dict, mine: str, my_name: str) -> str:
    lang = language(mail)
    who = fmt(*author(mail, mine, my_name))
    at = when(mail.get("sent_at"), lang)
    if lang == "ja":
        return f"{at} {who}:".strip()
    if lang == "zh":
        return f"{who} 于{at}写道：" if at else f"{who} 写道："
    return f"On {at} {who} wrote:" if at else f"{who} wrote:"


def forward_lines(mail: dict, mine: str, my_name: str) -> list[str]:
    lines = ["---------- Forwarded message ---------", f"From: {fmt(*author(mail, mine, my_name))}",
             f"Date: {when(mail.get('sent_at'), language(mail))}", f"Subject: {mail.get('subject') or ''}"]
    if mail.get("to_addr"):
        lines.append(f"To: {mail['to_addr']}")
    if mail.get("cc_addr"):
        lines.append(f"Cc: {mail['cc_addr']}")
    return lines


def quote_text(mail: dict, kind: str, mine: str, my_name: str) -> str:
    """What goes under the user's text (starting with the blank lines between them): the quoted mail of an answer, the
    forwarded one of a forward."""
    body = (mail.get("body") or "").replace("\r\n", "\n").rstrip()
    if kind == "forward":
        return "\n\n" + "\n".join(forward_lines(mail, mine, my_name)) + "\n\n\n" + body
    quoted = "\n".join(">" + (" " + line if line and not line.startswith(">") else line) for line in body.split("\n"))
    return f"\n\n{attribution(mail, mine, my_name)}\n\n{quoted}"


def text_html(text: str) -> str:
    """Plain text as HTML: escaped, web addresses linked, line breaks kept."""
    out, last = [], 0
    for m in URL.finditer(text):
        out.append(html.escape(text[last:m.start()]))
        out.append(f'<a href="{html.escape(m.group(0))}">{html.escape(m.group(0))}</a>')
        last = m.end()
    out.append(html.escape(text[last:]))
    return "".join(out).replace("\n", "<br>")


ALLOWED_TAGS = {"a", "b", "strong", "i", "em", "u", "s", "strike", "br", "p", "div", "span", "ul", "ol", "li", "blockquote",
                "font", "h1", "h2", "h3", "pre", "code", "hr", "sub", "sup"}
VOID_TAGS = {"br", "hr"}
DROP_CONTENT = {"script", "style", "head", "title", "iframe", "object", "embed", "svg", "math", "template"}
STYLE_PROPS = {"color", "background-color", "font-size", "font-weight", "font-style", "font-family", "text-decoration",
               "text-align", "margin-left", "padding-left"}
SAFE_STYLE_VALUE = re.compile(r"^[#\w\s.,%()'\"-]*$")


class _Cleaner(HTMLParser):
    """Keeps the formatting a mail editor makes (bold, lists, links, colors …) and nothing else: no scripts, no event
    handlers, no javascript: links, no remote CSS."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP_CONTENT:
            self.skip += 1
            return
        if self.skip or tag not in ALLOWED_TAGS:
            return
        if tag in ("li", "p") and self.open and self.open[-1] == tag:  # <li>1<li>2: the first one ends where the next begins
            self.out.append(f"</{self.open.pop()}>")
        kept = []
        for name, value in attrs:
            value = value or ""
            if name == "href" and tag == "a" and re.match(r"^(https?:|mailto:)", value.strip(), re.I):
                kept.append(f'href="{html.escape(value.strip())}"')
            elif name == "style":
                rules = []
                for rule in value.split(";"):
                    prop, _, val = rule.partition(":")
                    prop, val = prop.strip().lower(), val.strip()
                    if prop in STYLE_PROPS and val and SAFE_STYLE_VALUE.match(val) and "url" not in val.lower():
                        rules.append(f"{prop}:{val}")
                if rules:
                    kept.append(f'style="{html.escape(";".join(rules))}"')
            elif tag == "font" and name in ("color", "size", "face") and SAFE_STYLE_VALUE.match(value):
                kept.append(f'{name}="{html.escape(value)}"')
            elif name == "dir" and value in ("ltr", "rtl", "auto"):
                kept.append(f'dir="{value}"')
        self.out.append(f"<{tag}{''.join(' ' + a for a in kept)}>")
        if tag not in VOID_TAGS:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in DROP_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in self.open:
            return
        while self.open:  # closes what the editor left open inside it
            last = self.open.pop()
            self.out.append(f"</{last}>")
            if last == tag:
                break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))


def clean_html(markup: str) -> str:
    """The rich text of the editor, reduced to formatting that is safe to send."""
    cleaner = _Cleaner()
    cleaner.feed(markup or "")
    cleaner.close()
    return "".join(cleaner.out) + "".join(f"</{t}>" for t in reversed(cleaner.open))


def compose(body: str, mail: dict | None, kind: str, mine: str, my_name: str, own_html: str = "") -> tuple[str, str]:
    """(text, html) of a mail: the user's body (own_html = the same as rich text, from the editor), and under it the mail
    answered / forwarded when there is one."""
    own = body.rstrip()
    own_part = f'<div dir="ltr">{clean_html(own_html) if own_html.strip() else text_html(own)}</div>'
    if mail is None:
        return body, own_part
    text = own + quote_text(mail, kind, mine, my_name)
    quoted = text_html((mail.get("body") or "").replace("\r\n", "\n").rstrip())
    if kind == "forward":
        head = "<br>".join(text_html(line) for line in forward_lines(mail, mine, my_name))
        tail = f'<div class="gmail_quote"><div dir="ltr" class="gmail_attr">{head}<br></div><br><br>{quoted}</div>'
    else:
        tail = (f'<div class="gmail_quote"><div dir="ltr" class="gmail_attr">{text_html(attribution(mail, mine, my_name))}<br></div>'
                f'<blockquote class="gmail_quote" style="{QUOTE_STYLE}">{quoted}</blockquote></div>')
    return text, f"{own_part}<br>{tail}"


def signature_block(db: sqlite3.Connection) -> str:
    """What Gmail puts under the text of a new mail / answer: '-- ' and the signature ('' when none is set)."""
    sig = get_settings(db)["mail_signature"].strip("\n")
    return f"\n\n-- \n{sig}" if sig.strip() else ""


# ---------- who writes ----------

def default_from_name(db: sqlite3.Connection) -> str:
    from .outbox import applicant  # outbox imports mail, which imports this module
    return applicant(db, None)["name"]


def from_name(db: sqlite3.Connection) -> str:
    """The name sent mail shows with the address."""
    return get_settings(db)["mail_from_name"] or default_from_name(db)


# ---------- headers of mails stored before they were kept ----------

def with_headers(db: sqlite3.Connection, mail: dict, imap=None) -> dict:
    """mail with its Reply-To / References (and To / Cc when they were not kept): read from Gmail (所有邮件, so an archived
    or sent mail is found too) when it was stored before they were, and saved. Without a login or a connection the mail is
    answered as it is (to its sender); a mail Gmail no longer has is not looked for again."""
    if mail.get("reply_to") is not None and mail.get("refs") is not None:
        return mail
    mid = real_id(mail.get("message_id"))
    found: dict = {}
    if mid:
        login = get_login(db, "gmail")
        if not (login.get("email") and login.get("password")):
            return {**mail, "reply_to": mail.get("reply_to") or "", "refs": mail.get("refs") or ""}
        own = imap is None
        try:
            imap = imap or imap_connect(login["email"], login["password"])
            open_all_mail(imap)
            uid = find_message(imap, mid)
            found = read_reply_headers(imap, uid) if uid else {}
        except Exception:  # noqa: BLE001  a refused login, no connection, …: answered without them, looked for again next time
            return {**mail, "reply_to": mail.get("reply_to") or "", "refs": mail.get("refs") or ""}
        finally:
            if own and imap is not None:
                try:
                    imap.logout()
                except Exception:  # noqa: BLE001
                    pass
    out = {**mail, "reply_to": found.get("reply_to", ""), "refs": found.get("refs", ""),
           "to_addr": mail.get("to_addr") or found.get("to_addr", ""), "cc_addr": mail.get("cc_addr") or found.get("cc_addr", "")}
    db.execute("UPDATE emails SET reply_to = ?, refs = ?, to_addr = ?, cc_addr = ? WHERE id = ?",
               (out["reply_to"], out["refs"], out["to_addr"], out["cc_addr"], mail["id"]))
    db.commit()
    return out


# ---------- what the writing dialogs open with ----------

def draft_of(db: sqlite3.Connection, mail: dict, mode: str) -> dict:
    """To / Cc / subject of an answer (reply, replyAll) or forward of mail, the quote that will go under the text (to show
    folded, as Gmail does), and whether 全部回复 reaches more people. mail must have been through with_headers."""
    mine = (get_login(db, "gmail").get("email") or "").strip().lower()
    name = from_name(db)
    if mode == "forward":
        to, cc, subject = "", "", forward_subject(mail.get("subject") or "")
    else:
        to, cc = recipients(mail, mine, mode == "replyAll")
        subject = reply_subject(mail.get("subject") or "")
    return {"to": to, "cc": cc, "subject": subject, "reply_all": has_others(mail, mine),
            "quote": quote_text(mail, "forward" if mode == "forward" else "reply", mine, name).lstrip("\n"),
            "from": fmt(name, mine) if mine else "", "attachments": mail.get("attachments") or []}
