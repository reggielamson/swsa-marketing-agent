"""Store inbound WhatsApp media under a random public id (served by Caddy at /media/)."""

import secrets
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from app import db
from app.config import Settings
from app.whatsapp import MediaTooLarge

# mime type -> (kind, extension)
ALLOWED = {
    "image/jpeg": ("image", "jpg"),
    "image/png": ("image", "png"),
    "video/mp4": ("video", "mp4"),
    "video/3gpp": ("video", "3gp"),
}


class MediaRejected(Exception):
    """The file cannot be accepted. The message is safe to show to the user."""


@dataclass(frozen=True)
class StoredMedia:
    id: int
    public_id: str
    kind: str
    mime_type: str
    path: str
    url: str


def public_url(settings: Settings, public_id: str, ext: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/media/{public_id}.{ext}"


def _sniff_ok(path: Path, mime: str) -> bool:
    """Cheap magic-byte check so a mislabeled file is not stored as media."""
    with path.open("rb") as f:
        head = f.read(16)
    if mime == "image/jpeg":
        return head.startswith(b"\xff\xd8\xff")
    if mime == "image/png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    return head[4:8] == b"ftyp"  # mp4 / 3gp


async def store_inbound_media(
    settings: Settings,
    wa,
    conn: sqlite3.Connection,
    *,
    wa_media_id: str,
    expected_kind: str,
    user_phone: str,
) -> StoredMedia:
    info = await wa.get_media_info(wa_media_id)
    mime = str(info.get("mime_type", "")).split(";")[0].strip().lower()
    if mime not in ALLOWED or ALLOWED[mime][0] != expected_kind:
        raise MediaRejected("Sorry, I can only take JPEG or PNG images and MP4 videos.")
    kind, ext = ALLOWED[mime]
    too_big = MediaRejected("That file is too large for me to handle.")
    declared = info.get("file_size")
    if isinstance(declared, int) and declared > settings.media_max_bytes:
        raise too_big

    media_dir = Path(settings.media_dir)
    media_dir.mkdir(parents=True, exist_ok=True)
    public_id = secrets.token_hex(16)  # 32 chars
    final = media_dir / f"{public_id}.{ext}"
    part = media_dir / f"{public_id}.part"
    try:
        await wa.download(info["url"], part, settings.media_max_bytes)
    except MediaTooLarge:
        raise too_big from None
    if not _sniff_ok(part, mime):
        part.unlink(missing_ok=True)
        raise MediaRejected("That file doesn't look like a valid image or video.")
    part.rename(final)

    media_id = db.add_media(
        conn,
        public_id=public_id,
        kind=kind,
        mime_type=mime,
        path=str(final),
        uploaded_by=user_phone,
        retention_days=settings.media_retention_days,
    )
    return StoredMedia(
        media_id, public_id, kind, mime, str(final), public_url(settings, public_id, ext)
    )
