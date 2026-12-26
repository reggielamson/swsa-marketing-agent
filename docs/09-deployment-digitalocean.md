# 09 - Deployment (DigitalOcean)

## Droplet
Ubuntu 24.04 LTS, Basic shared CPU, 1 GB RAM / 25 GB disk (~$6/month) is enough. Enable backups (extra ~20%) if you want whole-droplet snapshots; the SQLite backup below is the minimum.

## DNS
Point `agent.<yourdomain>` (A record) at the droplet IP. Meta requires HTTPS with a valid certificate for the webhook.

## Server setup
1. Create a non-root sudo user, disable password SSH login.
2. UFW: allow 22, 80, 443 only.
3. Install Docker and the compose plugin. Enable unattended security upgrades.

## Docker Compose
Services:
- `app`: the FastAPI app, `restart: unless-stopped`, env from `.env`, volume `./data:/data`, config mounted read-only.
- `caddy`: ports 80/443, `Caddyfile` with:
  - `reverse_proxy /webhook* app:8000`
  - `handle_path /media/* { root * /data/media; file_server }` (no directory listing)
  - automatic Let's Encrypt certificates.

Volumes persist `/data` (SQLite, media, site clone) and Caddy's certificate storage.

## Deploying updates
`git pull && docker compose build && docker compose up -d`. Single instance; brief downtime is acceptable. Meta retries failed webhooks, and dedupe prevents double processing.

## Logs and monitoring
- JSON logs to stdout; `docker compose logs`; Docker log rotation (`max-size: 10m`, `max-file: 5`).
- `/healthz` checked by an external uptime monitor (free tier of any uptime service).
- Alert to an admin WhatsApp number when the executor fails (within the 24h window only; otherwise log).

## Backups
`app/backup.py` takes an online copy with SQLite's backup API (safe while the app is running), verifies it (`integrity_check` plus the expected tables), stores it as `data/backups/agent-YYYY-MM-DD.db` as one self-contained file, and deletes copies older than `BACKUP_KEEP_DAYS` (14).

- Nightly cron on the droplet (3:15 am): `15 3 * * * cd ~/swsa-marketing-agent && scripts/backup.sh >> data/backup.log 2>&1`
- Restore: `scripts/restore.sh data/backups/agent-YYYY-MM-DD.db`. It verifies the file, asks for confirmation, stops the app, keeps the current database as `agent.db.pre-restore-<time>`, removes stale WAL files, swaps in the backup and starts the app.
- The copies live on the same droplet. Also turn on DigitalOcean droplet backups (about $1.20/month) or copy `data/backups` off the droplet, otherwise losing the droplet loses the backups too.
- Test a restore once before relying on it (see docs/13, M5).

## Health and monitoring
`GET /healthz` returns 200 `{"ok":true}` only if the database answers, otherwise 503. Docker uses it as the container healthcheck, and an external uptime monitor should poll `https://<host>/healthz` (Caddy already proxies it).

## Secrets
`.env` on the droplet with mode 600, never committed. Rotate the GitHub token and WhatsApp token on staff changes.

## Git access
Site repo is cloned over HTTPS using the PAT, or via a read/write deploy key stored in `/data/.ssh`. Either way the credential is scoped to the one repo.
