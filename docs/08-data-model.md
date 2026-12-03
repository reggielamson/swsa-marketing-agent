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
- `audit_log` is append-only.
- Daily cleanup removes media past `delete_after` and old message bodies (default keep 90 days).
- Backups: see 09.
