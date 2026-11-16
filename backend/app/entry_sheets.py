import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response

from .database import get_db, now_iso
from .es_standard import (
    CARD_FIELDS, CARD_SECTION, DEFAULT_EDUCATION, DEFAULT_PR_CARDS, LEGACY_CARDS, PR_SECTION, RETIRED_KEYS, STANDARD_QUESTIONS,
)
from .schemas import EntrySheetIn, EsAnswerIn, EsCardIn, EsCardOrder, EsVersionIn, EsVersionPatch

router = APIRouter(prefix="/api/entry-sheets")

SHEET_FIELDS = {"title"}
# the built-in "学歴" section heading: the 学歴 cards are listed right after it
EDUCATION_HEADING = next(q["std"] for q in STANDARD_QUESTIONS if q["kind"] == "section" and q["question"] == "学歴")
# ... and the other cards come right after the 自己PR・志望動機 heading
PR_HEADING = next(q["std"] for q in STANDARD_QUESTIONS if q["kind"] == "section" and q["question"] == PR_SECTION)
VERSION_SELECT = (
    "SELECT v.*, o.company AS offer_company, o.position AS offer_position"
    " FROM es_versions v LEFT JOIN offers o ON o.id = v.offer_id"
)


def get_sheet(db: sqlite3.Connection, sheet_id: int) -> dict:
    row = db.execute("SELECT * FROM entry_sheets WHERE id = ?", (sheet_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.es_sheet_not_found"})
    return dict(row)


def get_version(db: sqlite3.Connection, sheet_id: int, version_id: int) -> dict:
    row = db.execute(f"{VERSION_SELECT} WHERE v.id = ? AND v.sheet_id = ?", (version_id, sheet_id)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.version_not_found"})
    return dict(row)


def check_offer(db: sqlite3.Connection, offer_id: int | None) -> None:
    if offer_id is not None and db.execute("SELECT 1 FROM offers WHERE id = ?", (offer_id,)).fetchone() is None:
        raise HTTPException(422, detail={"code": "errors.offer_link_not_found"})


def version_detail(db: sqlite3.Connection, sheet_id: int, version_id: int) -> dict:
    version = get_version(db, sheet_id, version_id)
    version["answers"] = [
        {"question_id": r["question_id"], "text": r["text"], "saved_at": r["updated_at"]}
        for r in db.execute("SELECT question_id, text, updated_at FROM es_answers WHERE version_id = ?", (version_id,))
    ]
    version["snapshot_count"] = db.execute(
        "SELECT COUNT(*) FROM es_snapshots WHERE version_id = ?", (version_id,)
    ).fetchone()[0]
    return version


def question_list(db: sqlite3.Connection, sheet_id: int) -> list[dict]:
    """All questions of a sheet in display order. The fields of the cards follow their anchor question (学歴 cards the
    学歴 heading, 自己PR cards the 自己PR・志望動機 heading), cards in their own order, so reordering cards never touches
    the positions of the other questions."""
    rows = [
        {**dict(r), "options": json.loads(r["options"]), "builtin": bool(r["std"]), "card_id": None, "card_kind": None}
        for r in db.execute(
            'SELECT id, kind, grp AS "group", question, options, std FROM es_questions'
            " WHERE sheet_id = ? AND card_id IS NULL ORDER BY position, id",
            (sheet_id,),
        )
    ]
    anchors = {"学歴": EDUCATION_HEADING, PR_SECTION: PR_HEADING}
    cards: dict[str, list[dict]] = {section: [] for section in anchors}
    for card in db.execute("SELECT id, name, kind FROM es_cards WHERE sheet_id = ? ORDER BY position, id", (sheet_id,)).fetchall():
        for r in db.execute(
            "SELECT id, kind, question, options FROM es_questions WHERE card_id = ? ORDER BY position, id", (card["id"],)
        ):
            cards[CARD_SECTION[card["kind"]]].append({
                "id": r["id"], "kind": r["kind"], "group": card["name"], "question": r["question"],
                "options": json.loads(r["options"]), "builtin": False, "card_id": card["id"], "card_kind": card["kind"],
                "std": "",
            })
    # insert behind the later anchor first so the earlier index stays valid; a missing anchor means "at the end"
    spots = sorted(
        ((next((i for i, q in enumerate(rows) if q["std"] == key), len(rows) - 1) + 1, section) for section, key in anchors.items()),
        reverse=True,
    )
    for at, section in spots:
        rows[at:at] = cards[section]
    for q in rows:
        del q["std"]
    return rows


def sheet_detail(db: sqlite3.Connection, sheet_id: int) -> dict:
    sheet = get_sheet(db, sheet_id)
    sheet["questions"] = question_list(db, sheet_id)
    sheet["versions"] = [
        version_detail(db, sheet_id, r["id"])
        for r in db.execute("SELECT id FROM es_versions WHERE sheet_id = ? ORDER BY id", (sheet_id,))
    ]
    return sheet


def add_card(db: sqlite3.Connection, sheet_id: int, name: str, kind: str, fields: list[tuple[str, str]], position: int) -> None:
    card_id = db.execute(
        "INSERT INTO es_cards (sheet_id, name, position, kind) VALUES (?, ?, ?, ?)", (sheet_id, name, position, kind)
    ).lastrowid
    db.executemany(
        "INSERT INTO es_questions (sheet_id, position, kind, grp, question, card_id) VALUES (?, ?, ?, ?, ?, ?)",
        [(sheet_id, pos, field_kind, name, label, card_id) for pos, (label, field_kind) in enumerate(fields)],
    )


def seed_cards(db: sqlite3.Connection, sheet_id: int) -> None:
    """What a new sheet starts with: the 学歴 cards and the 自己PR・志望動機 cards. Never put back once deleted."""
    position = 0
    for name, fields in DEFAULT_EDUCATION:
        add_card(db, sheet_id, name, "education", [(field, "text") for field in fields], position)
        position += 1
    for kind, name in DEFAULT_PR_CARDS:
        add_card(db, sheet_id, name, kind, CARD_FIELDS[kind], position)
        position += 1


def migrate_cards(db: sqlite3.Connection, sheet_id: int) -> None:
    """Earlier releases kept 小学校〜博士, 自己PR, 研究テーマ・概要, 志望動機 and the programming-language question as
    locked built-in questions. Turn them into cards (the answers stay attached to the same question rows), which makes
    them editable and stops ensure_standard from putting them back."""
    for kind, legacy_keys, label in LEGACY_CARDS:
        marks = ",".join("?" * len(legacy_keys))
        rows = db.execute(
            f"SELECT id, grp, question FROM es_questions WHERE sheet_id = ? AND card_id IS NULL AND std IN ({marks})"
            " ORDER BY position, id",
            (sheet_id, *legacy_keys),
        ).fetchall()
        if not rows:
            continue
        cards: dict[str, list[tuple[int, str]]] = {}  # card name -> [(question id, field label)]
        for r in rows:  # a grouped row keeps its label; a bare question becomes the card's name
            cards.setdefault(r["grp"] or r["question"], []).append((r["id"], label or r["question"]))
        if kind == "pr":  # the old built-in 自己PR was the first one: it goes ahead of the cards the user added
            same_section = [k for k, section in CARD_SECTION.items() if section == CARD_SECTION[kind]]
            start = db.execute(
                f"SELECT COALESCE(MIN(position), 0) FROM es_cards WHERE sheet_id = ? AND kind IN ({','.join('?' * len(same_section))})",
                (sheet_id, *same_section),
            ).fetchone()[0] - len(cards)
        else:
            start = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM es_cards WHERE sheet_id = ?", (sheet_id,)).fetchone()[0]
        for i, (name, fields) in enumerate(cards.items()):
            card_id = db.execute(
                "INSERT INTO es_cards (sheet_id, name, position, kind) VALUES (?, ?, ?, ?)", (sheet_id, name, start + i, kind)
            ).lastrowid
            for pos, (question_id, field_label) in enumerate(fields):
                db.execute(
                    "UPDATE es_questions SET card_id = ?, std = '', position = ?, grp = ?, question = ? WHERE id = ?",
                    (card_id, pos, name, field_label, question_id),
                )


def ensure_standard(db: sqlite3.Connection, sheet_id: int) -> None:
    """Give the sheet every built-in question it is missing, placed ahead of the custom ones.

    A custom question that already matches a built-in one (same group, wording and kind) is adopted, so its
    answers are kept. Built-in rows are reset to their canonical wording.
    """
    rows = db.execute(
        "SELECT id, std, grp, question, kind FROM es_questions WHERE sheet_id = ? AND card_id IS NULL", (sheet_id,)
    ).fetchall()
    by_key = {r["std"]: r["id"] for r in rows if r["std"]}
    plain = {(r["grp"], r["question"], r["kind"]): r["id"] for r in rows if not r["std"]}
    for i, q in enumerate(STANDARD_QUESTIONS):
        position = i - len(STANDARD_QUESTIONS)  # negative: sorts before custom questions, which start at 0
        canon = (position, q["kind"], q["group"], q["question"], json.dumps(q["options"], ensure_ascii=False), q["std"])
        question_id = by_key.get(q["std"]) or plain.get((q["group"], q["question"], q["kind"]))
        if question_id is None:
            db.execute(
                "INSERT INTO es_questions (sheet_id, position, kind, grp, question, options, std)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (sheet_id, *canon),
            )
        else:
            db.execute(
                "UPDATE es_questions SET position = ?, kind = ?, grp = ?, question = ?, options = ?, std = ? WHERE id = ?",
                (*canon, question_id),
            )


def ensure_all_standard(db: sqlite3.Connection) -> None:
    db.execute(f"DELETE FROM es_questions WHERE std IN ({','.join('?' * len(RETIRED_KEYS))})", tuple(RETIRED_KEYS))
    for r in db.execute("SELECT id FROM entry_sheets").fetchall():
        migrate_cards(db, r["id"])
        ensure_standard(db, r["id"])
    db.commit()


def sync_questions(db: sqlite3.Connection, sheet_id: int, questions) -> None:
    """Custom questions keep their id (and so their saved answers); ones missing from the list are deleted.
    Built-in questions are never deleted or reworded, whatever the list says about them."""
    rows = {
        r["id"]: r["std"]
        for r in db.execute("SELECT id, std FROM es_questions WHERE sheet_id = ? AND card_id IS NULL", (sheet_id,))
    }
    card_fields = {r["id"] for r in db.execute("SELECT id FROM es_questions WHERE sheet_id = ? AND card_id IS NOT NULL", (sheet_id,))}
    custom = [q for q in questions if not rows.get(q.id) and q.id not in card_fields]  # 学歴 card fields are managed by /cards
    kept = {q.id for q in custom}
    for question_id, std in rows.items():
        if not std and question_id not in kept:
            db.execute("DELETE FROM es_questions WHERE id = ?", (question_id,))
    for pos, q in enumerate(custom):
        values = (pos, q.kind, q.group, q.question, json.dumps(q.options, ensure_ascii=False))
        if q.id in rows:
            db.execute(
                "UPDATE es_questions SET position = ?, kind = ?, grp = ?, question = ?, options = ?"
                " WHERE id = ?",
                (*values, q.id),
            )
        else:
            db.execute(
                "INSERT INTO es_questions (sheet_id, position, kind, grp, question, options)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (sheet_id, *values),
            )
    ensure_standard(db, sheet_id)


# ---------- sheets ----------

@router.get("")
def list_sheets(db: sqlite3.Connection = Depends(get_db)):
    sheets = [
        dict(r)
        for r in db.execute(
            "SELECT s.*, (SELECT COUNT(*) FROM es_questions q WHERE q.sheet_id = s.id) AS question_count"
            " FROM entry_sheets s ORDER BY s.updated_at DESC, s.id DESC"
        )
    ]
    for s in sheets:
        s["versions"] = [dict(r) for r in db.execute(f"{VERSION_SELECT} WHERE v.sheet_id = ? ORDER BY v.id", (s["id"],))]
    return sheets


@router.get("/{sheet_id}")
def read_sheet(sheet_id: int, db: sqlite3.Connection = Depends(get_db)):
    return sheet_detail(db, sheet_id)


@router.post("", status_code=201)
def create_sheet(payload: EntrySheetIn, db: sqlite3.Connection = Depends(get_db)):
    values = payload.model_dump(include=SHEET_FIELDS)
    now = now_iso()
    sheet_id = db.execute(
        f"INSERT INTO entry_sheets ({', '.join(values)}, created_at, updated_at)"
        f" VALUES ({', '.join('?' * len(values))}, ?, ?)",
        [*values.values(), now, now],
    ).lastrowid
    sync_questions(db, sheet_id, payload.questions)
    seed_cards(db, sheet_id)
    db.commit()
    return sheet_detail(db, sheet_id)


@router.put("/{sheet_id}")
def update_sheet(sheet_id: int, payload: EntrySheetIn, db: sqlite3.Connection = Depends(get_db)):
    get_sheet(db, sheet_id)
    values = payload.model_dump(include=SHEET_FIELDS)
    assignments = ", ".join(f"{k} = ?" for k in values)
    db.execute(f"UPDATE entry_sheets SET {assignments}, updated_at = ? WHERE id = ?", [*values.values(), now_iso(), sheet_id])
    sync_questions(db, sheet_id, payload.questions)
    db.commit()
    return sheet_detail(db, sheet_id)


@router.delete("/{sheet_id}", status_code=204)
def delete_sheet(sheet_id: int, db: sqlite3.Connection = Depends(get_db)):
    get_sheet(db, sheet_id)
    db.execute("DELETE FROM entry_sheets WHERE id = ?", (sheet_id,))
    db.commit()
    return Response(status_code=204)


# ---------- cards: 学歴 entries and the 自己PR・志望動機 modules ----------

def get_card(db: sqlite3.Connection, sheet_id: int, card_id: int) -> dict:
    row = db.execute("SELECT * FROM es_cards WHERE id = ? AND sheet_id = ?", (card_id, sheet_id)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.es_card_not_found"})
    return dict(row)


def card_name(payload: EsCardIn) -> str:
    name = payload.name.strip()
    if not name:
        raise HTTPException(422, detail={"code": "errors.es_card_name_required"})
    return name


@router.post("/{sheet_id}/cards", status_code=201)
def create_card(sheet_id: int, payload: EsCardIn, db: sqlite3.Connection = Depends(get_db)):
    get_sheet(db, sheet_id)
    name = card_name(payload)
    position = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM es_cards WHERE sheet_id = ?", (sheet_id,)).fetchone()[0]
    add_card(db, sheet_id, name, payload.kind, CARD_FIELDS[payload.kind], position)
    db.commit()
    return {"questions": question_list(db, sheet_id)}


@router.put("/{sheet_id}/cards/order")
def order_cards(sheet_id: int, payload: EsCardOrder, db: sqlite3.Connection = Depends(get_db)):
    """Unknown ids are ignored and cards missing from the list keep their relative order at the end."""
    get_sheet(db, sheet_id)
    current = [r["id"] for r in db.execute("SELECT id FROM es_cards WHERE sheet_id = ? ORDER BY position, id", (sheet_id,))]
    order = [i for i in dict.fromkeys(payload.ids) if i in current] + [i for i in current if i not in payload.ids]
    db.executemany("UPDATE es_cards SET position = ? WHERE id = ?", [(pos, card_id) for pos, card_id in enumerate(order)])
    db.commit()
    return {"questions": question_list(db, sheet_id)}


@router.patch("/{sheet_id}/cards/{card_id}")
def rename_card(sheet_id: int, card_id: int, payload: EsCardIn, db: sqlite3.Connection = Depends(get_db)):
    get_card(db, sheet_id, card_id)
    db.execute("UPDATE es_cards SET name = ? WHERE id = ?", (card_name(payload), card_id))
    db.commit()
    return {"questions": question_list(db, sheet_id)}


@router.delete("/{sheet_id}/cards/{card_id}")
def delete_card(sheet_id: int, card_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Deletes the card with its fields and every version's answers to them."""
    get_card(db, sheet_id, card_id)
    db.execute("DELETE FROM es_cards WHERE id = ?", (card_id,))
    db.commit()
    return {"questions": question_list(db, sheet_id)}


# ---------- versions ----------

@router.post("/{sheet_id}/versions", status_code=201)
def create_version(sheet_id: int, payload: EsVersionIn, db: sqlite3.Connection = Depends(get_db)):
    get_sheet(db, sheet_id)
    check_offer(db, payload.offer_id)
    if payload.copy_from is not None:
        get_version(db, sheet_id, payload.copy_from)
    values = payload.model_dump(mode="json", exclude={"copy_from"})
    now = now_iso()
    version_id = db.execute(
        f"INSERT INTO es_versions (sheet_id, {', '.join(values)}, created_at, updated_at)"
        f" VALUES (?, {', '.join('?' * len(values))}, ?, ?)",
        [sheet_id, *values.values(), now, now],
    ).lastrowid
    if payload.copy_from is not None:  # the copy starts with the source's current text
        db.execute(
            "INSERT INTO es_answers (version_id, question_id, text, updated_at)"
            " SELECT ?, question_id, text, ? FROM es_answers WHERE version_id = ? AND text != ''",
            (version_id, now, payload.copy_from),
        )
    db.commit()
    return version_detail(db, sheet_id, version_id)


@router.patch("/{sheet_id}/versions/{version_id}")
def update_version(sheet_id: int, version_id: int, payload: EsVersionPatch, db: sqlite3.Connection = Depends(get_db)):
    get_version(db, sheet_id, version_id)
    changes = payload.model_dump(mode="json", exclude_unset=True)
    for key in ("name", "status"):  # NOT NULL columns: an explicit null means "leave as is"
        if key in changes and changes[key] is None:
            del changes[key]
    check_offer(db, changes.get("offer_id"))
    if changes:
        changes["updated_at"] = now_iso()
        assignments = ", ".join(f"{k} = ?" for k in changes)
        db.execute(f"UPDATE es_versions SET {assignments} WHERE id = ?", [*changes.values(), version_id])
        db.commit()
    return version_detail(db, sheet_id, version_id)


@router.delete("/{sheet_id}/versions/{version_id}", status_code=204)
def delete_version(sheet_id: int, version_id: int, db: sqlite3.Connection = Depends(get_db)):
    get_version(db, sheet_id, version_id)
    db.execute("DELETE FROM es_versions WHERE id = ?", (version_id,))
    db.commit()
    return Response(status_code=204)


# ---------- answers: saved automatically, one current text per box ----------

@router.put("/{sheet_id}/versions/{version_id}/answers/{question_id}")
def save_answer(
    sheet_id: int, version_id: int, question_id: int, payload: EsAnswerIn, db: sqlite3.Connection = Depends(get_db)
):
    get_version(db, sheet_id, version_id)
    question = db.execute(
        "SELECT kind FROM es_questions WHERE id = ? AND sheet_id = ?", (question_id, sheet_id)
    ).fetchone()
    if question is None:
        raise HTTPException(404, detail={"code": "errors.question_not_found"})
    if question["kind"] == "section":
        raise HTTPException(422, detail={"code": "errors.section_no_answer"})
    now = now_iso()
    db.execute(
        "INSERT INTO es_answers (version_id, question_id, text, updated_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT(version_id, question_id) DO UPDATE SET text = excluded.text, updated_at = excluded.updated_at",
        (version_id, question_id, payload.text, now),
    )
    db.execute("UPDATE es_versions SET updated_at = ? WHERE id = ?", (now, version_id))
    db.execute("UPDATE entry_sheets SET updated_at = ? WHERE id = ?", (now, sheet_id))
    db.commit()
    return {"question_id": question_id, "text": payload.text, "saved_at": now}


# ---------- snapshots: each 保存全部修改 stores a timestamped copy of one version ----------

def current_answers(db: sqlite3.Connection, version_id: int) -> dict[str, str]:
    return {
        str(r["question_id"]): r["text"]
        for r in db.execute("SELECT question_id, text FROM es_answers WHERE version_id = ? AND text != ''", (version_id,))
    }


def add_snapshot(db: sqlite3.Connection, version_id: int, note: str = "") -> dict | None:
    """Store the current answers; None when they equal the newest snapshot (or both are empty)."""
    data = current_answers(db, version_id)
    last = db.execute("SELECT data FROM es_snapshots WHERE version_id = ? ORDER BY id DESC LIMIT 1", (version_id,)).fetchone()
    if data == (json.loads(last["data"]) if last else {}):
        return None
    now = now_iso()
    snapshot_id = db.execute(
        "INSERT INTO es_snapshots (version_id, note, data, created_at) VALUES (?, ?, ?, ?)",
        (version_id, note, json.dumps(data, ensure_ascii=False), now),
    ).lastrowid
    return {"id": snapshot_id, "note": note, "created_at": now, "filled": len(data)}


def get_snapshot(db: sqlite3.Connection, version_id: int, snapshot_id: int) -> dict:
    row = db.execute("SELECT * FROM es_snapshots WHERE id = ? AND version_id = ?", (snapshot_id, version_id)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.snapshot_not_found"})
    return dict(row)


@router.post("/{sheet_id}/versions/{version_id}/snapshots", status_code=201)
def create_snapshot(sheet_id: int, version_id: int, db: sqlite3.Connection = Depends(get_db)):
    get_version(db, sheet_id, version_id)
    snapshot = add_snapshot(db, version_id)
    if snapshot is None:
        raise HTTPException(422, detail={"code": "errors.snapshot_unchanged"})
    db.commit()
    return snapshot


@router.get("/{sheet_id}/versions/{version_id}/snapshots")
def list_snapshots(sheet_id: int, version_id: int, db: sqlite3.Connection = Depends(get_db)):
    get_version(db, sheet_id, version_id)
    return [
        dict(r)
        for r in db.execute(
            "SELECT id, note, created_at, (SELECT COUNT(*) FROM json_each(data)) AS filled"
            " FROM es_snapshots WHERE version_id = ? ORDER BY id DESC",
            (version_id,),
        )
    ]


@router.get("/{sheet_id}/versions/{version_id}/snapshots/{snapshot_id}")
def read_snapshot(sheet_id: int, version_id: int, snapshot_id: int, db: sqlite3.Connection = Depends(get_db)):
    get_version(db, sheet_id, version_id)
    snap = get_snapshot(db, version_id, snapshot_id)
    return {"id": snap["id"], "note": snap["note"], "created_at": snap["created_at"], "answers": json.loads(snap["data"])}


@router.post("/{sheet_id}/versions/{version_id}/snapshots/{snapshot_id}/restore")
def restore_snapshot(sheet_id: int, version_id: int, snapshot_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Put a snapshot's answers back as the current ones; whatever is there now is backed up as a snapshot first."""
    get_version(db, sheet_id, version_id)
    data = json.loads(get_snapshot(db, version_id, snapshot_id)["data"])
    if current_answers(db, version_id) != data:
        add_snapshot(db, version_id, "events.snapshot_before_restore")  # note is a code, translated in messages/backend/events.js
    valid = {
        r["id"] for r in db.execute("SELECT id FROM es_questions WHERE sheet_id = ? AND kind != 'section'", (sheet_id,))
    }
    now = now_iso()
    db.execute("DELETE FROM es_answers WHERE version_id = ?", (version_id,))
    db.executemany(
        "INSERT INTO es_answers (version_id, question_id, text, updated_at) VALUES (?, ?, ?, ?)",
        [(version_id, int(qid), text, now) for qid, text in data.items() if int(qid) in valid],
    )
    db.execute("UPDATE es_versions SET updated_at = ? WHERE id = ?", (now, version_id))
    db.commit()
    return version_detail(db, sheet_id, version_id)


@router.delete("/{sheet_id}/versions/{version_id}/snapshots/{snapshot_id}", status_code=204)
def delete_snapshot(sheet_id: int, version_id: int, snapshot_id: int, db: sqlite3.Connection = Depends(get_db)):
    get_version(db, sheet_id, version_id)
    get_snapshot(db, version_id, snapshot_id)
    db.execute("DELETE FROM es_snapshots WHERE id = ?", (snapshot_id,))
    db.commit()
    return Response(status_code=204)
