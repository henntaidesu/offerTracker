"""视频分析: a video (or audio recording) uploaded on the 图片 tab is transcribed on this computer with faster-whisper (PyAV, which
it brings along, decodes any format: no ffmpeg needed), and the transcript goes to the AI chosen on the settings page (research._chat),
which says what the video is about: what kind of video it is, a summary, the key points with the time they come up, what the user
should note, and questions worth asking the company.

The speech model (settings key whisper_model; the settings page has no picker, so it stays small) is downloaded once into
data/whisper/<model>. It runs on an NVIDIA GPU when CUDA 12 works (the cuBLAS / cuDNN pip wheels, not in requirements.txt since
they are about 1 GB), else on the CPU. One transcription runs at a time, since it takes every CPU core (or the GPU): the others
wait as queued. The transcript is kept, so analyzing again (another AI, another language) only repeats the AI call; full=true
transcribes again too. A run can be stopped while it waits or transcribes; stopped during the AI call, its answer is dropped.

Saved per file (media_analyses): transcript [{start, end, text}] (seconds), language, duration, whisper_model,
result {kind, summary, points: [{title, detail, time, at}], tips, questions, actions} (at = time in seconds or None), model, error, created_at.
actions: what the video says the user has to do themself, e.g. 「選考を希望する方は別途メールでご連絡ください」 ({title, detail, kind,
priority, due, time, at, contact}); they are also put among the company's to-dos (analyze.add_media_actions), where the mail that
does it can be drafted by AI.

图片分析: a picture (a screenshot of a 選考案内, 説明会 slides, a job posting …) goes to the same AI as an image — shrunk and
re-encoded as JPEG here, so any of IMAGE_TYPES is accepted — which reads its text and answers with the same result plus
text (what the picture says, as written). No transcript, no queue; DeepSeek reads no images (research.vision_unsupported).
A screenshot of an 適性検査 / questionnaire the user answered also gives answers [{no, question, answer}] (the option chosen
on each question), which persona.py merges across a group into the 人物像 the answers paint.

其他资料 of the entry sheet page (es_files.py) are analyzed the same way, source "es" (es_files / es_file_analyses) instead of
"offer" (offer_images / media_analyses): no company, a prompt about ES material (ES_PROMPT / ES_IMAGE_PROMPT) whose result
has uses (what the ES can draw on) and no questions or actions. es_notes hands those results to the AI that writes ES answers.
There a document (PDF, Word, ...) is analyzed too: its text (doctext.py) goes to the AI with ES_DOC_PROMPT, and the result
keeps it as text, like the text read from a picture.
"""
import base64
import io
import json
import os
import sqlite3
import sys
import threading
import traceback
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from .analyze import add_media_actions
from .doctext import DOC_TYPES, DocTextError, extract
from .database import DATA_DIR, IMAGES_DIR, connect, get_db, get_settings, now_iso
from .i18n import get_lang, output_rule
from .research import ResearchError, _chat, model_name
from .schedules import NOTE_LANG

router = APIRouter(prefix="/api")

# uploaded next to the images (main.upload_image); the browser plays them from GET /api/images/{id}
MEDIA_TYPES = {
    "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov", "video/x-matroska": ".mkv",
    "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "audio/wav": ".wav", "audio/x-wav": ".wav",
    "audio/webm": ".weba", "audio/ogg": ".ogg",
}
MEDIA_MAX_BYTES = 4 * 1024 ** 3
IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "image/bmp": ".bmp"}
IMAGE_WIDTH = 1600  # sent at most this wide; a long screenshot is cut into pieces of at most IMAGE_SLICE high,
IMAGE_SLICE = 2000  # so its text stays legible (the models shrink a tall picture to fit their own limit); a long-capture
IMAGE_SLICES = 20  # of a test (50 questions ≈ 27000 px) stays at full width, else its radio buttons are too small to read
IMAGE_TEXT_CHARS = 8000
MAX_ANSWERS = 300  # questions read off one test screenshot

WHISPER_DIR = DATA_DIR / "whisper"
WHISPER_MODELS = {"tiny": 75, "base": 145, "small": 484, "medium": 1530, "large-v3-turbo": 1620}  # MB downloaded once
TRANSCRIPT_CHARS = 60000  # handed to the AI; about three hours of speech
MAX_POINTS = 12
MAX_TIPS = 6

PROMPT = """你在帮求职者整理日本公司「{company}」相关的一段视频（文件名：{name}），可能是会社説明会、社員インタビュー、面接录像、选考说明等。
用户发来的是本地语音识别得到的文字稿，每行开头是该句的时间 [分:秒]。语音识别会有错字，专有名词尤其容易错，请结合上下文理解。

判断这段视频讲了什么，只输出一个 JSON 对象：
{{
  "kind": "视频的类型，一个短语，如 会社説明会、社員インタビュー、面接、事業紹介",
  "summary": "整体讲了什么，3～6 句",
  "points": [{{"title": "要点（简短）", "detail": "具体内容，保留原文的数字、日期、制度名", "time": "这段内容开始的时间 分:秒"}}],
  "tips": ["对求职者值得注意的地方：要准备的事、要确认的条件、风险或亮点"],
  "questions": ["面试或面谈时可以问这家公司的问题（逆質問），针对视频里没讲清楚的地方"],
  "actions": [{{"title": "要做的事（20 字内）", "detail": "具体怎么做、截止、要写什么或带什么，引用原话的关键句", "kind": "contact", "priority": "high", "due": null, "time": "说这件事的时间 分:秒", "contact": "视频里给出的联系邮箱，没有就空字符串"}}]
}}
规则：
- points 按出现的先后，最多 {max_points} 条；tips、questions 各最多 {max_tips} 条，没有就给空数组。
- actions 只列视频里明确要求求职者本人主动去做的事，最多 {max_tips} 条，没有就给空数组。特别注意「選考を希望する場合は別途メール／マイページでご連絡ください」「エントリーはこちらから」「○日までに提出」这类：不主动联系就不会进入下一步的，必须列出，kind 写 contact，priority 写 high，detail 写清楚要联系谁、用什么方式、说什么（如希望参加选考），以及视频里提到的后续环节（如首先是适性检查）。
  kind：contact（主动发邮件 / 联系对方）、submit（提交材料、ES、エントリー）、test（适性检查、Web テスト）、attend（出席）、prepare（准备）、other。
  priority：high（不做就会错过选考，或 3 天内截止）、medium、low。due：视频里说了具体截止日期时写 YYYY-MM-DD，否则 null，不要猜。
  只是建议、或者说明会结束后的一般性感想不要列（写进 tips）。
- 只写文字稿里有的内容，不要编造；听不清、不确定的地方不要猜。
- time 必须取自文字稿里的时间。
- 除 JSON 键名外的文字：{note_lang}；公司名、制度名等专有名词保留日文原文。"""

IMAGE_PROMPT = """你在帮求职者整理日本公司「{company}」相关的一张图片（文件名：{name}），可能是说明会幻灯片、招聘页面或マイページ截图、选考通知、日程表、待遇说明、面试笔记等。

先看清图里的文字和内容，再判断它讲了什么，只输出一个 JSON 对象：
{{
  "kind": "图片的类型，一个短语，如 選考案内、説明会スライド、募集要項、日程表、メール画面",
  "summary": "整体讲了什么，2～5 句",
  "text": "图中的文字原文，按阅读顺序逐行抄写，保留原语言；没有文字就空字符串",
  "points": [{{"title": "要点（简短）", "detail": "具体内容，保留原文的数字、日期、制度名"}}],
  "tips": ["对求职者值得注意的地方：要准备的事、要确认的条件、风险或亮点"],
  "questions": ["面试或面谈时可以问这家公司的问题（逆質問），针对图里没讲清楚的地方"],
  "actions": [{{"title": "要做的事（20 字内）", "detail": "具体怎么做、截止、要写什么或带什么，引用原文的关键句", "kind": "contact", "priority": "high", "due": null, "contact": "图里给出的联系邮箱，没有就空字符串"}}],
  "answers": [{{"no": "设问编号，如 100；没有编号就空字符串", "question": "题目原文", "answer": "被选中的那个选项的原文"}}]
}}
规则：
- points 最多 {max_points} 条；tips、questions 各最多 {max_tips} 条，没有就给空数组。
- 图片是适性检查、性格检查、问卷等的作答页面时，answers 按顺序逐题列出图里每一道题（不限条数）：answer 是被选中（实心圆点、高亮、打勾）的那个选项，照抄原文；看不出选了哪个就写空字符串，不要猜。这时 text 只逐行写「設問 100 题目 → 所选选项」，不必抄出每题的全部选项；points 概括这套题测的是哪些方面，不必逐题重复。不是作答页面就给空数组。
- actions 只列图里明确要求求职者本人主动去做的事，最多 {max_tips} 条，没有就给空数组。「○日までに提出」「エントリーはこちらから」「参加希望の方はご連絡ください」这类不主动做就会错过的，必须列出。
  kind：contact（主动发邮件 / 联系对方）、submit（提交材料、ES、エントリー）、test（适性检查、Web テスト）、attend（出席）、prepare（准备）、other。
  priority：high（不做就会错过选考，或 3 天内截止）、medium、low。due：图里写了具体截止日期时写 YYYY-MM-DD，否则 null，不要猜。
- 只写图里有的内容，不要编造；看不清、不确定的地方不要猜。
- text 照抄原文，不翻译；其余除 JSON 键名外的文字：{note_lang}；公司名、制度名等专有名词保留日文原文。"""


ES_PROMPT = """你在帮求职者整理自己准备 ES（エントリーシート）用的一段视频或录音（文件名：{name}），可能是自我介绍、自己 PR 练习、面试练习录像、研究或活动发表、作品展示等。
用户发来的是本地语音识别得到的文字稿，每行开头是该句的时间 [分:秒]。语音识别会有错字，专有名词尤其容易错，请结合上下文理解。

判断这段内容讲了什么、能怎样用在 ES 里，只输出一个 JSON 对象：
{{
  "kind": "类型，一个短语，如 自己紹介、自己PR練習、面接練習、研究発表、活動紹介",
  "summary": "整体讲了什么，3～6 句",
  "points": [{{"title": "要点（简短）", "detail": "具体内容，保留原文的数字、日期、固有名词", "time": "这段内容开始的时间 分:秒"}}],
  "uses": ["ES 里可以直接用的素材：哪段经历、成果、数字、性格特点适合写进 自己PR / ガクチカ / 志望動機 / 研究概要 等哪一栏，怎么写"],
  "tips": ["需要注意的地方：说得不清楚或缺具体例子的地方、表达上可以改进的地方、和其他资料对不上的地方"]
}}
规则：
- points 按出现的先后，最多 {max_points} 条；uses、tips 各最多 {max_tips} 条，没有就给空数组。
- 只写文字稿里有的内容，不要编造经历或数字；听不清、不确定的地方不要猜。
- time 必须取自文字稿里的时间。
- 除 JSON 键名外的文字：{note_lang}；固有名词保留原文。"""

ES_IMAGE_PROMPT = """你在帮求职者整理自己准备 ES（エントリーシート）用的一张图片（文件名：{name}），可能是成绩证明书、证件照、资格证书、获奖证明、作品、研究海报、简历或 ES 的截图等。

先看清图里的文字和内容，再判断它是什么、能怎样用在 ES 里，只输出一个 JSON 对象：
{{
  "kind": "图片的类型，一个短语，如 成績証明書、証明写真、資格証明、作品、研究ポスター、履歴書",
  "summary": "整体是什么、讲了什么，2～5 句",
  "text": "图中的文字原文，按阅读顺序逐行抄写，保留原语言；没有文字就空字符串",
  "points": [{{"title": "要点（简短）", "detail": "具体内容，保留原文的数字、日期、科目名、资格名"}}],
  "uses": ["ES 里可以直接用的信息或素材：填到哪一栏（学歴、資格、成績、自己PR、ガクチカ、研究概要 等），怎么写"],
  "tips": ["需要注意的地方：如证件照是否符合 ES 要求（正装、背景、拍摄时间）、证书的有效期、成绩里值得强调或需要说明的地方"]
}}
规则：
- points 最多 {max_points} 条；uses、tips 各最多 {max_tips} 条，没有就给空数组。
- 只写图里有的内容，不要编造；看不清、不确定的地方不要猜。
- text 照抄原文，不翻译；其余除 JSON 键名外的文字：{note_lang}；固有名词保留原文。"""

ES_DOC_PROMPT = """你在帮求职者整理自己准备 ES（エントリーシート）用的一份文件（文件名：{name}），可能是简历、旧的 ES、成绩证明书、研究概要、作品说明、资格证书、自我分析笔记等。
用户发来的是从文件里提取出的文字（PDF 的分页、PPT 的分页、Excel 的工作表用「--- 名称 ---」隔开），排版和表格结构可能已经丢失，请结合上下文理解。

判断这份文件是什么、能怎样用在 ES 里，只输出一个 JSON 对象：
{{
  "kind": "文件的类型，一个短语，如 履歴書、過去のES、成績証明書、研究概要、自己分析メモ",
  "summary": "整体是什么、讲了什么，2～5 句",
  "points": [{{"title": "要点（简短）", "detail": "具体内容，保留原文的数字、日期、科目名、资格名、固有名词"}}],
  "uses": ["ES 里可以直接用的信息或素材：填到哪一栏（学歴、資格、成績、自己PR、ガクチカ、志望動機、研究概要 等），怎么写"],
  "tips": ["需要注意的地方：信息缺失或前后矛盾的地方、写得空泛需要补具体例子的地方、已经过期的信息"]
}}
规则：
- points 最多 {max_points} 条；uses、tips 各最多 {max_tips} 条，没有就给空数组。
- 只写文件里有的内容，不要编造；不确定的地方不要猜。
- 除 JSON 键名外的文字：{note_lang}；固有名词保留原文。"""
DOC_TEXT_CHARS = 30000  # the text kept with the result, for the 文字 tab

# where the files of a source and their analyses are: (files table, analyses table, its column of the file id)
SOURCES = {"offer": ("offer_images", "media_analyses", "image_id"), "es": ("es_files", "es_file_analyses", "file_id")}


class MediaError(Exception):
    """code = a media.* code the frontend translates."""

    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code = code
        self.params = params


class Cancelled(Exception):
    pass


# ---------- runs ----------

_jobs: dict[tuple[str, int], dict] = {}  # (source, file id) -> the run under way: {stage, progress, model, cancel}
_jobs_lock = threading.Lock()
_transcribing = threading.Lock()  # one transcription at a time
_loaded: dict[str, object] = {}  # whisper model name -> WhisperModel, only the one used last stays in memory
_gpu_ok: bool | None = None  # None until the first load tries the GPU; False keeps later loads on the CPU


def job_state(image_id: int, source: str = "offer") -> dict | None:
    """{stage: queued | download | load | transcribe | analyze | read (a picture) | review (面试评分), progress: 0..1 or None,
    kind: analysis | review} of the run under way."""
    with _jobs_lock:
        job = _jobs.get((source, image_id))
        if job is None:
            return None
        stage, progress = job["stage"], job["progress"]
    if stage == "download":  # the model files grow while they come in
        folder = WHISPER_DIR / job["model"]
        got = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) if folder.is_dir() else 0
        progress = min(got / (WHISPER_MODELS[job["model"]] * 1024 * 1024), 0.99)
    return {"stage": stage, "progress": progress, "model": job["model"], "kind": job["kind"]}


def _stage(job: dict, stage: str, progress: float | None = None) -> None:
    if job["cancel"].is_set():
        raise Cancelled
    with _jobs_lock:
        job.update(stage=stage, progress=progress)


def _cuda_dlls() -> None:
    """On Windows, CTranslate2 finds cuBLAS / cuDNN only on the DLL search path; the optional pip wheels
    (nvidia-cublas-cu12, nvidia-cudnn-cu12) put them in site-packages/nvidia/*/bin."""
    import site

    if os.name != "nt":
        return
    for root in site.getsitepackages():
        for folder in (Path(root) / "nvidia").glob("*/bin"):
            os.add_dll_directory(str(folder))
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"


def _gpu_model(folder: Path):
    """The model in float16 on an NVIDIA GPU, or None when there is none or its CUDA libraries are missing. Loading
    succeeds without cuBLAS / cuDNN; only the first encode fails, so a second of silence is transcribed to find out."""
    global _gpu_ok
    if _gpu_ok is False:
        return None
    try:
        import ctranslate2
        import numpy as np
        from faster_whisper import WhisperModel

        if not ctranslate2.get_cuda_device_count():
            _gpu_ok = False
            return None
        _cuda_dlls()
        model = WhisperModel(str(folder), device="cuda", compute_type="float16")
        list(model.transcribe(np.zeros(16000, dtype=np.float32), language="en")[0])
    except Exception as e:  # noqa: BLE001  cublas64_12.dll / cudnn missing, too old a driver, out of video memory
        print(f"media: GPU not usable, transcribing on the CPU ({str(e)[:200]})", file=sys.stderr, flush=True)
        _gpu_ok = False
        return None
    _gpu_ok = True
    return model


def _model(name: str, job: dict):
    """The speech model, downloaded on first use; float16 on an NVIDIA GPU when CUDA works, else int8 on the CPU."""
    from faster_whisper import WhisperModel
    from faster_whisper.utils import download_model

    if name in _loaded:
        return _loaded[name]
    folder = WHISPER_DIR / name
    if not (folder / "model.bin").is_file():
        _stage(job, "download", 0)
        try:
            download_model(name, output_dir=str(folder))
        except Exception as e:  # noqa: BLE001  no network, Hugging Face unreachable, disk full
            raise MediaError("media.download_failed", detail=str(e)[:300]) from e
    _stage(job, "load")
    _loaded.clear()
    _loaded[name] = _gpu_model(folder) or WhisperModel(str(folder), device="cpu", compute_type="int8",
                                                       cpu_threads=os.cpu_count() or 4)
    return _loaded[name]


def decode(path) -> "np.ndarray":
    """The sound track as 16 kHz mono float32, what the model takes. Done here rather than by faster-whisper's own
    decode_audio, which passes PyAV arguments newer PyAV releases no longer accept."""
    import av
    import numpy as np

    try:
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise MediaError("media.no_audio")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
            chunks = []
            for frame in container.decode(audio=0):
                chunks += [f.to_ndarray().ravel() for f in resampler.resample(frame)]
            chunks += [f.to_ndarray().ravel() for f in resampler.resample(None)]
    except av.FFmpegError as e:
        raise MediaError("media.decode_failed", detail=str(e)[:300]) from e
    if not chunks:
        raise MediaError("media.no_audio")
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def transcribe(path, name: str, prompt: str, job: dict) -> tuple[list[dict], str, float]:
    """-> ([{start, end, text}], language, duration). prompt (the company name) helps with the proper nouns."""
    model = _model(name, job)
    _stage(job, "transcribe", 0)
    audio = decode(path)
    segments, info = model.transcribe(audio, beam_size=5, vad_filter=True, condition_on_previous_text=False,
                                      initial_prompt=prompt or None)
    out = []
    for seg in segments:  # transcribed lazily, one segment after the other
        if job["cancel"].is_set():
            raise Cancelled
        if text := seg.text.strip():
            out.append({"start": round(seg.start, 1), "end": round(seg.end, 1), "text": text})
        with _jobs_lock:
            job["progress"] = min(seg.end / info.duration, 1) if info.duration else None
    return out, info.language, round(info.duration, 1)


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _seconds(text: str) -> float | None:
    try:
        parts = [float(p) for p in str(text).strip().strip("[]").split(":")]
    except ValueError:
        return None
    if not 2 <= len(parts) <= 3:
        return None
    return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))


def _texts(value, limit: int) -> list[str]:
    return [str(v).strip() for v in value if str(v).strip()][:limit] if isinstance(value, list) else []


def summarize(company: str, name: str, transcript: list[dict], language: str, duration: float, lang: str,
              prompt: str = PROMPT) -> tuple[dict, str]:
    """One AI call over the transcript -> (result, model)."""
    lines, size = [], 0
    for seg in transcript:
        line = f"[{clock(seg['start'])}] {seg['text']}"
        size += len(line) + 1
        if size > TRANSCRIPT_CHARS:
            lines.append("（文字稿过长，后面的部分省略）")
            break
        lines.append(line)
    system = prompt.format(company=company, name=name or "-", max_points=MAX_POINTS, max_tips=MAX_TIPS, note_lang=NOTE_LANG[lang]) + output_rule(lang)
    user = f"文字稿（识别出的语言：{language or '-'}，时长 {clock(duration or 0)}）：\n" + "\n".join(lines)
    model = model_name()
    out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model, temperature=0.2)
    points = []
    for p in out.get("points") if isinstance(out.get("points"), list) else []:
        if isinstance(p, dict) and (p.get("title") or p.get("detail")):
            time = str(p.get("time") or "").strip()
            points.append({"title": str(p.get("title") or "").strip(), "detail": str(p.get("detail") or "").strip(),
                           "time": time, "at": _seconds(time)})
    return {"kind": str(out.get("kind") or "").strip(), "summary": str(out.get("summary") or "").strip(),
            "points": points[:MAX_POINTS], "tips": _texts(out.get("tips"), MAX_TIPS), "uses": _texts(out.get("uses"), MAX_TIPS),
            "questions": _texts(out.get("questions"), MAX_TIPS), "actions": _actions(out.get("actions"))}, model


def _actions(value) -> list[dict]:
    """What the video asks the user to do, cleaned up (dates and kinds are checked again by analyze.media_action)."""
    out = []
    for a in value if isinstance(value, list) else []:
        if isinstance(a, dict) and str(a.get("title") or "").strip():
            time = str(a.get("time") or "").strip()
            due = str(a.get("due") or "").strip()
            contact = str(a.get("contact") or "").strip()
            out.append({"title": str(a["title"]).strip()[:120], "detail": str(a.get("detail") or "").strip()[:800],
                        "kind": str(a.get("kind") or "other"), "priority": str(a.get("priority") or "medium"),
                        "due": due if due and due.lower() != "null" else None, "time": time, "at": _seconds(time),
                        "contact": contact if "@" in contact else ""})
    return out[:MAX_TIPS]


def is_image(row: dict) -> bool:
    return row["mime"] in IMAGE_TYPES


def _jpegs(path) -> list[str]:
    """The picture as base64 JPEGs every vision model takes (Gemini reads no GIF / BMP): at most IMAGE_WIDTH wide, a
    long one cut top to bottom into up to IMAGE_SLICES pieces (overlapping a little, so no line is cut in two);
    transparency on white, an animation's first frame."""
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(path) as img:
            img.seek(0)
            img = img.convert("RGBA")
            w, h = img.size
            overlap = IMAGE_SLICE // 20
            scale = min(1.0, IMAGE_WIDTH / w, ((IMAGE_SLICE - overlap) * IMAGE_SLICES + overlap) / h)
            if scale < 1:
                img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
            flat = Image.new("RGB", img.size, "white")
            flat.paste(img, mask=img.getchannel("A"))
    except (UnidentifiedImageError, OSError) as e:
        raise MediaError("media.image_unreadable", detail=str(e)[:300]) from e
    out, top = [], 0
    while True:
        buf = io.BytesIO()
        flat.crop((0, top, flat.width, min(top + IMAGE_SLICE, flat.height))).save(buf, "JPEG", quality=90)
        out.append(base64.b64encode(buf.getvalue()).decode())
        if top + IMAGE_SLICE >= flat.height:
            return out
        top += IMAGE_SLICE - overlap


def _answers(value) -> list[dict]:
    """The questions of a test screenshot and the option chosen on each, cleaned up: no keeps the digits only."""
    out = []
    for a in value if isinstance(value, list) else []:
        if isinstance(a, dict) and str(a.get("question") or "").strip():
            out.append({"no": "".join(c for c in str(a.get("no") or "") if c.isdigit())[:6],
                        "question": str(a["question"]).strip()[:300], "answer": str(a.get("answer") or "").strip()[:100]})
    return out[:MAX_ANSWERS]


def describe(company: str, name: str, path, lang: str, prompt: str = IMAGE_PROMPT) -> tuple[dict, str]:
    """One AI call with the picture -> (result, model): the same result as summarize, points without times, plus text
    (and answers, of a test screenshot)."""
    system = prompt.format(company=company, name=name or "-", max_points=MAX_POINTS, max_tips=MAX_TIPS,
                                 note_lang=NOTE_LANG[lang]) + output_rule(lang)
    parts = _jpegs(path)
    ask = "请分析这张图片。" if len(parts) == 1 else f"请分析这张图片。图片较长，按从上到下的顺序切成了 {len(parts)} 段（相邻两段略有重叠），请当作一张图来读。"
    user = {"role": "user", "content": ask, "images": [("image/jpeg", p) for p in parts]}
    model = model_name()
    out = _chat([{"role": "system", "content": system}, user], model, temperature=0.2)
    points = [{"title": str(p.get("title") or "").strip(), "detail": str(p.get("detail") or "").strip(), "time": "", "at": None}
              for p in (out.get("points") if isinstance(out.get("points"), list) else [])
              if isinstance(p, dict) and (p.get("title") or p.get("detail"))]
    return {"kind": str(out.get("kind") or "").strip(), "summary": str(out.get("summary") or "").strip(),
            "text": str(out.get("text") or "").strip()[:IMAGE_TEXT_CHARS],
            "points": points[:MAX_POINTS], "tips": _texts(out.get("tips"), MAX_TIPS), "uses": _texts(out.get("uses"), MAX_TIPS),
            "questions": _texts(out.get("questions"), MAX_TIPS), "actions": _actions(out.get("actions")),
            "answers": _answers(out.get("answers"))}, model


def study(name: str, text: str, lang: str) -> tuple[dict, str]:
    """One AI call over a document's text -> (result, model): the same result as describe, text = the document's text."""
    system = ES_DOC_PROMPT.format(name=name or "-", max_points=MAX_POINTS, max_tips=MAX_TIPS, note_lang=NOTE_LANG[lang]) + output_rule(lang)
    shown = text if len(text) <= TRANSCRIPT_CHARS else text[:TRANSCRIPT_CHARS] + "\n（文件过长，后面的部分省略）"
    model = model_name()
    out = _chat([{"role": "system", "content": system}, {"role": "user", "content": "文件的文字：\n" + shown}], model, temperature=0.2)
    points = [{"title": str(p.get("title") or "").strip(), "detail": str(p.get("detail") or "").strip(), "time": "", "at": None}
              for p in (out.get("points") if isinstance(out.get("points"), list) else [])
              if isinstance(p, dict) and (p.get("title") or p.get("detail"))]
    return {"kind": str(out.get("kind") or "").strip(), "summary": str(out.get("summary") or "").strip(),
            "text": text[:DOC_TEXT_CHARS], "points": points[:MAX_POINTS], "tips": _texts(out.get("tips"), MAX_TIPS),
            "uses": _texts(out.get("uses"), MAX_TIPS), "questions": [], "actions": []}, model


def _save(db: sqlite3.Connection, key: tuple[str, int], **fields) -> None:
    _, table, column = SOURCES[key[0]]
    db.execute(f"INSERT OR IGNORE INTO {table} ({column}, created_at) VALUES (?, ?)", (key[1], now_iso()))
    db.execute(f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in fields)} WHERE {column} = ?", (*fields.values(), key[1]))
    db.commit()


def read_picture(db: sqlite3.Connection, image: dict, company: str, lang: str, source: str = "offer", job: dict | None = None) -> dict:
    """The AI 分析 of a picture, saved; what it asks the user to do goes among the company's to-dos. -> the result."""
    es = source == "es"
    result, model = describe(company, image["name"], IMAGES_DIR / image["filename"], lang, ES_IMAGE_PROMPT if es else IMAGE_PROMPT)
    if job and job["cancel"].is_set():
        raise Cancelled
    _save(db, (source, image["id"]), result=json.dumps(result, ensure_ascii=False), model=model, error=None, created_at=now_iso())
    try:
        if not es:
            add_media_actions(image["offer_id"], image["id"], result["actions"], lang)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    return result


def transcript_of(db: sqlite3.Connection, key: tuple[str, int], image: dict, company: str, job: dict,
                  full: bool) -> tuple[list[dict], str, float]:
    """The saved transcript of a video, else (or with full) a new one, saved -> (transcript, language, duration)."""
    saved = saved_analysis(db, key[1], key[0])
    # an empty transcript (nothing recognized last time) is transcribed again rather than failing for good
    if full or saved is None or not saved["transcript"]:
        while not _transcribing.acquire(timeout=0.5):  # queued: a stop takes effect while it waits, too
            if job["cancel"].is_set():
                raise Cancelled
        try:
            transcript, language, duration = transcribe(IMAGES_DIR / image["filename"], job["model"], company, job)
        finally:
            _transcribing.release()
        # an earlier analysis stays until the new one is saved: a stop (or failure) in the AI step does not lose it
        _save(db, key, transcript=json.dumps(transcript, ensure_ascii=False), language=language, duration=duration,
              whisper_model=job["model"], error=None, **({} if transcript else {"result": None}))
    else:
        transcript, language, duration = saved["transcript"], saved["language"], saved["duration"]
    if not transcript:
        raise MediaError("media.no_speech")
    return transcript, language, duration


def _run(key: tuple[str, int], job: dict, lang: str, full: bool) -> None:
    source, image_id = key
    es = source == "es"  # 其他资料 of the entry sheet page: no company, no to-dos
    db = connect()
    try:
        image = fetch_media(db, image_id, source)
        company = "" if es else db.execute("SELECT company FROM offers WHERE id = ?", (image["offer_id"],)).fetchone()["company"]
        if image["mime"] in DOC_TYPES:  # only a 其他资料 file gets here (fetch_media)
            _stage(job, "document")
            text = extract(IMAGES_DIR / image["filename"], image["mime"])
            if not text:
                raise MediaError("media.doc_no_text")
            result, model = study(image["name"], text, lang)
            if job["cancel"].is_set():
                raise Cancelled
            _save(db, key, result=json.dumps(result, ensure_ascii=False), model=model, error=None, created_at=now_iso())
            return
        if is_image(image):
            _stage(job, "read")
            read_picture(db, image, company, lang, source, job)
            return
        transcript, language, duration = transcript_of(db, key, image, company, job, full)
        _stage(job, "analyze")
        result, model = summarize(company, image["name"], transcript, language, duration, lang, ES_PROMPT if es else PROMPT)
        if job["cancel"].is_set():  # stopped while the AI was answering: its answer is dropped
            raise Cancelled
        _save(db, key, result=json.dumps(result, ensure_ascii=False), model=model, error=None, created_at=now_iso())
        try:  # what the video asks the user to do goes among the company's to-dos (AI 分析 of the 消息 / 邮件 tabs)
            if not es:
                add_media_actions(image["offer_id"], image_id, result["actions"], lang)
        except Exception:  # noqa: BLE001  the analysis itself is saved; the to-dos are added again by the next run
            traceback.print_exc()
    except Cancelled:
        pass  # a transcript finished before stays
    except (MediaError, ResearchError, DocTextError) as e:
        _fail(db, key, {"code": e.code, "params": e.params})
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        _fail(db, key, {"code": "media.failed", "params": {"detail": str(e)[:300]}})
    finally:
        db.close()
        with _jobs_lock:
            _jobs.pop(key, None)


def _fail(db: sqlite3.Connection, key: tuple[str, int], error: dict) -> None:
    try:
        _save(db, key, error=json.dumps(error, ensure_ascii=False))
    except sqlite3.IntegrityError:
        pass  # the file was deleted meanwhile


def start(image_id: int, lang: str, full: bool, whisper_model: str, source: str = "offer", run=None,
          kind: str = "analysis") -> None:
    """run: what the background thread does (default _run, the AI 分析; interview.py passes its 面试评分), kind names it
    for the viewer. One run per file at a time, whichever it is: both may transcribe it."""
    key = (source, image_id)
    with _jobs_lock:
        if key in _jobs:
            raise HTTPException(409, detail={"code": "media.running"})
        job = _jobs[key] = {"stage": "queued", "progress": None, "model": whisper_model, "kind": kind,
                            "cancel": threading.Event()}
    threading.Thread(target=run or _run, args=(key, job, lang, full), daemon=True).start()


def cancel(image_id: int, source: str = "offer") -> None:
    """Stops the run of this file, if one is under way (it ends at the next segment; a model download is finished first;
    during the AI call the run ends when the answer comes, which is then dropped)."""
    with _jobs_lock:
        if job := _jobs.get((source, image_id)):
            job["cancel"].set()


# ---------- reading ----------

def fetch_media(db: sqlite3.Connection, image_id: int, source: str = "offer") -> dict:
    row = db.execute(f"SELECT * FROM {SOURCES[source][0]} WHERE id = ?", (image_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.image_not_found"})
    if row["mime"] not in MEDIA_TYPES and row["mime"] not in IMAGE_TYPES and not (source == "es" and row["mime"] in DOC_TYPES):
        raise HTTPException(415, detail={"code": "media.not_media"})
    return dict(row)


def saved_analysis(db: sqlite3.Connection, image_id: int, source: str = "offer") -> dict | None:
    _, table, column = SOURCES[source]
    row = db.execute(f"SELECT * FROM {table} WHERE {column} = ?", (image_id,)).fetchone()
    if row is None:
        return None
    out = dict(row)
    for key in ("transcript", "result", "error", "review", "review_error"):
        out[key] = json.loads(out[key]) if out[key] else None
    out.pop(column)
    return out


def read(db: sqlite3.Connection, image_id: int, source: str = "offer") -> dict:
    """{transcript, language, duration, whisper_model, result, model, error, created_at, review, review_model, review_error,
    review_at} as saved (all null before the first run; review* = the 面试评分 of interview.py) plus job: the run under way
    ({stage, progress, model, kind}) or null."""
    fetch_media(db, image_id, source)
    saved = saved_analysis(db, image_id, source) or dict.fromkeys(
        ("transcript", "language", "duration", "whisper_model", "result", "model", "error", "created_at",
         "review", "review_model", "review_error", "review_at"))
    return {**saved, "job": job_state(image_id, source)}


def media_notes(db: sqlite3.Connection, offer_id: int, chars: int = 5000) -> str:
    """What the analyzed videos and pictures of a company say, as prompt text for the other AI features (公司背调 reads it as first-hand
    material, 逆質問 as what the company said): kind, summary and key points of each, newest first, within chars."""
    rows = db.execute(
        "SELECT i.name, i.mime, a.result FROM media_analyses a JOIN offer_images i ON i.id = a.image_id"
        " WHERE i.offer_id = ? AND a.result IS NOT NULL ORDER BY a.created_at DESC", (offer_id,)).fetchall()
    parts, left = [], chars
    for r in rows:
        try:
            res = json.loads(r["result"])
        except json.JSONDecodeError:
            continue
        lines = [f"【{'图片' if r['mime'] in IMAGE_TYPES else '视频'}「{r['name'] or '-'}」" + (f" · {res.get('kind')}" if res.get("kind") else "") + f"】{res.get('summary', '')}"]
        lines += [(f"- [{p['time']}] " if p.get("time") else "- ") + f"{p.get('title', '')}：{p.get('detail', '')}" for p in res.get("points") or []]
        text = "\n".join(lines)[:left]
        parts.append(text)
        left -= len(text)
        if left <= 200:
            break
    return "\n\n".join(parts)


def es_notes(db: sqlite3.Connection, chars: int = 5000) -> str:
    """What the analyzed 其他资料 of the entry sheet page say, as prompt text for the AI that writes ES answers: kind,
    summary, key points and what the ES can use of each, newest first, within chars."""
    rows = db.execute(
        "SELECT f.name, a.result FROM es_file_analyses a JOIN es_files f ON f.id = a.file_id"
        " WHERE a.result IS NOT NULL ORDER BY a.created_at DESC").fetchall()
    parts, left = [], chars
    for r in rows:
        try:
            res = json.loads(r["result"])
        except json.JSONDecodeError:
            continue
        lines = [f"【「{r['name'] or '-'}」" + (f" · {res.get('kind')}" if res.get("kind") else "") + f"】{res.get('summary', '')}"]
        lines += [f"- {p.get('title', '')}：{p.get('detail', '')}" for p in res.get("points") or []]
        lines += [f"- ES 可用：{u}" for u in res.get("uses") or []]
        text = "\n".join(lines)[:left]
        parts.append(text)
        left -= len(text)
        if left <= 200:
            break
    return "\n\n".join(parts)


# ---------- routes ----------

@router.get("/images/{image_id}/analysis")
def read_analysis(image_id: int, db: sqlite3.Connection = Depends(get_db)):
    return read(db, image_id)


@router.post("/images/{image_id}/analyze", status_code=202)
def analyze(image_id: int, full: bool = False, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """Starts the analysis in the background (poll GET .../analysis): transcribes the file unless its transcript is saved
    already (full=true: always), then asks the AI. Nothing is sent anywhere but the transcript to the AI; a picture is
    sent to the AI itself."""
    fetch_media(db, image_id)
    start(image_id, lang, full, get_settings(db)["whisper_model"])
    return read(db, image_id)


@router.delete("/images/{image_id}/analyze")
def stop(image_id: int, db: sqlite3.Connection = Depends(get_db)):
    cancel(image_id)
    return read(db, image_id)
