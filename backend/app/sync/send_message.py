"""Types one reply into a company's chat on OfferBox / TechOffer. Run as ``python -m app.sync.send_message``.

The one scraper that writes. It opens the company's thread in the Chrome profile the syncs use, puts the text into the
message box, presses the send button and checks that the site took it. What goes in comes through OFFER_REPLY
(JSON: source, external_id, text); the result is reported like a scraper's (see browser.py).

The sites' pages were not at hand when this was written, so the lookups are plain on purpose (the one message box, the one
button labelled 送信) and the run stops without sending anything whenever the page does not look like that; a screenshot
of the page is kept next to the database ({source}_reply_failed.png) so the lookups can be fitted to it. A reply that may
have gone out without being confirmed is reported as such and never sent again by itself.
"""
import json
import os
import re

from playwright.sync_api import Page

from ..database import DATA_DIR
from . import offerbox, techoffer
from .browser import SyncError, main

SITES = {
    "offerbox": {
        "profile": "offerbox_profile", "start": f"{offerbox.BASE}/v2/sindex", "base": offerbox.BASE,
        "markers": offerbox.LOGIN_MARKERS, "label": "OfferBox", "thread": f"{offerbox.BASE}/v2/smessage/index/{{id}}",
    },
    "techoffer": {
        "profile": "techoffer_profile", "start": techoffer.OFFER_URL, "base": techoffer.BASE,
        "markers": techoffer.LOGIN_MARKERS, "label": "TechOffer", "thread": f"{techoffer.BASE}/offer/{{id}}",
    },
}
BOX_HINT = re.compile(r"メッセージ|message|返信|返事|本文|reply", re.I)  # what a message box calls itself
SEND_LABEL = re.compile(r"送信|送る|^\s*send\s*$", re.I)
NOT_SEND = re.compile(r"キャンセル|取消|取り消し|cancel|しない|下書き|保存", re.I)
CONFIRM_LABEL = re.compile(r"\s*(送信する?|送る|はい|OK)\s*", re.I)  # the button of a "send this?" dialog
POSTED = re.compile(r"messag|msg|reply|chat", re.I)  # the request a send makes
WAIT_BOX = 10  # seconds the page gets to draw its message box
WAIT_SENT = 15  # seconds the site gets to answer the send


def label_of(el) -> str:
    try:
        return " ".join([el.get_attribute("value") or "", el.get_attribute("aria-label") or "", el.inner_text()])
    except Exception:  # element gone while looking at it
        return ""


def message_box(page: Page):
    """The one visible, writable message box of the page; None when there is none or the choice would be a guess."""
    boxes = [el for el in page.locator("textarea").all()
             if el.is_visible() and el.is_enabled() and not el.get_attribute("readonly")]
    if not boxes:
        boxes = [el for el in page.locator("[contenteditable=true], [contenteditable='']").all() if el.is_visible()]
    named = [el for el in boxes if BOX_HINT.search(" ".join(el.get_attribute(a) or "" for a in ("placeholder", "aria-label", "name", "id")))]
    pick = named or boxes
    return pick[0] if len(pick) == 1 else None


def send_button(page: Page, box):
    """The one enabled send button next to the box (inside its form if it has one, else anywhere on the page)."""
    form = box.locator("xpath=ancestor::form[1]")
    for scope in ([form] if form.count() else []) + [page]:
        found = []
        for sel in ("button", "input[type=submit]", "input[type=button]", "[role=button]"):
            loc = scope.locator(sel)
            for i in range(loc.count()):
                el = loc.nth(i)
                label = label_of(el)
                if SEND_LABEL.search(label) and not NOT_SEND.search(label) and el.is_visible() and el.is_enabled():
                    found.append(el)
        if len(found) == 1:
            return found[0]
    return None


def confirm_dialog(page: Page) -> None:
    """Some sites ask “send this?” first: press its 送信 / はい."""
    page.wait_for_timeout(800)
    for dialog in page.locator("[role=dialog], [role=alertdialog], .modal, .modal-dialog, .swal2-popup").all():
        if not dialog.is_visible():
            continue
        for button in dialog.locator("button, input[type=submit], input[type=button]").all():
            if CONFIRM_LABEL.fullmatch(label_of(button)) and button.is_visible() and button.is_enabled():
                button.click()
                return


def box_is_empty(box) -> bool:
    try:
        return not (box.input_value() if box.evaluate("e => e.tagName") == "TEXTAREA" else box.inner_text()).strip()
    except Exception:  # the page drew the box again: it is a fresh, empty one
        return True


def send(page: Page, site: dict, external_id: str, text: str) -> None:
    page.goto(site["thread"].format(id=external_id), wait_until="load", timeout=45000)
    box = None
    for _ in range(WAIT_BOX):
        if (box := message_box(page)) is not None:
            break
        page.wait_for_timeout(1000)
    if box is None:
        raise SyncError("reply.form_not_found", site=site["label"])
    box.fill(text)
    button = send_button(page, box)
    if button is None:
        raise SyncError("reply.form_not_found", site=site["label"])

    posted = []
    page.on("response", lambda r: posted.append(r) if r.request.method in ("POST", "PUT") and POSTED.search(r.url) else None)
    button.click()
    confirm_dialog(page)
    for _ in range(WAIT_SENT):
        if posted:
            break
        page.wait_for_timeout(1000)
    if posted:
        if not posted[-1].ok:
            raise SyncError("reply.rejected", site=site["label"], status=posted[-1].status)
        return
    # no request of the kind was seen: it counts when the box was emptied and the text is on the page now
    page.wait_for_timeout(1500)
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")[:30]
    if not (box_is_empty(box) and first_line in page.inner_text("body")):
        raise SyncError("reply.unconfirmed", site=site["label"])


def reader(source: str, external_id: str, text: str):
    def read(page: Page) -> list[dict]:
        try:
            send(page, SITES[source], external_id, text)
        except Exception:
            try:
                page.screenshot(path=str(DATA_DIR / f"{source}_reply_failed.png"), full_page=True)
            except Exception:  # the page is gone too
                pass
            raise
        return [{"sent": True}]

    return read


if __name__ == "__main__":
    job = json.loads(os.environ["OFFER_REPLY"])
    chosen = SITES[job["source"]]
    main(chosen["profile"], chosen["start"], chosen["base"], chosen["markers"],
         reader(job["source"], str(job["external_id"]), job["text"]), chosen["label"])
