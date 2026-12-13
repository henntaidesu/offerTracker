import json
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response

from .database import get_db, now_iso
from .es_standard import (
    CARD_FIELDS, CARD_SECTION, DEFAULT_EDUCATION, DEFAULT_PR_CARDS, LEGACY_CARDS, PR_SECTION, RETIRED_KEYS, STANDARD_QUESTIONS,
)
from .schemas import EntrySheetIn, EsAnswerIn, EsCardIn, EsCardOrder, EsFieldIn, EsGenerateIn, EsVersionIn, EsVersionPatch

router = APIRouter(prefix="/api/entry-sheets")

SHEET_FIELDS = {"title"}
# the built-in "学歴" section heading: the 学歴 cards are listed right after it
EDUCATION_HEADING = next(q["std"] for q in STANDARD_QUESTIONS if q["kind"] == "section" and q["question"] == "学歴")
# ... and the other cards come right after the その他の内容 heading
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
    学歴 heading, the other cards the その他の内容 heading), cards in their own order, so reordering cards never touches
    the positions of the other questions. A card of one version only carries card_version (its version's id); the page
    shows it with that version alone."""
    rows = [
        {**dict(r), "options": json.loads(r["options"]), "builtin": bool(r["std"]), "card_id": None, "card_kind": None,
         "card_version": None}
        for r in db.execute(
            'SELECT id, kind, grp AS "group", question, options, std FROM es_questions'
            " WHERE sheet_id = ? AND card_id IS NULL ORDER BY position, id",
            (sheet_id,),
        )
    ]
    anchors = {"学歴": EDUCATION_HEADING, PR_SECTION: PR_HEADING}
    cards: dict[str, list[dict]] = {section: [] for section in anchors}
    cards_sql = "SELECT id, name, kind, version_id FROM es_cards WHERE sheet_id = ? ORDER BY position, id"
    for card in db.execute(cards_sql, (sheet_id,)).fetchall():
        for r in db.execute(
            "SELECT id, kind, question, options FROM es_questions WHERE card_id = ? ORDER BY position, id", (card["id"],)
        ):
            cards[CARD_SECTION[card["kind"]]].append({
                "id": r["id"], "kind": r["kind"], "group": card["name"], "question": r["question"],
                "options": json.loads(r["options"]), "builtin": False, "card_id": card["id"], "card_kind": card["kind"],
                "card_version": card["version_id"], "std": "",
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


def add_card(
    db: sqlite3.Connection, sheet_id: int, name: str, kind: str, fields: list[tuple[str, str]], position: int,
    version_id: int | None = None,
) -> None:
    card_id = db.execute(
        "INSERT INTO es_cards (sheet_id, name, position, kind, version_id) VALUES (?, ?, ?, ?, ?)",
        (sheet_id, name, position, kind, version_id),
    ).lastrowid
    db.executemany(
        "INSERT INTO es_questions (sheet_id, position, kind, grp, question, card_id) VALUES (?, ?, ?, ?, ?, ?)",
        [(sheet_id, pos, field_kind, name, label, card_id) for pos, (label, field_kind) in enumerate(fields)],
    )


def seed_cards(db: sqlite3.Connection, sheet_id: int) -> None:
    """What a new sheet starts with: the 学歴 cards and the その他の内容 cards. Never put back once deleted."""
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


# ---------- cards: 学歴 entries and the その他の内容 modules ----------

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
    if payload.version_id is not None:
        get_version(db, sheet_id, payload.version_id)
    position = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM es_cards WHERE sheet_id = ?", (sheet_id,)).fetchone()[0]
    add_card(db, sheet_id, name, payload.kind, CARD_FIELDS[payload.kind], position, payload.version_id)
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


# ---------- the fields of a card: the points a company asks under one heading (志望動機書 -> 志望理由, 志望職種, ...) ----------

def get_field(db: sqlite3.Connection, card_id: int, question_id: int) -> None:
    if db.execute("SELECT 1 FROM es_questions WHERE id = ? AND card_id = ?", (question_id, card_id)).fetchone() is None:
        raise HTTPException(404, detail={"code": "errors.question_not_found"})


def field_label(payload: EsFieldIn) -> str:
    return payload.question.strip() or "本文"


@router.post("/{sheet_id}/cards/{card_id}/fields", status_code=201)
def create_field(sheet_id: int, card_id: int, payload: EsFieldIn, db: sqlite3.Connection = Depends(get_db)):
    card = get_card(db, sheet_id, card_id)
    position = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM es_questions WHERE card_id = ?", (card_id,)).fetchone()[0]
    db.execute(
        "INSERT INTO es_questions (sheet_id, position, kind, grp, question, card_id) VALUES (?, ?, 'textarea', ?, ?, ?)",
        (sheet_id, position, card["name"], field_label(payload), card_id),
    )
    db.commit()
    return {"questions": question_list(db, sheet_id)}


@router.patch("/{sheet_id}/cards/{card_id}/fields/{question_id}")
def rename_field(sheet_id: int, card_id: int, question_id: int, payload: EsFieldIn, db: sqlite3.Connection = Depends(get_db)):
    get_card(db, sheet_id, card_id)
    get_field(db, card_id, question_id)
    db.execute("UPDATE es_questions SET question = ? WHERE id = ?", (field_label(payload), question_id))
    db.commit()
    return {"questions": question_list(db, sheet_id)}


@router.delete("/{sheet_id}/cards/{card_id}/fields/{question_id}")
def delete_field(sheet_id: int, card_id: int, question_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Deletes one box with every version's answer to it. A card keeps at least one: delete the card instead."""
    get_card(db, sheet_id, card_id)
    get_field(db, card_id, question_id)
    if db.execute("SELECT COUNT(*) FROM es_questions WHERE card_id = ?", (card_id,)).fetchone()[0] <= 1:
        raise HTTPException(422, detail={"code": "errors.es_card_last_field"})
    db.execute("DELETE FROM es_questions WHERE id = ?", (question_id,))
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


# ---------- AI: one その他の内容 box written for the version's company and position ----------

GENERATE_PROMPT = """你在帮一名在日本求职的应届生，为公司「{company}」{position}写エントリーシート（ES）里的一栏：{label}。
要求：
- 用自然、规范的日语书面语写。文体跟随基础版（基础版用である調就用である調，用です・ます調就用です・ます調；没有基础版时用です・ます調）。
- 内容专门针对这家公司和这个职位：结合募集要项里的职务内容、求める人物像，以及背调里的事业、技术方向和强项，写出求职者的经历与能力怎样对应这份工作、入社后想做什么。点到具体的事业或职务，不要堆砌公司的宣传语。
- 只能使用求职者资料里已有的经历、技能和事实：可以取舍、重组、换角度强调，绝不能编造经历、数字、资格或奖项。资料不够的地方写得概括一些，不要虚构细节。
- {base_rule}
- 如果有「求职者的指导」，它优先于以上一般要求（但仍然不能编造经历）。
- 篇幅：{length}
- 不要写来源编号，不要用 markdown，不要加任何解释。
只输出一个 JSON 对象：{{"text": "这一栏的日语正文"}}"""
TITLE_LENGTH = "这是标题栏：一句简短的日语标题（30 字以内），概括这张卡片正文的主旨，最好让人一眼看出与这家公司的契合点。"
# basic info that says nothing about fit is left out of the prompt
PRIVATE_FIELDS = {"氏名", "携帯電話番号", "メールアドレス", "生年月日"}
FACT_KEYS = ("official_name", "summary", "business", "positives", "employment")


def _company_material(db: sqlite3.Connection, offer: dict) -> str:
    """The offer's 募集要項 and the useful part of its 公司背调 report, as prompt text."""
    from .research import POSTING_CHARS, POSTING_KEYS, _compact, _postings, load_report

    parts = []
    for i, p in enumerate(_postings(db, offer["id"]), 1):
        data = _compact({k: p["data"][k] for k in POSTING_KEYS if k in p["data"]})
        body = json.dumps(data, ensure_ascii=False)[:POSTING_CHARS] if data else p["summary"]
        parts.append(f"【募集要项 {i}】{p['title']}\n{body}")
    report = load_report(db, offer["company"]) or {}
    facts = {k: report[k] for k in FACT_KEYS if report.get(k)}
    if facts:
        text = re.sub(r"\s*\[\d+\]", "", json.dumps(facts, ensure_ascii=False, indent=1))
        parts.append(f"【公司背调】\n{text}")
    if offer.get("notes"):
        parts.append(f"【求职者对这家公司的备注】\n{offer['notes'][:3000]}")
    return "\n\n".join(parts)


def _profile(db: sqlite3.Connection, sheet_id: int, version_id: int, skip: int) -> str:
    """Everything the base version says about the user (but the box being written), as "[group] label: text" lines."""
    answers = {r["question_id"]: r["text"] for r in db.execute(
        "SELECT question_id, text FROM es_answers WHERE version_id = ? AND text != ''", (version_id,)
    )}
    lines = []
    for q in question_list(db, sheet_id):
        text = answers.get(q["id"], "").strip()
        if not text or q["id"] == skip or q["question"] in PRIVATE_FIELDS or q["card_version"] not in (None, version_id):
            continue
        lines.append(f"[{q['group']}] {q['question']}：{text}" if q["group"] else f"{q['question']}：{text}")
    return "\n".join(lines)


@router.post("/{sheet_id}/versions/{version_id}/answers/{question_id}/generate")
def generate_answer(
    sheet_id: int, version_id: int, question_id: int, payload: EsGenerateIn, db: sqlite3.Connection = Depends(get_db)
):
    """A text for one box of a その他の内容 card, written for the company (and position) the version is linked to,
    from the base version's answers, the offer's 募集要項 and its 公司背调. Nothing is saved: the page shows it to adopt."""
    from .media import es_notes
    from .research import ResearchError, _chat, model_name

    version = get_version(db, sheet_id, version_id)
    if version["offer_id"] is None:
        raise HTTPException(422, detail={"code": "errors.es_version_no_offer"})
    q = db.execute(
        "SELECT q.id, q.kind, q.question, q.card_id, c.name AS card_name, c.kind AS card_kind FROM es_questions q"
        " LEFT JOIN es_cards c ON c.id = q.card_id WHERE q.id = ? AND q.sheet_id = ?",
        (question_id, sheet_id),
    ).fetchone()
    if q is None:
        raise HTTPException(404, detail={"code": "errors.question_not_found"})
    if q["card_id"] is None or q["card_kind"] == "education" or q["kind"] not in ("text", "textarea"):
        raise HTTPException(422, detail={"code": "errors.es_generate_unsupported"})
    offer = dict(db.execute("SELECT * FROM offers WHERE id = ?", (version["offer_id"],)).fetchone())
    base_id = db.execute("SELECT MIN(id) FROM es_versions WHERE sheet_id = ?", (sheet_id,)).fetchone()[0]
    base_text = (db.execute(
        "SELECT text FROM es_answers WHERE version_id = ? AND question_id = ?", (base_id, question_id)
    ).fetchone() or {"text": ""})["text"].strip()
    # the other boxes of the same card in this version (a title is written to fit the body, and the other way round)
    siblings = [
        f"{r['question']}：{r['text'].strip()}"
        for r in db.execute(
            "SELECT q.question, a.text FROM es_questions q JOIN es_answers a ON a.question_id = q.id AND a.version_id = ?"
            " WHERE q.card_id = ? AND q.id != ? AND a.text != '' ORDER BY q.position, q.id",
            (version_id, q["card_id"], question_id),
        )
    ]
    label = f"「{q['card_name']}」" + (f"的「{q['question']}」" if q["question"] not in ("本文", "内容") else "")
    if q["kind"] == "text":
        length = TITLE_LENGTH
    elif base_text:
        length = f"和基础版相近，约 {len(base_text)} 字（上下浮动一成）。"
    else:
        length = "400 字左右。"
    base_rule = (
        "以【这一栏的基础版】为底稿改写，而不是另起炉灶：保留其中的经历、事例和核心主张，调整切入角度、强调的重点、"
        "结构和措辞，并补上与这家公司、这个职位的对应关系。"
        if base_text else
        "这一栏没有基础版（或基础版是空的）：根据栏目名称和求职者资料的其他栏目来写。"
    )
    system = GENERATE_PROMPT.format(
        company=offer["company"], position=f"的「{offer['position']}」职位" if offer["position"] else "", label=label, length=length,
        base_rule=base_rule,
    )
    current = payload.current.strip()
    user = "\n\n".join(filter(None, [
        f"公司：{offer['company']}" + (f"\n职位：{offer['position']}" if offer["position"] else ""),
        _company_material(db, offer),
        "【求职者资料（ES 基础版）】\n" + (_profile(db, sheet_id, base_id, question_id) or "（没有）"),
        "【求职者资料（其他资料：上传的成绩证明、证书、自我介绍视频等，AI 分析的摘要）】\n" + notes if (notes := es_notes(db)) else "",
        f"【这一栏的基础版（改写的底稿）】\n{base_text}" if base_text else "",
        f"【这一栏在这家公司版本里当前写的内容（求职者改过的地方，合理的要保留）】\n{current}" if current and current != base_text else "",
        "【同一张卡片的其他栏】\n" + "\n".join(siblings) if siblings else "",
        f"【求职者的指导（优先满足）】\n{payload.instruction.strip()}" if payload.instruction.strip() else "",
    ]))
    try:
        out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model_name(), temperature=0.7)
    except ResearchError as e:
        raise HTTPException(502, detail={"code": e.code, "params": e.params}) from e
    text = str(out.get("text") or "").strip()
    if not text:
        raise HTTPException(502, detail={"code": "errors.es_generate_empty"})
    return {"text": text[:20000]}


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
