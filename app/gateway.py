"""Inbound pipeline: allowlist -> dedupe -> store -> handler. See docs/02, 07, 10."""

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from app import db
from app.config import Settings
from app.media import MediaRejected, StoredMedia, store_inbound_media
from app.users import User

log = logging.getLogger("agent.gateway")

UNSUPPORTED = "Sorry, I can only read text, images, videos and button taps for now."
MEDIA_FAILED = "Sorry, I couldn't download that file. Please try sending it again."


@dataclass
class InboundEvent:
    user: User
    kind: str  # text | image | video | button
    text: str | None = None  # text body, or media caption
    button_id: str | None = None
    media: StoredMedia | None = None


async def reply_text(conn: sqlite3.Connection, wa, user: User, text: str) -> None:
    try:
        await wa.send_text(user.phone, text)
    except Exception:
        log.exception("reply failed")
        return
    db.record_outbound(conn, user.phone, "text", text)


async def stub_handler(settings: Settings, conn: sqlite3.Connection, wa, ev: InboundEvent) -> None:
    """M2 placeholder: acknowledge. M3 replaces this with the agent loop."""
    if ev.kind == "text":
        await reply_text(conn, wa, ev.user, f"Echo: {ev.text}")
    elif ev.kind == "button":
        await reply_text(conn, wa, ev.user, f"Button: {ev.button_id}")
    else:
        await reply_text(conn, wa, ev.user, f"Got your {ev.kind}. Stored as {ev.media.url}")


async def handle_message(
    settings: Settings, wa, users: dict[str, User], msg: dict, handler=stub_handler
) -> None:
    """Process one inbound message dict from the webhook. Never raises."""
    try:
        with closing(db.connect(settings.database_path)) as conn:
            await _process(settings, conn, wa, users, msg, handler)
    except Exception:
        log.exception("failed to process inbound message")


async def _process(settings, conn, wa, users, msg, handler) -> None:
    sender = str(msg.get("from", ""))
    wa_id = msg.get("id")
    mtype = msg.get("type", "unknown")

    user = users.get(sender)
    if user is None:
        db.audit(conn, sender or "unknown", "rejected_sender", {"type": mtype})
        log.info("ignored message from non-allowlisted sender")
        return
    if not wa_id:
        return

    db.ensure_user(conn, user)
    text, button_id, media_ref, kind = None, None, None, None
    if mtype == "text":
        kind, text = "text", (msg.get("text") or {}).get("body", "")
    elif mtype in ("image", "video"):
        kind, media_ref = mtype, msg.get(mtype) or {}
        text = media_ref.get("caption")
    elif mtype == "interactive":
        reply = (msg.get("interactive") or {}).get("button_reply")
        if reply and reply.get("id"):
            kind, button_id = "button", reply["id"]

    row_id = db.record_inbound(conn, wa_id, user.phone, kind or mtype, text or button_id)
    if row_id is None:
        log.info("duplicate message skipped")
        return
    db.audit(conn, user.phone, "message_in", {"type": mtype})

    if kind is None:
        db.audit(conn, user.phone, "unsupported_type", {"type": mtype})
        await reply_text(conn, wa, user, UNSUPPORTED)
        return

    stored = None
    if media_ref is not None:
        try:
            stored = await store_inbound_media(
                settings,
                wa,
                conn,
                wa_media_id=media_ref.get("id", ""),
                expected_kind=kind,
                user_phone=user.phone,
            )
        except MediaRejected as e:
            db.audit(conn, user.phone, "media_rejected", {"kind": kind})
            await reply_text(conn, wa, user, str(e))
            return
        except Exception:
            log.exception("media download failed")
            db.audit(conn, user.phone, "media_failed", {"kind": kind})
            await reply_text(conn, wa, user, MEDIA_FAILED)
            return
        db.attach_media(conn, row_id, stored.id)
        db.audit(conn, user.phone, "media_stored", {"kind": kind, "media_id": stored.id})

    await handler(
        settings,
        conn,
        wa,
        InboundEvent(user=user, kind=kind, text=text, button_id=button_id, media=stored),
    )
