"""Company logos for the offer list.

The sync stores the address of each company's logo (offers.logo). The first request for a logo downloads it, shrinks it to a
small PNG and keeps that in data/logos, so the list never pulls an original again (TechOffer's company images are several MB).
"""
import io
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from .database import DB_PATH, connect

try:
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse a decompression bomb
except ImportError:  # without Pillow there is no thumbnail: the list falls back to the letter avatars
    Image = None

LOGOS_DIR = DB_PATH.parent / "logos"
SIZE = 96  # px, the longer side; the list shows a logo at up to 40 px
MAX_BYTES = 40 * 1024 * 1024  # an original bigger than this is not taken
RETRY_AFTER = 3600  # a logo that could not be fetched is not tried again for an hour
# hosts that refuse a request without the user's logged-in session (HTTP 403): their logos come from the sync, which reads
# them through the logged-in browser (store_logo); the server never asks these hosts itself
SESSION_ONLY_HOSTS = ("image.offerbox.jp",)
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def cached_logo(offer_id: int) -> Path:
    return LOGOS_DIR / f"{offer_id}.png"


def forget_logo(offer_id: int) -> None:
    """Drops the thumbnail (and the note that it could not be fetched): the logo address changed, or the offer is gone."""
    cached_logo(offer_id).unlink(missing_ok=True)
    (LOGOS_DIR / f"{offer_id}.miss").unlink(missing_ok=True)


def download(url: str) -> bytes:
    if urlparse(url).scheme not in ("http", "https"):  # urllib would also open file:// and ftp://
        raise ValueError("not a web address")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as res:
        data = res.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("too big")
    return data


def shrink(data: bytes) -> bytes:
    im = Image.open(io.BytesIO(data))
    im.draft("RGB", (SIZE * 2, SIZE * 2))  # a JPEG is decoded at a fraction of its size (no-op for other formats)
    im = ImageOps.exif_transpose(im).convert("RGBA")
    im.thumbnail((SIZE, SIZE), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()


def load_logo(offer_id: int) -> Path | None:
    """The thumbnail of an offer's logo, made first if need be; None when it has no logo or the logo cannot be had."""
    file = cached_logo(offer_id)
    if file.exists():
        return file
    if Image is None:
        return None
    miss = LOGOS_DIR / f"{offer_id}.miss"
    if miss.exists() and time.time() - miss.stat().st_mtime < RETRY_AFTER:
        return None
    db = connect()
    try:
        row = db.execute("SELECT logo FROM offers WHERE id = ?", (offer_id,)).fetchone()
    finally:
        db.close()
    if row is None or not row["logo"] or urlparse(row["logo"]).hostname in SESSION_ONLY_HOSTS:
        return None
    try:
        data = download(row["logo"])
    except Exception:  # noqa: BLE001  offline, an address that refuses us
        LOGOS_DIR.mkdir(parents=True, exist_ok=True)
        miss.touch()
        return None
    return file if store_logo(offer_id, data) else None


def store_logo(offer_id: int, data: bytes) -> bool:
    """Makes the thumbnail of an offer's logo from the image bytes and keeps it; False when they are not an image."""
    if Image is None:
        return False
    LOGOS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        png = shrink(data)
    except Exception:  # noqa: BLE001  a page instead of an image, a format Pillow cannot read
        (LOGOS_DIR / f"{offer_id}.miss").touch()
        return False
    file = cached_logo(offer_id)
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(png)
    tmp.replace(file)
    (LOGOS_DIR / f"{offer_id}.miss").unlink(missing_ok=True)
    return True
