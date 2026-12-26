"""SQLite access: schema/migrations (docs/08), message dedupe, media rows, audit log, cleanup."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.users import User

SCHEMA_V1 = """
CREATE TABLE users (
  phone        TEXT PRIMARY KEY,
  name         TEXT NOT NULL,
  role         TEXT NOT NULL CHECK (role IN ('admin','editor')),
  created_at   TEXT NOT NULL
);
CREATE TABLE media (
  id           INTEGER PRIMARY KEY,
  public_id    TEXT UNIQUE NOT NULL,
  kind         TEXT NOT NULL CHECK (kind IN ('image','video')),
  mime_type    TEXT NOT NULL,
  path         TEXT NOT NULL,
  uploaded_by  TEXT NOT NULL REFERENCES users(phone),
  created_at   TEXT NOT NULL,
  delete_after TEXT NOT NULL
);
CREATE TABLE messages (
  id            INTEGER PRIMARY KEY,
  wa_message_id TEXT UNIQUE,
  user_phone    TEXT NOT NULL REFERENCES users(phone),
  direction     TEXT NOT NULL CHECK (direction IN ('in','out')),
  type          TEXT NOT NULL,
  body          TEXT,
  media_id      INTEGER REFERENCES media(id),
  created_at    TEXT NOT NULL
);
CREATE TABLE pending_actions (
  id           INTEGER PRIMARY KEY,
  user_phone   TEXT NOT NULL REFERENCES users(phone),
  kind         TEXT NOT NULL CHECK (kind IN ('social_post','site_commit','site_pr')),
  status       TEXT NOT NULL CHECK (status IN
                 ('DRAFTING','AWAITING_APPROVAL','EXECUTING','DONE','CANCELLED','FAILED')),
  payload      TEXT NOT NULL,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  expires_at   TEXT
);
CREATE TABLE social_posts (
  id             INTEGER PRIMARY KEY,
  action_id      INTEGER NOT NULL REFERENCES pending_actions(id),
  channel        TEXT NOT NULL CHECK (channel IN ('instagram','facebook','tiktok')),
  buffer_post_id TEXT,
  status         TEXT NOT NULL,
  error          TEXT,
  created_at     TEXT NOT NULL
);
CREATE TABLE website_changes (
  id          INTEGER PRIMARY KEY,
  action_id   INTEGER NOT NULL REFERENCES pending_actions(id),
  commit_sha  TEXT,
  pr_url      TEXT,
  files       TEXT NOT NULL,
  created_at  TEXT NOT NULL
);
CREATE TABLE audit_log (
  id     INTEGER PRIMARY KEY,
  at     TEXT NOT NULL,
  actor  TEXT NOT NULL,
  event  TEXT NOT NULL,
  detail TEXT
);
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
  BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
  BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
"""

SCHEMA_V2 = """
CREATE TABLE usage (
  id                 INTEGER PRIMARY KEY,
  at                 TEXT NOT NULL,
  user_phone         TEXT NOT NULL REFERENCES users(phone),
  model              TEXT,
  input_tokens       INTEGER NOT NULL DEFAULT 0,
  output_tokens      INTEGER NOT NULL DEFAULT 0,
  cache_read_tokens  INTEGER NOT NULL DEFAULT 0,
  cache_write_tokens INTEGER NOT NULL DEFAULT 0,
  cost_usd           REAL NOT NULL DEFAULT 0
);
CREATE INDEX usage_at ON usage(at);
"""

# Append new migrations to the end; the index + 1 is the PRAGMA user_version.
MIGRATIONS = [SCHEMA_V1, SCHEMA_V2]


def now() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init(path: str | Path) -> None:
    """Create the database if needed and apply any pending migrations."""
    conn = connect(path)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for i, script in enumerate(MIGRATIONS[version:], start=version + 1):
            conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version={i};\nCOMMIT;")
    finally:
        conn.close()


def ensure_user(conn: sqlite3.Connection, user: User) -> None:
    """Mirror an allowlisted user into the DB (needed for foreign keys). users.yaml is the source."""
    conn.execute(
        "INSERT INTO users (phone, name, role, created_at) VALUES (?,?,?,?) "
        "ON CONFLICT(phone) DO UPDATE SET name=excluded.name, role=excluded.role",
        (user.phone, user.name, user.role, iso(now())),
    )
    conn.commit()


def audit(conn: sqlite3.Connection, actor: str, event: str, detail: dict | None = None) -> None:
    """Append to the audit log. Never put secrets or message bodies in `detail`."""
    conn.execute(
        "INSERT INTO audit_log (at, actor, event, detail) VALUES (?,?,?,?)",
        (iso(now()), actor, event, json.dumps(detail) if detail else None),
    )
    conn.commit()


def record_inbound(
    conn: sqlite3.Connection, wa_message_id: str, phone: str, type_: str, body: str | None
) -> int | None:
    """Store an inbound message. Returns its row id, or None if this wa_message_id was seen."""
    try:
        cur = conn.execute(
            "INSERT INTO messages (wa_message_id, user_phone, direction, type, body, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (wa_message_id, phone, "in", type_, body, iso(now())),
        )
    except sqlite3.IntegrityError:
        conn.rollback()
        return None
    conn.commit()
    return cur.lastrowid


def record_outbound(
    conn: sqlite3.Connection, phone: str, type_: str, body: str | None, media_id: int | None = None
) -> int:
    cur = conn.execute(
        "INSERT INTO messages (user_phone, direction, type, body, media_id, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (phone, "out", type_, body, media_id, iso(now())),
    )
    conn.commit()
    return cur.lastrowid


def add_media(
    conn: sqlite3.Connection,
    *,
    public_id: str,
    kind: str,
    mime_type: str,
    path: str,
    uploaded_by: str,
    retention_days: int,
) -> int:
    created = now()
    cur = conn.execute(
        "INSERT INTO media (public_id, kind, mime_type, path, uploaded_by, created_at, delete_after)"
        " VALUES (?,?,?,?,?,?,?)",
        (
            public_id,
            kind,
            mime_type,
            path,
            uploaded_by,
            iso(created),
            iso(created + timedelta(days=retention_days)),
        ),
    )
    conn.commit()
    return cur.lastrowid


def attach_media(conn: sqlite3.Connection, message_id: int, media_id: int) -> None:
    conn.execute("UPDATE messages SET media_id=? WHERE id=?", (media_id, message_id))
    conn.commit()


def cleanup(conn: sqlite3.Connection, message_retention_days: int, at: datetime | None = None):
    """Delete expired media files/rows and blank old message bodies.

    Message rows are kept (blanked, not deleted) so inbound dedupe keeps working.
    """
    at = at or now()
    expired = conn.execute(
        "SELECT id, path FROM media WHERE delete_after < ?", (iso(at),)
    ).fetchall()
    for row in expired:
        Path(row["path"]).unlink(missing_ok=True)
        conn.execute("UPDATE messages SET media_id=NULL WHERE media_id=?", (row["id"],))
        conn.execute("DELETE FROM media WHERE id=?", (row["id"],))
    cutoff = iso(at - timedelta(days=message_retention_days))
    cur = conn.execute(
        "UPDATE messages SET body=NULL WHERE created_at < ? AND body IS NOT NULL", (cutoff,)
    )
    conn.commit()
    return {"media_deleted": len(expired), "bodies_purged": cur.rowcount}
