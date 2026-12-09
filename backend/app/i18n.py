"""Output language of the AI: settings.locale, picked on the first-run screen and changed only on the settings page.
The interface language is switched separately and only sent as Accept-Language; it counts only before setup."""
from fastapi import Request

from .database import connect, get_settings

LANGS = ("zh", "en", "ja")


def parse_lang(header: str | None) -> str:
    for part in (header or "").split(","):
        tag = part.split(";")[0].strip()[:2].lower()
        if tag in LANGS:
            return tag
    return "zh"


def fixed_lang() -> str | None:
    """settings.locale: the AI output language, None before setup."""
    conn = connect()
    try:
        return get_settings(conn)["locale"]
    finally:
        conn.close()


def get_lang(request: Request) -> str:
    """FastAPI dependency: `lang: str = Depends(get_lang)`. The AI language from settings, not the interface language."""
    return fixed_lang() or parse_lang(request.headers.get("accept-language"))


# Closing rule of a system prompt: the prompts are written in Chinese (and their examples are Chinese), so a model told only
# "日本語で書く" in one line tends to slip back into Chinese. This is put last, where it weighs most.
OUTPUT_RULE = {
    "zh": "",
    "en": "\n\n[Output language] Write every user-facing text value (summary, title, detail, note, reason, waiting, points, "
          "tips, questions' notes and the like) in natural English, even though the instructions and examples above are in "
          "Chinese. Do not answer in Chinese. Keep JSON keys, enumerated values (type / kind / priority ...), URL markers and "
          "verbatim quotes of the source (quote) exactly as they are.",
    "ja": "\n\n【出力言語】上の指示や例は中国語で書かれていますが、利用者に表示する文字列（summary、title、detail、note、reason、"
          "waiting、要点、注意点、質問の備考など）はすべて自然な日本語で書いてください。中国語（簡体字・中国語の言い回し）は"
          "一切使わないでください。JSON のキー、列挙値（type / kind / priority など）、URL の標記、原文からの逐語引用（quote）は"
          "そのまま残してください。",
}


def output_rule(lang: str) -> str:
    return OUTPUT_RULE.get(lang, "")
