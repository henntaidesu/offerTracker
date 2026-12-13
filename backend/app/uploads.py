"""Uploaded files kept in IMAGES_DIR: the images / videos / documents of an offer (main.upload_image) and the 其他资料 of
the entry sheet page (es_files.py). The DB only keeps their file names."""
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

from fastapi import HTTPException, Request, Response
from fastapi.responses import FileResponse

from .database import IMAGES_DIR
from .doctext import DOC_TYPES
from .media import IMAGE_TYPES, MEDIA_MAX_BYTES, MEDIA_TYPES

IMAGE_MAX_BYTES = 20 * 1024 * 1024
DOC_MAX_BYTES = 200 * 1024 * 1024


def upload_mime(request: Request) -> str:
    return request.headers.get("content-type", "").split(";")[0].strip().lower()


def upload_rule(mime: str) -> tuple[str, int, dict] | None:
    """(extension, size limit, the error when larger) of an accepted type; None = not accepted."""
    if mime in IMAGE_TYPES:
        return IMAGE_TYPES[mime], IMAGE_MAX_BYTES, {"code": "errors.image_too_large", "params": {"mb": IMAGE_MAX_BYTES // 1024 // 1024}}
    if mime in MEDIA_TYPES:
        return MEDIA_TYPES[mime], MEDIA_MAX_BYTES, {"code": "errors.media_too_large", "params": {"gb": MEDIA_MAX_BYTES // 1024 ** 3}}
    if mime in DOC_TYPES:
        return DOC_TYPES[mime], DOC_MAX_BYTES, {"code": "errors.doc_too_large", "params": {"mb": DOC_MAX_BYTES // 1024 // 1024}}
    return None


async def receive(request: Request, rule: tuple[str, int, dict]) -> tuple[str, int]:
    """Writes the raw request body to IMAGES_DIR as it comes in (a video can be a few GB): (file name, size)."""
    ext, limit, too_large = rule
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    filename = uuid.uuid4().hex + ext
    file, size = IMAGES_DIR / filename, 0
    try:
        with file.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, detail=too_large)
                f.write(chunk)
        if not size:
            raise HTTPException(422, detail={"code": "errors.image_empty"})
    except BaseException:  # too large, empty, or the upload broke off: nothing half-written is kept
        file.unlink(missing_ok=True)
        raise
    return filename, size


# the documents the page edits itself (superdoc / univer, frontend/src/components/OfficeEditor.vue)
EDITABLE = {"application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


async def replace(request: Request, db: sqlite3.Connection, table: str, row: dict) -> None:
    """Saves an edited .docx / .xlsx (the raw body, of the file's own type) over the stored one: written to a new file
    first, so a broken upload leaves the old one as it was; the old file is then removed."""
    if row["mime"] not in EDITABLE or upload_mime(request) != row["mime"]:
        raise HTTPException(415, detail={"code": "errors.not_editable"})
    filename, size = await receive(request, upload_rule(row["mime"]))
    db.execute(f"UPDATE {table} SET filename = ?, size = ? WHERE id = ?", (filename, size, row["id"]))
    db.commit()
    try:
        (IMAGES_DIR / row["filename"]).unlink(missing_ok=True)
    except PermissionError:
        pass  # Windows: the old file is still open in Word / Excel; the row points at the new one, the old one stays behind


def stored_file(row: dict) -> Path:
    file = IMAGES_DIR / row["filename"]
    if not file.is_file():
        raise HTTPException(404, detail={"code": "errors.image_not_found"})
    return file


def serve(row: dict, download: bool) -> FileResponse:
    """The file itself, shown in the browser (a PDF in its viewer, a text as text) under its own name; download=true saves it."""
    file = stored_file(row)
    mime = row["mime"]
    if mime.startswith("text/"):  # shown as plain text; a .csv / .md would otherwise be downloaded
        mime = "text/plain; charset=utf-8"
    # a document can be edited on the page (replace), so the browser asks again each time (a 304 while it is the same)
    cache = "private, no-cache" if row["mime"] in DOC_TYPES else "private, max-age=31536000, immutable"
    return FileResponse(file, media_type=mime, filename=row["name"] or None, content_disposition_type="attachment" if download else "inline",
                        headers={"Cache-Control": cache})


def open_local(request: Request, row: dict) -> Response:
    """Opens the file with this computer's own program (Word, Excel, ...). Only from this computer: on another device of
    the network it would open on this one, where nobody is looking."""
    if request.client is None or request.client.host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(403, detail={"code": "errors.open_local_only"})
    file = stored_file(row)
    if sys.platform == "win32":
        os.startfile(file)  # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(file)])  # noqa: S603
    return Response(status_code=204)
