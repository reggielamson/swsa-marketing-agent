#!/usr/bin/env bash
# Nightly SQLite backup. Run on the droplet from the repo directory (see docs/09).
# Cron example (3:15 am):  15 3 * * * cd ~/swsa-marketing-agent && scripts/backup.sh >> data/backup.log 2>&1
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
echo "[$(date -u +%FT%TZ)] backup start"
docker compose exec -T app python -m app.backup create
ls -1 data/backups | tail -n 5
