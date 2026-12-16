"""人物像分析: the screenshots of an 適性検査 / 性格検査 the user answered (a group of the 图片 tab, or 未分组) are read together,
and the AI says what kind of person the answers paint: the picture a company forms of the user from its test report.

Each picture's own AI 分析 (media.read_picture) reads the questions on it and the option chosen (result.answers); a picture not
analyzed yet, or analyzed before answers were read, is analyzed first (and gets its 已分析 mark). The same file uploaded twice
is read once (same bytes), and a question on two overlapping screenshots counts once (by its number, else its text). The merged
answers go to the AI in one call. Saved per group (group_personas, group 0 = 未分组): answers, result, model, error, created_at.
result: {persona, summary, traits: [{name, score 1..5, detail, evidence: [no]}], strengths, concerns,
inconsistencies: [{detail, evidence}], fit, tips}, plus rejection {summary, reasons: [{reason, detail, likelihood, evidence}],
improve} when the company turned the user down. The answers are read against everything the app knows of the company
(offer_chat.offer_brief: the posting, the messages and mails, the analyzed videos and pictures, the timeline ...).
"""
import hashlib
import json
import re
import sqlite3
import threading
import time
import traceback

from fastapi import APIRouter, Depends, HTTPException

from . import media
from .database import IMAGES_DIR, connect, get_db, now_iso
from .i18n import get_lang, output_rule
from .offer_chat import offer_brief
from .research import ResearchError, _chat, model_name
from .schedules import NOTE_LANG

router = APIRouter(prefix="/api")

MAX_TRAITS = 10
MAX_ITEMS = 6
MAX_EVIDENCE = 12
ANSWERS_CHARS = 60000  # handed to the AI; about 600 questions
BRIEF_CHARS = 30000  # what the app knows of the company

PROMPT = """你在帮求职者复盘一次日本企业的适性检查（性格検査 / 適性検査）。求职者应聘的是「{company}」{position}。
用户发来的是从求职者的作答截图里读出的题目和所选的选项，每行是「题号. 题目 → 所选选项」，共 {count} 题{coverage}。截图识别可能有个别错字。
后面附有这个应用里关于这家公司的资料（募集要项、往来消息和邮件、说明会或面谈视频的分析、时间线等），用来判断公司要什么样的人。

站在企业招聘负责人读这份测评报告的角度，判断这套回答画出了一个怎样的人物像，只输出一个 JSON 对象：
{{
  "persona": "一句话概括这个人物像（30 字内），如「目标导向、行动快，但压力下容易紧张的实干型」",
  "summary": "这套回答整体呈现的人物像，4～6 句：性格、工作方式、与人相处、压力下的状态",
  "traits": [{{"name": "特质，如 目標達成意欲、協調性、慎重さ、独自性、ストレス耐性、情緒の安定", "score": 3, "detail": "为什么这样判断，点出具体题号和所选", "evidence": [100, 107]}}],
  "strengths": ["企业看了会加分的地方，带题号"],
  "concerns": ["企业看了可能担心的地方，如情绪起伏、身心压力反应、协调性、过于自我，带题号"],
  "inconsistencies": [{{"detail": "前后矛盾、或过于极端而可能被ライスケール（虚偽尺度）判为不自然的回答", "evidence": [101, 146]}}],
  "fit": "和这家公司、这个职位的契合度，2～4 句；公司信息不足时按一般的新卒职位说",
  "tips": ["接下来面试要注意的地方：用哪些具体经历印证这些特质、和测评结果保持一致，被问到弱项时怎么说"]{rejection}
}}
规则：
- traits 4～{max_traits} 条，挑这套题真正测到的方面，按重要程度排序；score 是 1～5 的整数（5 = 这个特质很强），只依据回答判断，不要为了好看而抬高。
- strengths、concerns、tips 各最多 {max_items} 条；inconsistencies 只写确实存在的，最多 {max_items} 条，没有就给空数组。
- 问头痛、失眠、食欲等身心状态的题属于压力反应量表：只用来判断压力耐性，不要当作疾病诊断。
- 只依据给出的回答，不要编造没有的题目或选项；evidence 里的题号必须取自给出的题目。看不出所选的题不要用作依据。
- 除 JSON 键名外的文字：{note_lang}；题目原文和日文的特质名可以保留日文。{rejection_rule}"""

REJECTION = """,
  "rejection": {
    "summary": "求职者已被这家公司拒绝：结合测评回答和公司资料，推测被拒的主要原因，2～4 句",
    "reasons": [{"reason": "可能的原因（简短）", "detail": "依据：哪些回答（带题号）和公司要的人物像、职位要求、选考中的哪件事对不上", "likelihood": "high", "evidence": [101, 108]}],
    "improve": ["下次应聘类似公司时可以改进的地方：作答时的注意点（保持一致、不要过于极端）、要补强的经历或准备"]
  }"""

REJECTION_RULE = """
- 求职者已被这家公司拒绝（时间线或企业的消息、邮件可能写了是在哪一步被拒）：rejection.reasons 最多 {max_items} 条，按可能性从高到低，likelihood 是 high、medium、low。
  测评只是可能的原因之一：资料显示是在面试、ES 等其他环节被拒，或有更可能的原因（条件不符、联系不及时等）时照实写，不要把一切都归到测评上；资料不足以判断时就说明这一点，不要编造。"""


class Cancelled(Exception):
    pass


# ---------- runs ----------

_jobs: dict[tuple[int, int], dict] = {}  # (offer id, group id or 0) -> the run under way: {stage, done, total, cancel}
_jobs_lock = threading.Lock()


def job_state(key: tuple[int, int]) -> dict | None:
    """{stage: read (the pictures, done of total) | persona (the AI call), done, total} of the run under way."""
    with _jobs_lock:
        job = _jobs.get(key)
        return None if job is None else {k: job[k] for k in ("stage", "done", "total")}


def _stage(job: dict, stage: str, done: int = 0) -> None:
    if job["cancel"].is_set():
        raise Cancelled
    with _jobs_lock:
        job.update(stage=stage, done=done)


def group_images(db: sqlite3.Connection, offer_id: int, group_id: int) -> list[dict]:
    """The pictures of the group (0 = 未分组), in upload order: videos and documents have no answers to read."""
    where = "group_id IS NULL" if group_id == 0 else "group_id = ?"
    rows = db.execute(f"SELECT * FROM offer_images WHERE offer_id = ? AND {where} ORDER BY id",
                      (offer_id,) if group_id == 0 else (offer_id, group_id)).fetchall()
    return [dict(r) for r in rows if r["mime"] in media.IMAGE_TYPES]


def _answers_of(db: sqlite3.Connection, image: dict, company: str, lang: str, job: dict) -> list[dict]:
    """The answers read off a picture: from its saved AI 分析, else from a new one (which is saved like any other)."""
    while media.job_state(image["id"]):  # its own AI 分析 is running (started from the viewer): wait for it
        if job["cancel"].is_set():
            raise Cancelled
        time.sleep(1)
    saved = media.saved_analysis(db, image["id"])
    if saved and isinstance(saved["result"], dict) and "answers" in saved["result"]:
        return saved["result"]["answers"]
    return media.read_picture(db, image, company, lang)["answers"]


def merge(lists: list[list[dict]]) -> list[dict]:
    """One list of answers out of several pictures': a question seen twice counts once (an answer read beats none),
    numbered questions in number order, the others after them in the order read."""
    merged: dict[tuple, dict] = {}
    for answers in lists:
        for a in answers:
            key = ("no", int(a["no"])) if a["no"] else ("q", re.sub(r"\s+", "", a["question"]))
            if key not in merged or (a["answer"] and not merged[key]["answer"]):
                merged[key] = a
    numbered = sorted((k[1], a) for k, a in merged.items() if k[0] == "no")
    return [a for _, a in numbered] + [a for k, a in merged.items() if k[0] == "q"]


def _coverage(answers: list[dict]) -> str:
    """Which questions are there, when the numbers show some are missing (a screenshot of part of the test)."""
    nos = sorted({int(a["no"]) for a in answers if a["no"]})
    if not nos:
        return ""
    missing = nos[-1] - nos[0] + 1 - len(nos)
    head = f"（题号 {nos[0]}～{nos[-1]}"
    if missing:
        return head + f"，中间缺 {missing} 题；截图可能只是整套题的一部分，结论只基于这些题）"
    return head + ("；前面的题没有截图，结论只基于这些题）" if nos[0] > 1 else "）")


def _ints(value, valid: set[int]) -> list[int]:
    out = []
    for v in value if isinstance(value, list) else []:
        try:
            n = int(str(v).strip().lstrip("Qq設問第"))
        except ValueError:
            continue
        if n in valid and n not in out:
            out.append(n)
    return out[:MAX_EVIDENCE]


def _texts(value, limit: int) -> list[str]:
    return [str(v).strip() for v in value if str(v).strip()][:limit] if isinstance(value, list) else []


def draw(offer: dict, answers: list[dict], brief: str, lang: str) -> tuple[dict, str]:
    """One AI call over the merged answers and what the app knows of the company (brief) -> (result, model)."""
    lines, size = [], 0
    for i, a in enumerate(answers, 1):
        line = f"{a['no'] or f'#{i}'}. {a['question']} → {a['answer'] or '（看不出所选）'}"
        size += len(line) + 1
        if size > ANSWERS_CHARS:
            lines.append("（题目过多，后面的部分省略）")
            break
        lines.append(line)
    position = f"（{offer['position']}）" if offer.get("position") else ""
    rejected = offer["status"] == "rejected"
    system = PROMPT.format(company=offer["company"], position=position, count=len(answers), coverage=_coverage(answers),
                           max_traits=MAX_TRAITS, max_items=MAX_ITEMS, note_lang=NOTE_LANG[lang],
                           rejection=REJECTION if rejected else "",
                           rejection_rule=REJECTION_RULE.format(max_items=MAX_ITEMS) if rejected else "") + output_rule(lang)
    user = "作答：\n" + "\n".join(lines) + "\n\n关于这家公司的资料：\n" + (brief[:BRIEF_CHARS] or "（没有）")
    model = model_name()
    out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model, temperature=0.2)
    valid = {int(a["no"]) for a in answers if a["no"]}
    traits = []
    for t in out.get("traits") if isinstance(out.get("traits"), list) else []:
        if isinstance(t, dict) and str(t.get("name") or "").strip():
            try:
                score = min(5, max(1, round(float(t.get("score")))))
            except (TypeError, ValueError):
                score = None
            traits.append({"name": str(t["name"]).strip()[:60], "score": score, "detail": str(t.get("detail") or "").strip(),
                           "evidence": _ints(t.get("evidence"), valid)})
    odd = [{"detail": str(x.get("detail") or "").strip(), "evidence": _ints(x.get("evidence"), valid)}
           for x in (out.get("inconsistencies") if isinstance(out.get("inconsistencies"), list) else [])
           if isinstance(x, dict) and str(x.get("detail") or "").strip()]
    result = {"persona": str(out.get("persona") or "").strip(), "summary": str(out.get("summary") or "").strip(),
              "traits": traits[:MAX_TRAITS], "strengths": _texts(out.get("strengths"), MAX_ITEMS),
              "concerns": _texts(out.get("concerns"), MAX_ITEMS), "inconsistencies": odd[:MAX_ITEMS],
              "fit": str(out.get("fit") or "").strip(), "tips": _texts(out.get("tips"), MAX_ITEMS), "rejection": None}
    raw = out.get("rejection")
    if rejected and isinstance(raw, dict):
        reasons = [{"reason": str(r.get("reason") or "").strip()[:120], "detail": str(r.get("detail") or "").strip(),
                    "likelihood": r.get("likelihood") if r.get("likelihood") in ("high", "medium", "low") else "medium",
                    "evidence": _ints(r.get("evidence"), valid)}
                   for r in (raw.get("reasons") if isinstance(raw.get("reasons"), list) else [])
                   if isinstance(r, dict) and str(r.get("reason") or "").strip()]
        result["rejection"] = {"summary": str(raw.get("summary") or "").strip(), "reasons": reasons[:MAX_ITEMS],
                               "improve": _texts(raw.get("improve"), MAX_ITEMS)}
    return result, model


def _save(db: sqlite3.Connection, key: tuple[int, int], **fields) -> None:
    db.execute("INSERT OR IGNORE INTO group_personas (offer_id, group_id, created_at) VALUES (?, ?, ?)", (*key, now_iso()))
    db.execute(f"UPDATE group_personas SET {', '.join(f'{k} = ?' for k in fields)} WHERE offer_id = ? AND group_id = ?",
               (*fields.values(), *key))
    db.commit()


def _run(key: tuple[int, int], job: dict, lang: str) -> None:
    offer_id, group_id = key
    db = connect()
    try:
        offer = dict(db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone())
        images = group_images(db, offer_id, group_id)
        with _jobs_lock:
            job["total"] = len(images)
        seen, lists = set(), []
        for i, image in enumerate(images):
            _stage(job, "read", i)
            digest = hashlib.sha1((IMAGES_DIR / image["filename"]).read_bytes()).hexdigest()
            if digest in seen:  # the same screenshot uploaded again
                continue
            seen.add(digest)
            lists.append(_answers_of(db, image, offer["company"], lang, job))
        answers = merge(lists)
        if not any(a["answer"] for a in answers):
            raise media.MediaError("media.persona_no_answers")
        _stage(job, "persona", len(images))
        result, model = draw(offer, answers, offer_brief(db, offer), lang)
        if job["cancel"].is_set():  # stopped while the AI was answering: its answer is dropped
            raise Cancelled
        _save(db, key, answers=json.dumps(answers, ensure_ascii=False), result=json.dumps(result, ensure_ascii=False),
              model=model, error=None, created_at=now_iso())
    except (Cancelled, media.Cancelled):
        pass
    except (media.MediaError, ResearchError) as e:
        _fail(db, key, {"code": e.code, "params": e.params})
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        _fail(db, key, {"code": "media.failed", "params": {"detail": str(e)[:300]}})
    finally:
        db.close()
        with _jobs_lock:
            _jobs.pop(key, None)


def _fail(db: sqlite3.Connection, key: tuple[int, int], error: dict) -> None:
    try:
        _save(db, key, error=json.dumps(error, ensure_ascii=False))
    except sqlite3.IntegrityError:
        pass  # the offer was deleted meanwhile


# ---------- routes ----------

def _check(db: sqlite3.Connection, offer_id: int, group_id: int) -> tuple[int, int]:
    if db.execute("SELECT 1 FROM offers WHERE id = ?", (offer_id,)).fetchone() is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    if group_id and db.execute("SELECT 1 FROM offer_image_groups WHERE id = ? AND offer_id = ?",
                               (group_id, offer_id)).fetchone() is None:
        raise HTTPException(404, detail={"code": "errors.image_group_not_found"})
    return offer_id, group_id


def read(db: sqlite3.Connection, key: tuple[int, int]) -> dict:
    """{answers, result, model, error, created_at} as saved (null before the first run), images: how many pictures the group
    has, and job: the run under way ({stage, done, total}) or null."""
    row = db.execute("SELECT * FROM group_personas WHERE offer_id = ? AND group_id = ?", key).fetchone()
    out = {k: None for k in ("answers", "result", "model", "error", "created_at")}
    if row is not None:
        out.update({k: row[k] for k in ("model", "created_at")})
        out.update({k: json.loads(row[k]) if row[k] else None for k in ("answers", "result", "error")})
    return {**out, "images": len(group_images(db, *key)), "job": job_state(key)}


@router.get("/offers/{offer_id}/personas/{group_id}")
def read_persona(offer_id: int, group_id: int, db: sqlite3.Connection = Depends(get_db)):
    """group_id 0 = 未分组."""
    return read(db, _check(db, offer_id, group_id))


@router.post("/offers/{offer_id}/personas/{group_id}", status_code=202)
def analyze_persona(offer_id: int, group_id: int, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """Starts the 人物像分析 of the group in the background (poll GET): pictures without answers read are analyzed first."""
    key = _check(db, offer_id, group_id)
    if not group_images(db, *key):
        raise HTTPException(400, detail={"code": "media.persona_no_images"})
    with _jobs_lock:
        if key in _jobs:
            raise HTTPException(409, detail={"code": "media.running"})
        job = _jobs[key] = {"stage": "read", "done": 0, "total": 0, "cancel": threading.Event()}
    threading.Thread(target=_run, args=(key, job, lang), daemon=True).start()
    return read(db, key)


@router.delete("/offers/{offer_id}/personas/{group_id}/run")
def stop_persona(offer_id: int, group_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Stops the run: between two pictures, or when the AI answers (that answer is then dropped)."""
    key = _check(db, offer_id, group_id)
    with _jobs_lock:
        if job := _jobs.get(key):
            job["cancel"].set()
    return read(db, key)
