"""Event handler (replaces the M2 echo stub): buttons and commands first, the model last."""

import asyncio
import logging
import re
import sqlite3
from collections import defaultdict

from app import actions, db, executor, limits
from app.agent import FAILED_TEXT, Agent, ToolContext
from app.buffer import BufferClient
from app.config import Settings
from app.gateway import InboundEvent, reply_text

log = logging.getLogger("agent.handler")

_BUTTON = re.compile(r"(approve|edit|cancel):(\d+)")
_YES = {"yes", "y", "approve", "approved", "go", "post it", "send it", "looks good", "do it"}
_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z ]", "", text.lower()).strip()


def make_handler(agent: Agent, buffer: BufferClient, site=None, github=None):
    async def handle(settings: Settings, conn: sqlite3.Connection, wa, ev: InboundEvent) -> None:
        # One message at a time per user, so a double tap or a quick follow-up can't interleave.
        async with _locks[ev.user.phone]:
            try:
                await _dispatch(settings, conn, wa, agent, buffer, site, github, ev)
            except Exception:
                log.exception("handler failed")
                await reply_text(conn, wa, ev.user, FAILED_TEXT)

    return handle


async def _dispatch(settings, conn, wa, agent, buffer, site, github, ev: InboundEvent) -> None:
    user = ev.user
    if ev.kind == "button":
        await _button(settings, conn, wa, buffer, site, github, ev)
        return
    if ev.kind == "text":
        word = _norm(ev.text or "")
        if word == "status":
            await reply_text(conn, wa, user, _status_text(conn, user.phone))
            return
        if word == "cancel all":
            n = actions.cancel_all(conn, user.phone)
            db.audit(conn, user.phone, "cancel_all", {"count": n})
            await reply_text(
                conn, wa, user, f"Cancelled {n} open draft(s)." if n else "Nothing was open."
            )
            return
        if word in _YES:
            awaiting = [
                a
                for a in actions.open_actions(conn, user.phone)
                if a["status"] == "AWAITING_APPROVAL"
            ]
            if len(awaiting) == 1:
                await executor.approve(
                    settings, conn, wa, buffer, user, awaiting[0]["id"], site, github
                )
                return
            if len(awaiting) > 1:
                await reply_text(
                    conn,
                    wa,
                    user,
                    "You have more than one draft waiting. Please tap Approve on the one you mean.",
                )
                return
            # nothing awaiting: "yes" may be an answer to a question, so let the model see it
    blocked = limits.check(conn, settings, user)
    if blocked:
        reason, text = blocked
        db.audit(conn, user.phone, "limit_hit", {"reason": reason})
        log.warning("model call blocked: %s", reason)
        await reply_text(conn, wa, user, text)
        return
    ctx = ToolContext(settings, conn, wa, user)
    result = await agent.run(ctx)
    if result.text:
        await reply_text(conn, wa, user, result.text)


async def _button(settings, conn, wa, buffer, site, github, ev: InboundEvent) -> None:
    user = ev.user
    m = _BUTTON.fullmatch(ev.button_id or "")
    if not m:
        await reply_text(conn, wa, user, "Sorry, I didn't recognise that button.")
        return
    verb, action_id = m.group(1), int(m.group(2))
    if verb == "approve":
        await executor.approve(settings, conn, wa, buffer, user, action_id, site, github)
        return
    a = actions.get(conn, action_id)
    if a is None or (a["user_phone"] != user.phone and user.role != "admin"):
        await reply_text(conn, wa, user, executor.STALE)
        return
    if verb == "cancel":
        ok = actions.transition(conn, action_id, actions.OPEN, "CANCELLED")
        if ok:
            db.audit(conn, user.phone, "cancelled", {"action_id": action_id})
        await reply_text(conn, wa, user, "Cancelled." if ok else executor.STALE)
    else:  # edit
        ok = actions.transition(conn, action_id, "AWAITING_APPROVAL", "DRAFTING")
        await reply_text(
            conn,
            wa,
            user,
            "Sure, what would you like to change?" if ok else executor.STALE,
        )


def _status_text(conn: sqlite3.Connection, phone: str) -> str:
    items = actions.open_actions(conn, phone)
    if not items:
        return "Nothing is pending."
    lines = ["Open drafts:"]
    for a in items:
        cap = (a["payload"].get("caption") or a["payload"].get("summary") or "")[:60]
        lines.append(f"#{a['id']} {a['kind']} - {a['status'].lower().replace('_', ' ')}: {cap}")
    return "\n".join(lines)
