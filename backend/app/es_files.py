"""其他资料 of the entry sheet page: images, videos and documents kept for filling in entry sheets (成绩证明、证件照、简历 PDF, …),
shared by every company rather than tied to one offer. Stored like the offer images (uploads.py), video / audio too; images,
videos and audio get the same AI 分析 as the offer images (media.py, source "es"), with an ES-oriented prompt."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from .database import IMAGES_DIR, get_db, get_settings, now_iso
from .i18n import get_lang
from .media import cancel as cancel_media
from .media import fetch_media, read, start
from .uploads import open_local, receive, replace, serve, upload_mime, upload_rule

router = APIRouter(prefix="/api/es-files")


def fetch_file(db: sqlite3.Connection, file_id: int) -> dict:
    row = db.execute("SELECT * FROM es_files WHERE id = ?", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.image_not_found"})
    return dict(row)


def file_list(db: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in db.execute(
        "SELECT f.id, f.name, f.mime, f.size, f.created_at, a.result IS NOT NULL AS analyzed FROM es_files f"
        " LEFT JOIN es_file_analyses a ON a.file_id = f.id ORDER BY f.id")]


@router.get("")
def list_files(db: sqlite3.Connection = Depends(get_db)):
    return file_list(db)


@router.post("", status_code=201)
async def upload_file(request: Request, name: str = "", db: sqlite3.Connection = Depends(get_db)):
    """The body is the raw image, video, audio or document (Content-Type = its type); answers with the whole list."""
    mime = upload_mime(request)
    rule = upload_rule(mime)
    if rule is None:
        raise HTTPException(415, detail={"code": "errors.image_type"})
    filename, size = await receive(request, rule)
    db.execute(
        "INSERT INTO es_files (filename, name, mime, size, created_at) VALUES (?, ?, ?, ?, ?)",
        (filename, name[:255], mime, size, now_iso()),
    )
    db.commit()
    return file_list(db)


@router.get("/{file_id}")
def get_file(file_id: int, download: bool = False, db: sqlite3.Connection = Depends(get_db)):
    return serve(fetch_file(db, file_id), download)


@router.put("/{file_id}/content")
async def save_content(file_id: int, request: Request, db: sqlite3.Connection = Depends(get_db)):
    """A .docx / .xlsx edited on the page: the raw file replaces the stored one; answers with the whole list."""
    await replace(request, db, "es_files", fetch_file(db, file_id))
    return file_list(db)


@router.post("/{file_id}/open", status_code=204)
def open_file(file_id: int, request: Request, db: sqlite3.Connection = Depends(get_db)):
    return open_local(request, fetch_file(db, file_id))


@router.delete("/{file_id}", status_code=204)
def delete_file(file_id: int, db: sqlite3.Connection = Depends(get_db)):
    file = fetch_file(db, file_id)
    cancel_media(file_id, "es")  # an AI 分析 under way stops
    db.execute("DELETE FROM es_files WHERE id = ?", (file_id,))
    db.commit()
    try:
        (IMAGES_DIR / file["filename"]).unlink(missing_ok=True)
    except PermissionError:
        pass  # Windows: the file is open in another program; the row is gone, the file stays behind
    return Response(status_code=204)


@router.get("/{file_id}/analysis")
def read_analysis(file_id: int, db: sqlite3.Connection = Depends(get_db)):
    return read(db, file_id, "es")


@router.post("/{file_id}/analyze", status_code=202)
def analyze(file_id: int, full: bool = False, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """Starts the AI 分析 in the background (poll GET .../analysis), as media.analyze does for the offer images."""
    fetch_media(db, file_id, "es")
    start(file_id, lang, full, get_settings(db)["whisper_model"], "es")
    return read(db, file_id, "es")


@router.delete("/{file_id}/analyze")
def stop(file_id: int, db: sqlite3.Connection = Depends(get_db)):
    cancel_media(file_id, "es")
    return read(db, file_id, "es")
