"""Answering an offer on its site: 承認 (approve) / 辞退 (decline) on OfferBox.

The page asks for it once the user confirmed; it is queued in the outbox (kind 'approve' / 'decline', subject = the 辞退理由
value, body = the 辞退理由詳細) and done in the background by Chrome (sync/offer_action.py), like a reply. Like a reply it is
never repeated by itself: one that could not be confirmed is marked failed, since it may have gone through.
"""
import json
import sqlite3
import threading

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from .database import add_coded_event, get_db, now_iso
from .outbox import Busy, dispatch_due, get_offer_row, outbox_dict, run_chrome
from .sync import JOBS
from .sync.base import RUNNING, claim_profile, release_profile
from .sync.offer_action import DECLINE_REASONS

router = APIRouter(prefix="/api")

ACTION_MODULE = "app.sync.offer_action"
SITES = ("offerbox",)  # sites whose offers can be answered from here
WAITING_LABELS = ("承認待ち", "再オファー", "保留")  # external_status of an offer that waits for an answer
NEW_STATE = {  # action -> (external_status the site shows afterwards, status here)
    "approve": ("承認済み", "interviewing"),
    "decline": ("辞退", "declined"),
}
OPEN_BEFORE_APPROVE = ("new", "reviewing")  # an approved offer moves on to 选考中 only from these


class SiteActionIn(BaseModel):
    action: Literal["approve", "decline"]
    reason: str = Field("", max_length=10)  # decline: a key of DECLINE_REASONS
    detail: str = Field("", max_length=2000)  # decline: 辞退理由詳細, shown to the company


def waiting(offer) -> bool:
    return any(k in (offer["external_status"] or "") for k in WAITING_LABELS)


def check_site(offer) -> str:
    source = offer["external_source"]
    if source not in SITES or not offer["external_id"]:
        raise HTTPException(400, detail={"code": "offer_action.unsupported"})
    return source


def latest(db: sqlite3.Connection, offer_id: int):
    row = db.execute(
        f"SELECT * FROM outbox WHERE offer_id = ? AND kind IN ({','.join('?' * len(NEW_STATE))}) ORDER BY id DESC LIMIT 1",
        (offer_id, *NEW_STATE)).fetchone()
    return outbox_dict(row) if row else None


@router.get("/offers/{offer_id}/site-action")
def get_site_action(offer_id: int, db: sqlite3.Connection = Depends(get_db)):
    """What the page needs for the 承認 / 辞退 card: whether the offer can be answered, the reasons, the last action."""
    offer = get_offer_row(db, offer_id)
    supported = offer["external_source"] in SITES and bool(offer["external_id"])
    return {
        "supported": supported,
        "waiting": supported and waiting(offer),
        "site": JOBS[offer["external_source"]].label if supported else "",
        "reasons": [{"value": k, "label": v} for k, v in DECLINE_REASONS.items()],
        "last": latest(db, offer_id),
    }


@router.post("/offers/{offer_id}/site-action", status_code=201)
def create_site_action(offer_id: int, payload: SiteActionIn, db: sqlite3.Connection = Depends(get_db)):
    offer = get_offer_row(db, offer_id)
    check_site(offer)
    if not waiting(offer):
        raise HTTPException(409, detail={"code": "offer_action.not_waiting_here"})
    if payload.action == "decline" and payload.reason not in DECLINE_REASONS:
        raise HTTPException(422, detail={"code": "offer_action.bad_reason"})
    last = latest(db, offer_id)
    if last and last["status"] in ("pending", "sending"):
        raise HTTPException(409, detail={"code": "offer_action.in_progress"})
    reason = payload.reason if payload.action == "decline" else ""
    detail = payload.detail.strip() if payload.action == "decline" else ""
    now = now_iso()
    outbox_id = db.execute(
        "INSERT INTO outbox (offer_id, kind, subject, body, send_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (offer_id, payload.action, reason, detail, now, now)).lastrowid
    db.commit()
    threading.Thread(target=dispatch_due, daemon=True).start()
    return outbox_dict(db.execute("SELECT * FROM outbox WHERE id = ?", (outbox_id,)).fetchone())


def deliver_site_action(db: sqlite3.Connection, row) -> None:
    """Called by outbox.deliver: runs Chrome, then writes the offer's new state. Raises SendError / Busy like a reply."""
    offer = get_offer_row(db, row["offer_id"])
    source = check_site(offer)
    if JOBS[source].snapshot()["state"] in RUNNING or not claim_profile(source):
        raise Busy
    job = {"source": source, "external_id": str(offer["external_id"]), "action": row["kind"],
           "reason": row["subject"], "detail": row["body"]}
    try:
        run_chrome(db, source, ACTION_MODULE, f"{source}_action.log", {"OFFER_ACTION": json.dumps(job, ensure_ascii=False)})
    finally:
        release_profile(source)

    external, status = NEW_STATE[row["kind"]]
    if row["kind"] == "approve" and offer["status"] not in OPEN_BEFORE_APPROVE:
        status = offer["status"]
    now = now_iso()
    db.execute("UPDATE offers SET external_status = ?, status = ?, updated_at = ? WHERE id = ?", (external, status, now, offer["id"]))
    params = {"site": JOBS[source].label}
    if row["kind"] == "decline":
        params["reason"] = DECLINE_REASONS.get(row["subject"], "")
    add_coded_event(db, offer["id"], "status", f"events.offer_{row['kind']}d", now, params, note=row["body"][:300])
    if status != offer["status"]:
        add_coded_event(db, offer["id"], "status", "events.status_changed", now, {"from": offer["status"], "to": status})
