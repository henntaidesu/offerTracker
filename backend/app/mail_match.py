"""Puts mails into the company they are about.

Evidence, strongest first (the first level that points at exactly one company wins; a mail that points at several
is left for the user):
  1. the company name in the subject or the sender's display name, the name as a word of the sender's domain
     (recruit@sony.co.jp -> Sony), or the sender's address typed into the offer's 联系人 field
  2. an address mails were assigned from by hand before (not for job-site addresses, which mail for many companies)
  3. the company name in the first lines of the text
Only mails nobody has decided about are touched: a mail the user assigned, unassigned or ignored stays as it is.
"""
import re
import sqlite3
import unicodedata
from email.utils import getaddresses

# 株式会社 / Co., Ltd. ... are left out of a name so "ソニー株式会社" and "ソニー" are the same company
CORP_WORDS = re.compile(
    r"株式会社|有限会社|合同会社|\(株\)|\(有\)|\(同\)|co\.?\s*,?\s*ltd\.?|corporation|corp\.?|inc\.?|limited|ltd\.?|k\.k\.|llc|gmbh"
)
# job sites send mail for many companies from one address: what they sent says nothing about the sender
SHARED_DOMAINS = ("offerbox.jp", "techoffer.jp", "mynavi.jp", "rikunabi.com", "onecareer.jp", "wantedly.com",
                  "doda.jp", "en-japan.com", "gaishishukatsu.com", "bizreach.jp", "green-japan.com")
HEAD_CHARS = 2000  # how much of the text counts as "the first lines"


def fold(text: str) -> str:
    """Full-width -> half-width, lower case, so ＮＴＴ and ntt are the same."""
    return unicodedata.normalize("NFKC", text or "").casefold()


def company_key(name: str) -> str:
    return re.sub(r"\s+", " ", CORP_WORDS.sub(" ", fold(name))).strip()


def usable(key: str) -> bool:
    """Short names match too much: two characters are enough for kanji / kana, latin names need three."""
    cjk = any(ord(c) > 0x2E7F for c in key)
    return len(key) >= (2 if cjk else 3)


def word_pattern(key: str) -> re.Pattern:
    """The name, as a whole word where it begins / ends with a latin letter or digit (ntt must not match 'ntta')."""
    words = r"\s+".join(re.escape(w) for w in key.split())
    before = r"(?<![a-z0-9])" if re.match(r"[a-z0-9]", key[0]) else ""
    after = r"(?![a-z0-9])" if re.match(r"[a-z0-9]", key[-1]) else ""
    return re.compile(before + words + after)


def shared(addr: str) -> bool:
    domain = addr.rpartition("@")[2]
    return any(domain == d or domain.endswith("." + d) for d in SHARED_DOMAINS)


class Matcher:
    def __init__(self, db: sqlite3.Connection):
        offers = db.execute("SELECT id, company, contact, updated_at FROM offers").fetchall()
        self.keys = {}      # offer id -> company key
        self.updated = {}   # offer id -> sort key, to choose between two offers of one company
        self.names = []     # (offer id, pattern, ascii form for the domain check)
        self.contacts = []  # (offer id, folded contact text)
        for o in offers:
            key = company_key(o["company"])
            self.keys[o["id"]] = key
            self.updated[o["id"]] = (o["updated_at"] or "", o["id"])
            if usable(key):
                joined = key.replace(" ", "")
                self.names.append((o["id"], word_pattern(key), joined if joined.isascii() and joined.isalnum() else ""))
            if o["contact"]:
                self.contacts.append((o["id"], fold(o["contact"])))
        self.learned: dict[str, set[int]] = {}
        # a sent mail's sender is the user: it says nothing about which company an address belongs to
        for r in db.execute("SELECT sender_addr, offer_id FROM emails WHERE assigned_by = 'manual' AND offer_id IS NOT NULL AND sent = 0"):
            if not shared(r["sender_addr"]):
                self.learned.setdefault(r["sender_addr"], set()).add(r["offer_id"])

    def choose(self, ids: set[int]) -> int | None:
        """One offer if all candidates are the same company (several offers of a company -> the latest), else None."""
        if not ids or len({self.keys[i] for i in ids}) != 1:
            return None
        return max(ids, key=lambda i: self.updated[i])

    def match(self, mail) -> int | None:
        addr = mail["sender_addr"]
        labels = set(addr.rpartition("@")[2].split("."))
        title = fold(f"{mail['subject']} {mail['sender_name']}")

        strong = {oid for oid, pattern, ascii_key in self.names
                  if pattern.search(title) or (ascii_key and ascii_key in labels and not shared(addr))}
        if addr:
            strong |= {oid for oid, contact in self.contacts if addr in contact}
        if strong:
            return self.choose(strong)  # several companies in one subject (a newsletter): not decided here

        if (found := self.choose(self.learned.get(addr, set()))) is not None:
            return found

        head = fold((mail["head"] or "")[:HEAD_CHARS])
        return self.choose({oid for oid, pattern, _ in self.names if pattern.search(head)})


def auto_assign(db: sqlite3.Connection) -> int:
    """Assigns the mails nobody has decided about; returns how many found a company. The caller commits."""
    mails = db.execute(
        "SELECT id, sent, sender_name, sender_addr, to_addr, subject, substr(body, 1, ?) AS head FROM emails"
        " WHERE offer_id IS NULL AND ignored = 0 AND excluded = 0 AND assigned_by != 'manual'", (HEAD_CHARS,)
    ).fetchall()
    if not mails:
        return 0
    matcher = Matcher(db)
    found = 0
    for mail in mails:
        if mail["sent"]:  # a mail the user sent is about the company it went to: its first receiver stands in for the sender
            name, addr = next(((n, a) for n, a in getaddresses([mail["to_addr"]]) if a), ("", ""))
            mail = {**dict(mail), "sender_name": name, "sender_addr": addr.lower()}
        offer_id = matcher.match(mail)
        if offer_id is not None:
            db.execute("UPDATE emails SET offer_id = ?, assigned_by = 'auto' WHERE id = ?", (offer_id, mail["id"]))
            found += 1
    return found
