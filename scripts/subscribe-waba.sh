#!/usr/bin/env bash
# Checks whether the Meta app is subscribed to your WhatsApp Business Account (WABA)
# and subscribes it if not. Never prints the access token.
#
# Usage: scripts/subscribe-waba.sh <WABA_ID>
# WABA id: Meta app > WhatsApp > API Setup ("WhatsApp Business Account ID").
# Needs WHATSAPP_ACCESS_TOKEN (and optionally WHATSAPP_GRAPH_VERSION) in .env.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${ROOT}/.env"
WABA_ID="${1:-}"

[[ -n "$WABA_ID" ]] || { echo "Usage: $0 <WABA_ID>" >&2; exit 1; }
[[ -f "$ENV_FILE" ]] || { echo "Missing ${ENV_FILE}" >&2; exit 1; }
set -a; source "$ENV_FILE"; set +a
[[ -n "${WHATSAPP_ACCESS_TOKEN:-}" ]] || { echo "WHATSAPP_ACCESS_TOKEN is not set in .env" >&2; exit 1; }

URL="https://graph.facebook.com/${WHATSAPP_GRAPH_VERSION:-v21.0}/${WABA_ID}/subscribed_apps"
AUTH="Authorization: Bearer ${WHATSAPP_ACCESS_TOKEN}"

echo "Current subscriptions:"
curl -sS "$URL" -H "$AUTH"
echo
echo
echo "Subscribing app to WABA ${WABA_ID}:"
curl -sS -X POST "$URL" -H "$AUTH"
echo
echo
echo "Subscriptions now:"
curl -sS "$URL" -H "$AUTH"
echo
