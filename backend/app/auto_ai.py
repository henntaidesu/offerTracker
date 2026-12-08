"""自动 AI 分析 / 自动背调 (settings page): looked at on every tick of the sync scheduler, so they work with the page closed.

自动 AI 分析: as soon as a company has messages or mails the analysis has not read (new mail fetched, a site synced), the
analysis of every company (analyze_all) starts. What a run was started for is not started for again on the next ticks: a company
whose analysis failed (no AI set up, …) is tried again only once something new comes in, or after a restart.
自动背调: an offer added after the switch was turned on is queued for research (batch_research) once, unless its company has a
report already. The offers that were there before are left alone (the batch research button is for them).
"""
import json
import sqlite3
import traceback

from .analyze import SOURCES, analyze_all, pending_offers
from .database import connect, get_settings, save_settings
from .research import batch_research
from .schemas import ACTIVE_STATUSES

LANG = "auto_lang"  # settings key: the language the settings were last saved in; what the automatic runs write in
RESEARCH_AFTER = "auto_research_after"  # settings key: the highest offer id when 自动背调 was looked at last; higher ids are new

_tried: set[tuple[str, int]] = set()  # (source, id) of the unread messages / mails an automatic analysis was started for


def stored(db: sqlite3.Connection, key: str):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None


def top_offer_id(db: sqlite3.Connection) -> int:
    return db.execute("SELECT MAX(id) FROM offers").fetchone()[0] or 0


def settings_saved(db: sqlite3.Connection, before: dict, lang: str) -> None:
    """PUT /api/settings: keeps the user's language; turning 自动背调 on makes every offer there now an old one."""
    save_settings(db, {LANG: lang})
    if get_settings(db)["auto_research"] and not before["auto_research"]:
        save_settings(db, {RESEARCH_AFTER: top_offer_id(db)})


def auto_analyze(db: sqlite3.Connection, lang: str) -> None:
    pending = {(s, i) for _, _, new in pending_offers(db) for s in SOURCES for i in new[s]}
    _tried.intersection_update(pending)  # what was read since is forgotten
    if pending - _tried and analyze_all.start(db, lang):  # False = a run is going on (started by hand): the next tick tries
        _tried.update(pending)


def auto_research(db: sqlite3.Connection, lang: str) -> None:
    after, top = stored(db, RESEARCH_AFTER), top_offer_id(db)
    if after is not None:
        marks = ",".join("?" * len(ACTIVE_STATUSES))
        rows = db.execute(f"SELECT * FROM offers WHERE id > ? AND status IN ({marks})"
                          " AND company NOT IN (SELECT company FROM company_reports) ORDER BY id", (after, *ACTIVE_STATUSES)).fetchall()
        if rows:  # an empty enqueue would wipe the state of the last run
            batch_research.enqueue([dict(r) for r in rows], lang)  # one per company; one queued already is not added again
    if after != top:
        save_settings(db, {RESEARCH_AFTER: top})
        db.commit()


def run_auto() -> None:
    db = connect()
    try:
        settings, lang = get_settings(db), stored(db, LANG) or "zh"
        for on, run in ((settings["auto_analyze"], auto_analyze), (settings["auto_research"], auto_research)):
            if on:
                try:
                    run(db, lang)
                except Exception:  # one of them failing must not stop the other
                    traceback.print_exc()
    finally:
        db.close()
