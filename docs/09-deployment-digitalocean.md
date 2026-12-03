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
Nightly cron: `sqlite3 /data/agent.db ".backup /data/backups/agent-$(date +%F).db"`, keep 14 days, and copy off the droplet (DigitalOcean Spaces or droplet snapshots).

## Secrets
`.env` on the droplet with mode 600, never committed. Rotate the GitHub token and WhatsApp token on staff changes.

## Git access
Site repo is cloned over HTTPS using the PAT, or via a read/write deploy key stored in `/data/.ssh`. Either way the credential is scoped to the one repo.
