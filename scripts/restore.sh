#!/usr/bin/env bash
# Restore the agent database from a backup. Stops the app, replaces the DB, starts the app.
# The current database is kept next to it as agent.db.pre-restore-<timestamp>.
# Usage: scripts/restore.sh data/backups/agent-2026-12-26.db
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
FILE="${1:?usage: scripts/restore.sh data/backups/agent-YYYY-MM-DD.db}"
[[ -f "$FILE" ]] || { echo "No such file: $FILE" >&2; exit 1; }
# Path of the same file inside the container (./data is mounted at /data).
INSIDE="/data/${FILE#data/}"
echo "Checking the backup first..."
docker compose run --rm --no-deps app python -m app.backup verify "$INSIDE"
read -r -p "Replace the live database with $FILE? [y/N] " ok
[[ "$ok" == "y" || "$ok" == "Y" ]] || { echo "Cancelled."; exit 1; }
docker compose stop app
docker compose run --rm --no-deps app python -m app.backup restore "$INSIDE"
docker compose start app
echo "Done. Check: docker compose logs --tail=20 app"
