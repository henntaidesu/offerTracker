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
