"""Runs an approved action. The ONLY code that calls Buffer.

The model never reaches this module: it is called from the button/yes handler after a human
taps Approve, and it re-checks ownership, role and status itself (docs/10).
"""

import logging
import sqlite3
from pathlib import Path

from app import actions, channels, db
from app.buffer import BufferClient, BufferError
from app.config import Settings
from app.gateway import reply_text
from app.users import User

log = logging.getLogger("agent.executor")

STALE = "That draft is no longer active, so I haven't done anything. Send me a new request."


async def approve(
    settings: Settings,
    conn: sqlite3.Connection,
    wa,
    buffer: BufferClient,
    user: User,
    action_id: int,
) -> None:
    actions.expire_stale(conn)  # an approval tap after the 24h window must not run
    action = actions.get(conn, action_id)
    if action is None or (action["user_phone"] != user.phone and user.role != "admin"):
        await reply_text(conn, wa, user, STALE)
        return
    if not actions.can_approve(user.role, action["kind"]):
        db.audit(conn, user.phone, "approval_denied", {"action_id": action_id})
        await reply_text(conn, wa, user, "Only an admin can approve that.")
        return
    if action["kind"] != "social_post":
        await reply_text(conn, wa, user, "I can't run that kind of request yet.")
        return
    # Atomic: only one tap can win. A double tap or stale button gets False here.
    if not actions.transition(conn, action_id, "AWAITING_APPROVAL", "EXECUTING"):
        await reply_text(conn, wa, user, STALE)
        return
    db.audit(conn, user.phone, "approved", {"action_id": action_id, "kind": action["kind"]})
    try:
        await _post_social(settings, conn, wa, buffer, user, action_id, action["payload"])
    except Exception:
        log.exception("executor crashed")
        actions.transition(conn, action_id, "EXECUTING", "FAILED")
        db.audit(conn, user.phone, "execution_failed", {"action_id": action_id})
        await reply_text(
            conn,
            wa,
            user,
            "Sorry, something went wrong and nothing was confirmed. "
            "Please check Buffer before trying again.",
        )


async def _post_social(settings, conn, wa, buffer, user, action_id, payload) -> None:
    caption, media_id = payload["caption"], payload.get("media_id")
    media_kind, targets = payload.get("media_kind"), payload["channels"]

    asset_id = None
    if media_id is not None:
        row = conn.execute("SELECT path FROM media WHERE id=?", (media_id,)).fetchone()
        if row is None or not Path(row["path"]).is_file():
            actions.transition(conn, action_id, "EXECUTING", "FAILED")
            await reply_text(conn, wa, user, "I no longer have that file. Please send it again.")
            return
        try:
            asset_id = await buffer.upload_file(Path(row["path"]))  # once, reused per channel
        except BufferError as e:
            actions.transition(conn, action_id, "EXECUTING", "FAILED")
            db.audit(
                conn, user.phone, "execution_failed", {"action_id": action_id, "step": "upload"}
            )
            await reply_text(conn, wa, user, f"The upload to Buffer failed: {e}")
            return

    ok: list[str] = []
    failed: list[tuple[str, str]] = []
    for ch in targets:
        name = channels.label(ch, media_kind)
        try:
            post_id = await buffer.create_post(
                channel=ch,
                text=caption,
                asset_id=asset_id,
                media_kind=media_kind,
                draft=settings.buffer_save_to_draft,
            )
            _record(conn, action_id, ch, post_id, "created", None)
            ok.append(name)
        except BufferError as e:
            _record(conn, action_id, ch, None, "error", str(e))
            failed.append((name, str(e)))

    actions.transition(conn, action_id, "EXECUTING", "DONE" if ok else "FAILED")
    db.audit(
        conn,
        user.phone,
        "executed",
        {
            "action_id": action_id,
            "ok": [c for c in targets if channels.label(c, media_kind) in ok],
            "failed": len(failed),
            "draft_mode": settings.buffer_save_to_draft,
        },
    )
    await reply_text(conn, wa, user, _summary(settings.buffer_save_to_draft, ok, failed))


def _record(conn, action_id, channel, post_id, status, error) -> None:
    conn.execute(
        "INSERT INTO social_posts (action_id, channel, buffer_post_id, status, error, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (action_id, channel, post_id, status, error, db.iso(db.now())),
    )
    conn.commit()


def _summary(draft_mode: bool, ok: list[str], failed: list[tuple[str, str]]) -> str:
    lines = []
    if ok:
        joined = ", ".join(ok)
        if draft_mode:
            lines.append(f"Saved as drafts in Buffer (nothing was published): {joined}.")
        else:
            lines.append(f"Sent to Buffer to publish now: {joined}.")
    for name, err in failed:
        lines.append(f"Could not post to {name}: {err}")
    if failed and ok:
        lines.append("The others went through, so don't resend the whole post.")
    return "\n".join(lines)
