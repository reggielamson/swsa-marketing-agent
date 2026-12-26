"""Usage recording and the cost/abuse caps (docs/10, 14). Checked before every model call."""

import sqlite3
from datetime import datetime, timedelta

from app import db
from app.config import Settings
from app.users import User

MESSAGE_CAP_TEXT = (
    "You've reached today's message limit, so I can't draft anything more right now. "
    "It resets within 24 hours, or ask an admin."
)
COST_CAP_TEXT = (
    "I've reached my usage limit for now, so I can't draft right now. "
    "Please try again later, or ask an admin."
)


def estimate_cost(settings: Settings, usage) -> float:
    """Estimated USD for one API response's usage (None-safe, works on SDK objects)."""

    def n(name: str) -> int:
        v = getattr(usage, name, None)
        return v if isinstance(v, int) else 0

    return (
        n("input_tokens") * settings.price_input_per_mtok
        + n("output_tokens") * settings.price_output_per_mtok
        + n("cache_read_input_tokens") * settings.price_cache_read_per_mtok
        + n("cache_creation_input_tokens") * settings.price_cache_write_per_mtok
    ) / 1_000_000


def record_usage(
    conn: sqlite3.Connection, settings: Settings, phone: str, model: str | None, usage
) -> float:
    if usage is None:
        return 0.0
    cost = estimate_cost(settings, usage)

    def n(name: str) -> int:
        v = getattr(usage, name, None)
        return v if isinstance(v, int) else 0

    conn.execute(
        "INSERT INTO usage (at, user_phone, model, input_tokens, output_tokens, cache_read_tokens,"
        " cache_write_tokens, cost_usd) VALUES (?,?,?,?,?,?,?,?)",
        (
            db.iso(db.now()),
            phone,
            model,
            n("input_tokens"),
            n("output_tokens"),
            n("cache_read_input_tokens"),
            n("cache_creation_input_tokens"),
            cost,
        ),
    )
    conn.commit()
    return cost


def spend_since(conn: sqlite3.Connection, since: datetime) -> float:
    row = conn.execute(
        "SELECT COALESCE(SUM(cost_usd), 0) FROM usage WHERE at >= ?", (db.iso(since),)
    ).fetchone()
    return float(row[0])


def messages_since(conn: sqlite3.Connection, phone: str, since: datetime) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM messages WHERE user_phone=? AND direction='in' AND created_at >= ?",
        (phone, db.iso(since)),
    ).fetchone()
    return int(row[0])


def check(
    conn: sqlite3.Connection, settings: Settings, user: User, at: datetime | None = None
) -> tuple[str, str] | None:
    """Return (reason, user_message) if this user must not trigger a model call now, else None."""
    at = at or db.now()
    if messages_since(conn, user.phone, at - timedelta(hours=24)) > settings.daily_message_cap:
        return "message_cap", MESSAGE_CAP_TEXT
    if spend_since(conn, at - timedelta(hours=24)) >= settings.daily_cost_cap_usd:
        return "daily_cost_cap", COST_CAP_TEXT
    month_start = at.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if spend_since(conn, month_start) >= settings.monthly_cost_cap_usd:
        return "monthly_cost_cap", COST_CAP_TEXT
    return None
