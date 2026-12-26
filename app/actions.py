"""pending_actions state machine (docs/07, 08). Every status change is one atomic UPDATE."""

import json
import sqlite3
from datetime import datetime, timedelta

from app import db

OPEN = ("DRAFTING", "AWAITING_APPROVAL")


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    d["payload"] = json.loads(d["payload"])
    return d


def create(
    conn: sqlite3.Connection, phone: str, kind: str, payload: dict, ttl_hours: int = 24
) -> int:
    t = db.now()
    cur = conn.execute(
        "INSERT INTO pending_actions (user_phone, kind, status, payload, created_at, updated_at,"
        " expires_at) VALUES (?,?,?,?,?,?,?)",
        (
            phone,
            kind,
            "DRAFTING",
            json.dumps(payload),
            db.iso(t),
            db.iso(t),
            db.iso(t + timedelta(hours=ttl_hours)),
        ),
    )
    conn.commit()
    return cur.lastrowid


def get(conn: sqlite3.Connection, action_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM pending_actions WHERE id=?", (action_id,)).fetchone())


def open_actions(conn: sqlite3.Connection, phone: str, kind: str | None = None) -> list[dict]:
    expire_stale(conn)
    sql = "SELECT * FROM pending_actions WHERE user_phone=? AND status IN (?,?)"
    args: list = [phone, *OPEN]
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    rows = conn.execute(sql + " ORDER BY id", args).fetchall()
    return [_row(r) for r in rows]


def revise(conn: sqlite3.Connection, action_id: int, payload: dict, ttl_hours: int = 24) -> bool:
    """Replace the payload of an open action and put it (back) in DRAFTING."""
    t = db.now()
    cur = conn.execute(
        "UPDATE pending_actions SET payload=?, status='DRAFTING', updated_at=?, expires_at=? "
        "WHERE id=? AND status IN ('DRAFTING','AWAITING_APPROVAL')",
        (json.dumps(payload), db.iso(t), db.iso(t + timedelta(hours=ttl_hours)), action_id),
    )
    conn.commit()
    return cur.rowcount == 1


def transition(
    conn: sqlite3.Connection,
    action_id: int,
    from_status: str | tuple[str, ...],
    to_status: str,
    ttl_hours: int | None = None,
) -> bool:
    """Atomically move an action between states. False means it was not in `from_status`
    (stale button, double tap, expired), and nothing changed."""
    froms = (from_status,) if isinstance(from_status, str) else tuple(from_status)
    t = db.now()
    expires = db.iso(t + timedelta(hours=ttl_hours)) if ttl_hours else None
    cur = conn.execute(
        f"UPDATE pending_actions SET status=?, updated_at=?, expires_at=COALESCE(?, expires_at) "
        f"WHERE id=? AND status IN ({','.join('?' * len(froms))})",
        (to_status, db.iso(t), expires, action_id, *froms),
    )
    conn.commit()
    return cur.rowcount == 1


def expire_stale(conn: sqlite3.Connection, at: datetime | None = None) -> int:
    cur = conn.execute(
        "UPDATE pending_actions SET status='CANCELLED', updated_at=? "
        "WHERE status IN ('DRAFTING','AWAITING_APPROVAL') AND expires_at < ?",
        (db.iso(db.now()), db.iso(at or db.now())),
    )
    conn.commit()
    return cur.rowcount


def cancel_all(conn: sqlite3.Connection, phone: str) -> int:
    cur = conn.execute(
        "UPDATE pending_actions SET status='CANCELLED', updated_at=? "
        "WHERE user_phone=? AND status IN ('DRAFTING','AWAITING_APPROVAL')",
        (db.iso(db.now()), phone),
    )
    conn.commit()
    return cur.rowcount


def can_approve(role: str, kind: str) -> bool:
    """Role checks live here, in code. site_pr is admin-only (docs/07)."""
    if kind == "site_pr":
        return role == "admin"
    return role in ("admin", "editor")
