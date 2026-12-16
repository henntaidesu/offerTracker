"""面试评分: a recording of an interview the user took part in (a video or audio file of the 图片 tab, or a 面接練習 recording
among the 其他资料 of the entry sheet page) is scored by the AI as an interviewer would: an overall score, a score per
dimension, each question asked with how it was answered and how it could have been, what went well, what fell short and how
to fix it, and what to prepare next time.

It reads the transcript of the AI 分析 (media.py), transcribing the file first when there is none yet, so the run is one of
media's: the same queue, stop and progress (job kind "review"). The speech model tells no speakers apart and drops most
fillers (えー、あの), so the AI tells the interviewer's questions from the answers by what they say, and the pauses between
two lines are marked in the transcript (an answer slow to come). For a company, everything the app knows of it goes along
(offer_chat.offer_brief), to judge the 志望動機 and the fit against.

Saved next to the AI 分析 (media_analyses / es_file_analyses): review, review_model, review_error, review_at.
review: {interview (false: the recording is no interview of the user), score 0..100, verdict, summary,
dimensions: [{name, score 1..5, detail}], qa: [{time, at, question, answer, score, comment, better}],
strengths: [{title, detail, time, at}], weaknesses: [{title, detail, time, at, fix}], next}.
"""
import json
import sqlite3
import traceback

from fastapi import APIRouter, Depends, HTTPException

from . import media
from .database import connect, get_db, get_settings, now_iso
from .doctext import DocTextError
from .i18n import get_lang, output_rule
from .offer_chat import offer_brief
from .research import ResearchError, _chat, model_name
from .schedules import NOTE_LANG

router = APIRouter(prefix="/api")

MAX_QA = 20
MAX_ITEMS = 6
PAUSE = 4  # seconds of silence between two lines marked in the transcript
BRIEF_CHARS = 20000

PROMPT = """你是日本新卒採用的资深面试官，在帮求职者复盘一次面试的录像或录音（文件名：{name}）。{target}
用户发来的是本地语音识别得到的文字稿，每行开头是该句的时间 [分:秒]；「（停顿 N 秒）」是前后两句之间没有人说话的时间。
语音识别不区分说话人，也会有错字（专有名词尤其容易错），请根据内容判断哪些是面试官的提问、哪些是求职者的回答。
「えー」「あの」之类的口头禅大多被识别略去了，不要据此判断说话是否流畅。{brief_note}

站在面试官的角度给求职者的表现打分，指出不足和改法，只输出一个 JSON 对象：
{{
  "interview": true,
  "score": "整体得分，0～100 的整数",
  "verdict": "一句话评价（30 字内）",
  "summary": "整体表现，3～5 句：最突出的优点、最大的问题、这样的表现通过这一轮的可能性",
  "dimensions": [{{"name": "結論ファースト・論理性", "score": 3, "detail": "为什么给这个分，引用回答里的原话"}}],
  "qa": [{{"time": "提问的时间 分:秒", "question": "面试官的提问（概括）", "answer": "求职者回答的要点", "score": 3, "comment": "这样回答好在哪里、差在哪里", "better": "更好的回答方向，可以给一段示范回答"}}],
  "strengths": [{{"title": "做得好的地方（简短）", "detail": "具体表现，引用原话", "time": "分:秒"}}],
  "weaknesses": [{{"title": "不足（简短）", "detail": "具体表现，引用原话", "time": "分:秒", "fix": "具体怎么改"}}],
  "next": ["下次面试前要做的准备：要补的经历和数字、要查的公司信息、要练的提问"]
}}
规则：
- interview：这段内容是不是求职者本人参加的面试（含面談、模拟面试、面接練習）。是説明会、讲座、社員インタビュー等别的内容时写 false，其余字段给空。
- score 是 0～100 的整数：50 = 明显不足、大概率不通过，65 = 勉强能过，80 = 很有可能通过，90 以上 = 非常出色。
- dimensions 按这几项打分（录像里完全没体现的项省略）：結論ファースト・論理性、具体性（エピソード・数字）、質問への的確さ、志望動機・企業理解、自己分析・一貫性、熱意・主体性、日本語・敬語、逆質問。score 是 1～5 的整数。
- qa 按时间先后列出面试官的每个主要提问（寒暄除外），最多 {max_qa} 条。
- strengths、weaknesses 各最多 {max_items} 条，weaknesses 按严重程度排序；next 最多 {max_items} 条。
- 评分要严格、客观，不要为了鼓励而抬高；只依据文字稿里的内容，不要编造；听不清、不确定的地方不要猜。看不到表情、视线、姿势，不要评价这些。
- 答得太长、绕圈子、没回答到问题、和 ES 或前面的回答矛盾、对公司了解不足、敬语错误等都算不足，要点出原话。
- time 必须取自文字稿里的时间。
- 除 JSON 键名外的文字：{note_lang}；better 里的示范回答和引用的原话用面试时说的语言。{rejection_rule}"""

BRIEF_NOTE = "\n后面附有这个应用里关于这家公司的资料（募集要项、往来消息和邮件、其他视频的分析、时间线等），用来判断志望動機、企业理解和契合度。"

REJECTION_RULE = """
- 求职者已被这家公司拒绝：在 summary 里结合资料判断这次面试是不是被拒的那一轮，以及最可能导致被拒的问题；资料不足以判断时就说明这一点，不要编造。"""


def _lines(transcript: list[dict]) -> str:
    """The transcript as the AI reads it: [m:ss] text, with the silences of PAUSE seconds or more between two lines."""
    lines, size, last = [], 0, None
    for seg in transcript:
        if last is not None and seg["start"] - last >= PAUSE:
            lines.append(f"（停顿 {round(seg['start'] - last)} 秒）")
        last = seg["end"]
        line = f"[{media.clock(seg['start'])}] {seg['text']}"
        size += len(line) + 1
        if size > media.TRANSCRIPT_CHARS:
            lines.append("（文字稿过长，后面的部分省略）")
            break
        lines.append(line)
    return "\n".join(lines)


def _text(value, limit: int = 2000) -> str:
    return str(value or "").strip()[:limit]


def _score(value, low: int, high: int) -> int | None:
    try:
        return min(high, max(low, round(float(value))))
    except (TypeError, ValueError):
        return None


def _timed(item: dict, **fields) -> dict:
    time = _text(item.get("time"), 20)
    return {**fields, "time": time, "at": media._seconds(time)}


def review(offer: dict | None, name: str, transcript: list[dict], language: str, duration: float, brief: str,
           lang: str) -> tuple[dict, str]:
    """One AI call over the transcript (and what the app knows of the company, brief) -> (review, model)."""
    if offer:
        position = f"（{offer['position']}）" if offer.get("position") else ""
        target = f"应聘的公司是「{offer['company']}」{position}。"
    else:
        target = "这是求职者自己的面试练习或某次面试的录像，公司不明：按一般的日本新卒面试来评。"
    rejected = bool(offer) and offer["status"] == "rejected"
    system = PROMPT.format(name=name or "-", target=target, brief_note=BRIEF_NOTE if brief else "", max_qa=MAX_QA,
                           max_items=MAX_ITEMS, note_lang=NOTE_LANG[lang],
                           rejection_rule=REJECTION_RULE if rejected else "") + output_rule(lang)
    user = f"文字稿（识别出的语言：{language or '-'}，时长 {media.clock(duration or 0)}）：\n" + _lines(transcript)
    if brief:
        user += "\n\n关于这家公司的资料：\n" + brief[:BRIEF_CHARS]
    model = model_name()
    out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model, temperature=0.2)

    def items(key: str) -> list[dict]:
        return [x for x in (out.get(key) if isinstance(out.get(key), list) else []) if isinstance(x, dict)]

    dimensions = [{"name": _text(d.get("name"), 60), "score": _score(d.get("score"), 1, 5), "detail": _text(d.get("detail"))}
                  for d in items("dimensions") if _text(d.get("name"))]
    qa = [_timed(q, question=_text(q.get("question"), 500), answer=_text(q.get("answer")), score=_score(q.get("score"), 1, 5),
                 comment=_text(q.get("comment")), better=_text(q.get("better"), 3000))
          for q in items("qa") if _text(q.get("question"))]
    strengths = [_timed(s, title=_text(s.get("title"), 120), detail=_text(s.get("detail")))
                 for s in items("strengths") if _text(s.get("title"))]
    weaknesses = [_timed(w, title=_text(w.get("title"), 120), detail=_text(w.get("detail")), fix=_text(w.get("fix")))
                  for w in items("weaknesses") if _text(w.get("title"))]
    return {"interview": out.get("interview") is not False, "score": _score(out.get("score"), 0, 100),
            "verdict": _text(out.get("verdict"), 200), "summary": _text(out.get("summary")),
            "dimensions": dimensions[:10], "qa": qa[:MAX_QA], "strengths": strengths[:MAX_ITEMS],
            "weaknesses": weaknesses[:MAX_ITEMS], "next": media._texts(out.get("next"), MAX_ITEMS)}, model


def _run(key: tuple[str, int], job: dict, lang: str, full: bool) -> None:
    source, file_id = key
    db = connect()
    try:
        file = media.fetch_media(db, file_id, source)
        offer = None
        if source == "offer":
            offer = dict(db.execute("SELECT * FROM offers WHERE id = ?", (file["offer_id"],)).fetchone())
        transcript, language, duration = media.transcript_of(db, key, file, offer["company"] if offer else "", job, full)
        media._stage(job, "review")
        result, model = review(offer, file["name"], transcript, language, duration,
                               offer_brief(db, offer) if offer else "", lang)
        if job["cancel"].is_set():  # stopped while the AI was answering: its answer is dropped
            raise media.Cancelled
        media._save(db, key, review=json.dumps(result, ensure_ascii=False), review_model=model, review_error=None,
                    review_at=now_iso())
    except media.Cancelled:
        pass  # a transcript finished before stays
    except (media.MediaError, ResearchError, DocTextError) as e:
        _fail(db, key, {"code": e.code, "params": e.params})
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        _fail(db, key, {"code": "media.failed", "params": {"detail": str(e)[:300]}})
    finally:
        db.close()
        with media._jobs_lock:
            media._jobs.pop(key, None)


def _fail(db: sqlite3.Connection, key: tuple[str, int], error: dict) -> None:
    try:
        media._save(db, key, review_error=json.dumps(error, ensure_ascii=False))
    except sqlite3.IntegrityError:
        pass  # the file was deleted meanwhile


def _start(db: sqlite3.Connection, file_id: int, source: str, full: bool, lang: str) -> dict:
    """Starts the 面试评分 in the background (poll the file's GET .../analysis, stop it with its DELETE .../analyze):
    transcribes the file unless its transcript is saved already (full=true: always). Only the transcript goes to the AI."""
    file = media.fetch_media(db, file_id, source)
    if file["mime"] not in media.MEDIA_TYPES:
        raise HTTPException(415, detail={"code": "media.review_not_media"})
    media.start(file_id, lang, full, get_settings(db)["whisper_model"], source, run=_run, kind="review")
    return media.read(db, file_id, source)


# ---------- routes ----------

@router.post("/images/{image_id}/review", status_code=202)
def review_image(image_id: int, full: bool = False, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    return _start(db, image_id, "offer", full, lang)


@router.post("/es-files/{file_id}/review", status_code=202)
def review_es_file(file_id: int, full: bool = False, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    return _start(db, file_id, "es", full, lang)
