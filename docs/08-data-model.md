# 08 - Data Model (SQLite)

WAL mode, foreign keys on. Timestamps are UTC ISO-8601 text.

```sql
CREATE TABLE users (
  phone        TEXT PRIMARY KEY,      -- E.164 without '+', matches WhatsApp wa_id
  name         TEXT NOT NULL,
  role         TEXT NOT NULL CHECK (role IN ('admin','editor')),
  created_at   TEXT NOT NULL
);

CREATE TABLE messages (
  id           INTEGER PRIMARY KEY,
  wa_message_id TEXT UNIQUE,          -- dedupe key for inbound; NULL for outbound
  user_phone   TEXT NOT NULL REFERENCES users(phone),
  direction    TEXT NOT NULL CHECK (direction IN ('in','out')),
  type         TEXT NOT NULL,         -- text, image, video, interactive
  body         TEXT,
  media_id     INTEGER REFERENCES media(id),
  created_at   TEXT NOT NULL
);

CREATE TABLE media (
  id           INTEGER PRIMARY KEY,
  public_id    TEXT UNIQUE NOT NULL,  -- random 32 chars, used in the URL
  kind         TEXT NOT NULL CHECK (kind IN ('image','video')),
  mime_type    TEXT NOT NULL,
  path         TEXT NOT NULL,
  uploaded_by  TEXT NOT NULL REFERENCES users(phone),
  created_at   TEXT NOT NULL,
  delete_after TEXT NOT NULL
);

CREATE TABLE pending_actions (
  id           INTEGER PRIMARY KEY,
  user_phone   TEXT NOT NULL REFERENCES users(phone),
  kind         TEXT NOT NULL CHECK (kind IN ('social_post','site_commit','site_pr')),
  status       TEXT NOT NULL CHECK (status IN
                 ('DRAFTING','AWAITING_APPROVAL','EXECUTING','DONE','CANCELLED','FAILED')),
  payload      TEXT NOT NULL,         -- JSON: caption, media ids, diff, etc.
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  expires_at   TEXT
);

CREATE TABLE social_posts (
  id           INTEGER PRIMARY KEY,
  action_id    INTEGER NOT NULL REFERENCES pending_actions(id),
  channel      TEXT NOT NULL CHECK (channel IN ('instagram','facebook','tiktok')),
  buffer_post_id TEXT,
  status       TEXT NOT NULL,         -- created, scheduled, published, error
  error        TEXT,
  created_at   TEXT NOT NULL
);

CREATE TABLE website_changes (
  id           INTEGER PRIMARY KEY,
  action_id    INTEGER NOT NULL REFERENCES pending_actions(id),
  commit_sha   TEXT,
  pr_url       TEXT,
  files        TEXT NOT NULL,         -- JSON list
  created_at   TEXT NOT NULL
);

CREATE TABLE audit_log (
  id           INTEGER PRIMARY KEY,
  at           TEXT NOT NULL,
  actor        TEXT NOT NULL,         -- phone or 'system'
  event        TEXT NOT NULL,         -- message_in, action_created, approved, executed, rejected_sender, ...
  detail       TEXT                   -- JSON, no secrets
);
```

## Rules
- Inbound dedupe: insert into `messages` with `wa_message_id`; a unique-constraint failure means skip.
- Status changes happen in a transaction with `UPDATE ... WHERE id=? AND status=?` so double-taps cannot run an action twice.
- `audit_log` is append-only, enforced by SQLite triggers that abort UPDATE and DELETE. Never put secrets or message bodies in `detail`.
- Schema changes are migrations: append a script to `MIGRATIONS` in `app/db.py`; `PRAGMA user_version` tracks the applied count. `app.main` applies them at startup.
- `users` is a mirror of `config/users.yaml` (the source of truth), upserted when an allowlisted user messages, so foreign keys work. Strangers never get a row.
- Daily cleanup (a background task started with the app, plus at startup) deletes media files and rows past `delete_after` and blanks message bodies older than `MESSAGE_RETENTION_DAYS` (90). Message rows are kept, not deleted, so dedupe keeps working.
- Backups: see 09.

## usage (schema v2)
One row per Claude API response: `at`, `user_phone`, `model`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `cost_usd` (an estimate from the `PRICE_*` settings). Read by `app/limits.py` for the daily and monthly caps.
