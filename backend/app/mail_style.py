"""写信习惯: the AI learns how the user writes their mails and site messages, and writes for them that way.

What it learns from:
- every AI reply the user sent: what the AI wrote, the 微调 the user asked of it, and what actually went out
  (reply_samples) — what the user deleted, added or reworded is their preference;
- what the user wrote themselves: their sent mails (Gmail's 已发送 is read along with the inbox) and site messages.
A learning run (one AI call) turns this into a short list of rules (settings mail_style) that the user can read and change on
the settings page; the next run keeps their changes. With mail_style_auto it runs by itself: once there is something to learn
from and no rules yet, and then after every LEARN_EVERY replies sent.
When the AI writes (outbox.draft_reply / revise) it gets the rules, and the user's own latest mails as examples of tone.
"""
import json
import re
import sqlite3
import threading
import traceback

from fastapi import APIRouter, Depends

from .database import connect, get_db, get_settings, now_iso, save_settings
from .research import ResearchError, _chat, model_name

router = APIRouter(prefix="/api/mail-style")

META = "mail_style_meta"  # settings key: {learned_at, samples, mails, error} of the last learning run
LEARN_EVERY = 3  # replies sent since the last run that start a new one
PAIRS = 12  # AI draft -> sent pairs a run reads, the newest
OWN_MAILS = 12  # mails written by the user a run reads
OWN_MESSAGES = 8
OWN_CHARS = 900
EXAMPLES = 2  # the user's own mails shown with each draft
LANG_NAMES = {"zh": "中文", "en": "English", "ja": "日本語"}

LEARN_PROMPT = """你是求职者的代笔助手。请从下面的材料里总结求职者写邮件和招聘网站站内消息的习惯，以后代写时照着写。
材料：
- 「现有的习惯」：上次总结的规则，其中可能有求职者亲手改过、加上的条目——保留它们，除非新材料明确相反。
- 「AI 草稿 → 实际发出」：AI 写的草稿、求职者要求 AI 做的修改、求职者最终发出的版本。重点看求职者删掉、加上、换掉了什么，这就是习惯。
- 「求职者亲手发出的邮件 / 站内消息」：看宛名、开头问候、自我介绍、敬语程度、段落和长短、结尾、署名、日期时间的写法、常用说法。
规则：
- 最多 15 条，每条一句具体、可以照做的规则，带上求职者习惯用的原话（如「开头写『お世話になっております。〇〇大学の〇〇です。』」「日期写成『12月18日（金）』」「不用『させていただきます』」「正文控制在 3〜5 行」）。
- 只写材料里看得出来的习惯，不写泛泛的商务礼仪；不写某一家公司、某个日程之类的具体事实；不写电话、邮箱等联系方式。
- 邮件和站内消息习惯不同时，在规则前标「邮件：」或「消息：」。
- 用{lang}写规则的说明部分（引用的原话保持原文）。
只输出一个 JSON 对象：{{"rules": ["规则1", "规则2"]}}"""


def strip_signature(text: str) -> str:
    """The text without the signature put under it ('-- ' and what follows, as Gmail writes it)."""
    return (text or "").replace("\r\n", "\n").split("\n-- \n")[0].strip()


def own_mails(db: sqlite3.Connection, limit: int, offer_id: int | None = None) -> list[str]:
    """The newest mails the user sent (those to offer_id's company first), without quotes and signature."""
    from .outbox import own_text  # outbox imports this module

    rows = db.execute("SELECT subject, body FROM emails WHERE sent = 1 AND excluded = 0 AND body != ''"
                      " ORDER BY COALESCE(offer_id = ?, 0) DESC, sent_at DESC LIMIT ?", (offer_id, limit * 2)).fetchall()
    out = []
    for r in rows:
        text = strip_signature(own_text(r["body"]))
        if len(text) >= 20:
            out.append(f"主题：{r['subject']}\n{text[:OWN_CHARS]}")
        if len(out) >= limit:
            break
    return out


def own_messages(db: sqlite3.Connection, limit: int, offer_id: int | None = None) -> list[str]:
    rows = db.execute("SELECT body FROM messages WHERE direction = 'out' AND body != ''"
                      " ORDER BY COALESCE(offer_id = ?, 0) DESC, sent_at DESC LIMIT ?", (offer_id, limit)).fetchall()
    return [strip_signature(r["body"])[:OWN_CHARS] for r in rows if len(r["body"].strip()) >= 10]


# ---------- writing with the habits ----------

def style_prompt(db: sqlite3.Connection) -> str:
    """The rules for the system prompt of a draft or revision ('' when none were learned or written)."""
    rules = [line.strip(" -・•\t") for line in get_settings(db)["mail_style"].splitlines() if line.strip(" -・•\t")]
    if not rules:
        return ""
    return ("\n- 求职者的写信习惯（从求职者以前的修改和亲手写的邮件学来的，照着写；和上面的格式要求冲突时以这里为准，"
            "但不要编造事实、用「〇〇」占位等规则仍然有效）：\n" + "\n".join(f"  · {r}" for r in rules))


def example_part(db: sqlite3.Connection, offer_id: int, kind: str) -> str:
    """A few things the user wrote themselves, for the AI to match their tone ('' when there are none)."""
    items = own_mails(db, EXAMPLES, offer_id) if kind == "mail" else own_messages(db, EXAMPLES, offer_id)
    if not items:
        return ""
    what = "邮件" if kind == "mail" else "站内消息"
    return (f"求职者以前亲手发出的{what}（只学语气、长短、格式和习惯用语，不要照抄内容）：\n\n"
            + "\n\n".join(f"【例 {i + 1}】\n{t}" for i, t in enumerate(items)))


# ---------- learning ----------

def record_sample(db: sqlite3.Connection, offer_id: int | None, kind: str, ai: dict, final: str) -> None:
    """An AI reply that went out: what the AI wrote, the changes asked of it, what was sent. The caller commits."""
    draft = strip_signature(ai.get("draft") or "")
    if draft:
        db.execute("INSERT INTO reply_samples (offer_id, kind, ai_draft, tunes, final, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                   (offer_id, kind, draft, json.dumps(ai.get("tunes") or [], ensure_ascii=False), strip_signature(final), now_iso()))


def material(db: sqlite3.Connection) -> dict:
    return {"pending": db.execute("SELECT COUNT(*) FROM reply_samples WHERE learned = 0").fetchone()[0],
            "samples": db.execute("SELECT COUNT(*) FROM reply_samples").fetchone()[0],
            "mails": db.execute("SELECT COUNT(*) FROM emails WHERE sent = 1 AND excluded = 0 AND body != ''").fetchone()[0]}


def learn_input(db: sqlite3.Connection) -> tuple[str, list[int], int]:
    """What a learning run reads: (the text for the AI, the samples in it, how many own mails / messages)."""
    current = get_settings(db)["mail_style"].strip()
    pairs = db.execute("SELECT * FROM reply_samples ORDER BY id DESC LIMIT ?", (PAIRS,)).fetchall()
    mails, messages = own_mails(db, OWN_MAILS), own_messages(db, OWN_MESSAGES)
    parts = [f"现有的习惯：\n{current}" if current else "现有的习惯：（还没有）"]
    for i, r in enumerate(reversed(pairs)):
        tunes = json.loads(r["tunes"] or "[]")
        parts.append(f"【AI 草稿 → 实际发出 {i + 1} · {'邮件' if r['kind'] == 'mail' else '站内消息'}】\nAI 草稿：\n{r['ai_draft'][:2500]}\n\n"
                     + (f"求职者要求 AI 做的修改：{'；'.join(tunes)}\n\n" if tunes else "")
                     + f"实际发出：\n{r['final'][:2500]}")
    parts += [f"【求职者亲手发出的邮件 {i + 1}】\n{t}" for i, t in enumerate(mails)]
    parts += [f"【求职者亲手发出的站内消息 {i + 1}】\n{t}" for i, t in enumerate(messages)]
    return "\n\n".join(parts), [r["id"] for r in pairs], len(mails) + len(messages)


class Learning:
    """One learning run at a time, in the background."""

    def __init__(self):
        self._lock = threading.Lock()
        self.running = False

    def start(self) -> bool:
        with self._lock:
            if self.running:
                return False
            self.running = True
        threading.Thread(target=self._run, name="mail-style", daemon=True).start()
        return True

    def _run(self) -> None:
        db = connect()
        try:
            from .auto_ai import LANG, stored  # auto_ai imports analyze, which is not to be loaded with this module

            text, ids, own = learn_input(db)
            meta = {"learned_at": now_iso(), "samples": len(ids), "mails": own, "error": None}
            if not ids and not own:
                meta["error"] = {"code": "style.nothing", "params": {}}
            else:
                lang = LANG_NAMES.get(stored(db, LANG) or "zh", "中文")
                try:
                    result = _chat([{"role": "system", "content": LEARN_PROMPT.format(lang=lang)}, {"role": "user", "content": text}],
                                   model_name(), temperature=0.2)
                    # one rule per line: a line break the AI put inside one (a quoted 宛名 …) becomes ' / '
                    rules = [re.sub(r"\s*\n\s*", " / ", str(r).strip()) for r in result.get("rules") or [] if str(r).strip()]
                    if rules:
                        save_settings(db, {"mail_style": "\n".join(rules[:15])})
                        db.executemany("UPDATE reply_samples SET learned = 1 WHERE id = ?", [(i,) for i in ids])
                    else:
                        meta["error"] = {"code": "style.empty", "params": {}}
                except ResearchError as e:
                    meta["error"] = {"code": e.code, "params": e.params}
            save_settings(db, {META: meta})
            db.commit()
        except Exception as e:  # noqa: BLE001  the page learns the run is over, with why
            traceback.print_exc()
            try:
                save_settings(db, {META: {"learned_at": now_iso(), "error": {"code": "style.failed", "params": {"error": str(e)}}}})
                db.commit()
            except sqlite3.Error:
                pass
        finally:
            db.close()
            self.running = False


learning = Learning()


def learn_soon() -> None:
    """With 自动学习 on: learns when there is something to learn from and no rules yet, or LEARN_EVERY replies were sent
    since the last run."""
    db = connect()
    try:
        settings = get_settings(db)
        if not settings["mail_style_auto"]:
            return
        m = material(db)
        if (not settings["mail_style"].strip() and (m["samples"] or m["mails"] >= 3)) or m["pending"] >= LEARN_EVERY:
            learning.start()
    except Exception:  # noqa: BLE001  learning is a bonus: whatever went wrong must not touch the send / fetch it follows
        traceback.print_exc()
    finally:
        db.close()


def status(db: sqlite3.Connection) -> dict:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (META,)).fetchone()
    return {"running": learning.running, "meta": json.loads(row["value"]) if row else None, **material(db)}


@router.get("")
def get_status(db: sqlite3.Connection = Depends(get_db)):
    """How far the learning is: the last run (when, from how much, why it failed), whether one runs, what there is to learn
    from. The rules themselves are the setting mail_style."""
    return status(db)


@router.post("/learn", status_code=202)
def learn_now(db: sqlite3.Connection = Depends(get_db)):
    """立即学习: a learning run now, from everything there is."""
    learning.start()
    return status(db)
