"""Answers an offer on OfferBox: 承認 (approve) or 辞退 (decline). Run as ``python -m app.sync.offer_action``.

What to do comes through OFFER_ACTION (JSON: source, external_id, action, reason, detail); the result is reported like a
scraper's (see browser.py). Fitted to the pages as they were on 2026-12-02:

- offer page  /v2/soffer/offerapprove/<id>: 「承認する」(#gtm_offer_approve_button_click) opens #modal-message-confirm, whose
  form posts to /v2/soffer/approve/<id> with OfferBox's fixed thank-you line (message_confirm) when its 承認する
  (#form_approve) is pressed.
- decline page /v2/soffer/decline/<id>: #decline-form with the reason radios (REASON, required) and declined_description;
  the 辞退する button opens #declineModal, whose OK (#decline-submit-button) submits the form.

An offer that is not waiting for an answer any more has no such buttons (the decline page sends back to the list): the run
stops without doing anything. Whenever the page does not look as expected nothing is pressed, and a screenshot is kept
next to the database (offerbox_action_failed.png).
"""
import json
import os

from playwright.sync_api import Page

from ..database import DATA_DIR
from . import offerbox
from .browser import SyncError, main

APPROVE_PAGE = f"{offerbox.BASE}/v2/soffer/offerapprove/{{id}}"
DECLINE_PAGE = f"{offerbox.BASE}/v2/soffer/decline/{{id}}"
# 辞退理由 of the decline form: REASON value -> label (as OfferBox shows it)
DECLINE_REASONS = {
    "3": "志望業界ではない",
    "6": "志望職種ではない",
    "7": "志望勤務地ではない",
    "14": "企業規模や上場区分が希望と合わない",
    "15": "企業理念や社風に魅力を感じない",
    "16": "希望する待遇ではない（給与・休日・就業時間）",
    "17": "オファーされた理由が分からない",
    "18": "企業や業務内容の情報が不十分で分からない",
    "19": "選考を受けたことがある・他サイトで受けている",
    "20": "提示された日程が合わない",
    "21": "就活終了予定",
    "9": "その他",
}
WAIT_PAGE = 10  # seconds the page gets to draw its buttons / dialog
WAIT_POST = 30_000  # ms the site gets to answer the form


def visible(page: Page, selector: str, seconds: int = WAIT_PAGE):
    """The element once it is visible, None when it does not show up."""
    loc = page.locator(selector).first
    try:
        loc.wait_for(state="visible", timeout=seconds * 1000)
        return loc
    except Exception:  # not there (offer already answered, page changed …)
        return None


def submit(page: Page, button, path: str, offer_id: str) -> None:
    """Presses the button that submits the form and checks the site took it (the form posts to ``path``)."""
    try:
        with page.expect_response(lambda r: r.request.method == "POST" and path in r.url, timeout=WAIT_POST) as info:
            button.click()
        status = info.value.status
    except Exception as e:  # no answer to the post: it may or may not have gone through
        raise SyncError("offer_action.unconfirmed", site="OfferBox") from e
    if status >= 400:
        raise SyncError("offer_action.rejected", site="OfferBox", status=status)
    page.wait_for_load_state("load", timeout=45000)
    # the offer page without its 承認 / 辞退 buttons = answered
    page.goto(APPROVE_PAGE.format(id=offer_id), wait_until="load", timeout=45000)
    if visible(page, "#gtm_offer_approve_button_click", 3):
        raise SyncError("offer_action.unconfirmed", site="OfferBox")


def approve(page: Page, offer_id: str) -> None:
    page.goto(APPROVE_PAGE.format(id=offer_id), wait_until="load", timeout=45000)
    opener = visible(page, "#gtm_offer_approve_button_click")
    if opener is None:
        raise SyncError("offer_action.not_waiting", site="OfferBox")
    opener.click()
    button = visible(page, "#modal-message-confirm #form_approve")
    if button is None:
        raise SyncError("offer_action.form_not_found", site="OfferBox")
    submit(page, button, f"/soffer/approve/{offer_id}", offer_id)


def decline(page: Page, offer_id: str, reason: str, detail: str) -> None:
    if reason not in DECLINE_REASONS:
        raise SyncError("offer_action.bad_reason")
    page.goto(DECLINE_PAGE.format(id=offer_id), wait_until="load", timeout=45000)
    if f"/soffer/decline/{offer_id}" not in page.url:  # sent back to the list: nothing to decline
        raise SyncError("offer_action.not_waiting", site="OfferBox")
    form = visible(page, "#decline-form")
    radio = page.locator(f"#decline-form input[name=REASON][value='{reason}']")
    if form is None or radio.count() != 1:
        raise SyncError("offer_action.form_not_found", site="OfferBox")
    # the real input is hidden behind a styled icon: click its label, as a person would
    radio.locator("xpath=ancestor::label[1]").click()
    if not radio.is_checked():
        radio.evaluate("e => { e.checked = true; e.dispatchEvent(new Event('change', {bubbles: true})) }")
    if not radio.is_checked():
        raise SyncError("offer_action.form_not_found", site="OfferBox")
    if detail:
        box = page.locator("#decline-form textarea[name=declined_description]")
        if box.count() != 1:
            raise SyncError("offer_action.form_not_found", site="OfferBox")
        box.fill(detail)
    opener = visible(page, "button[data-target='#declineModal']")
    if opener is None:
        raise SyncError("offer_action.form_not_found", site="OfferBox")
    opener.click()
    ok = visible(page, "#declineModal #decline-submit-button")
    if ok is None:
        raise SyncError("offer_action.form_not_found", site="OfferBox")
    submit(page, ok, f"/soffer/decline/{offer_id}", offer_id)


def reader(job: dict):
    def read(page: Page) -> list[dict]:
        offer_id = str(job["external_id"])
        try:
            if job["action"] == "approve":
                approve(page, offer_id)
            else:
                decline(page, offer_id, str(job.get("reason") or ""), (job.get("detail") or "").strip())
        except Exception:
            try:
                page.screenshot(path=str(DATA_DIR / "offerbox_action_failed.png"), full_page=True)
            except Exception:  # the page is gone too
                pass
            raise
        return [{"done": True}]

    return read


if __name__ == "__main__":
    main("offerbox_profile", f"{offerbox.BASE}/v2/sindex", offerbox.BASE, offerbox.LOGIN_MARKERS,
         reader(json.loads(os.environ["OFFER_ACTION"])), "OfferBox")
