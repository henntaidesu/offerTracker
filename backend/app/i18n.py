"""Output language of the request: the first supported tag in Accept-Language (zh / en / ja), default zh."""
from fastapi import Request

LANGS = ("zh", "en", "ja")


def parse_lang(header: str | None) -> str:
    for part in (header or "").split(","):
        tag = part.split(";")[0].strip()[:2].lower()
        if tag in LANGS:
            return tag
    return "zh"


def get_lang(request: Request) -> str:
    """FastAPI dependency: `lang: str = Depends(get_lang)`."""
    return parse_lang(request.headers.get("accept-language"))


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
