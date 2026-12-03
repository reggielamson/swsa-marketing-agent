#!/usr/bin/env bash
# Sends Meta's hello_world template to verify WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID.
# Usage: scripts/test-whatsapp-send.sh <recipient-number>   (digits only, with country code, no +)
#    or: TEST_TO=15555550100 scripts/test-whatsapp-send.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${ROOT}/.env"

[[ -f "$ENV_FILE" ]] || { echo "Missing ${ENV_FILE}" >&2; exit 1; }
set -a; source "$ENV_FILE"; set +a

TO="${1:-${TEST_TO:-}}"
[[ "$TO" =~ ^[0-9]{8,15}$ ]] || { echo "Usage: $0 <recipient number, digits only with country code>" >&2; exit 1; }

for var in WHATSAPP_ACCESS_TOKEN WHATSAPP_PHONE_NUMBER_ID; do
  [[ -n "${!var:-}" ]] || { echo "${var} is not set in .env" >&2; exit 1; }
done

URL="https://graph.facebook.com/${WHATSAPP_GRAPH_VERSION:-v21.0}/${WHATSAPP_PHONE_NUMBER_ID}/messages"
BODY=$(printf '{"messaging_product":"whatsapp","to":"%s","type":"template","template":{"name":"hello_world","language":{"code":"en_US"}}}' "$TO")

RESPONSE=$(curl -sS -w '\n%{http_code}' -X POST "$URL" \
  -H "Authorization: Bearer ${WHATSAPP_ACCESS_TOKEN}" \
  -H "Content-Type: application/json" \
  -d "$BODY")

STATUS="${RESPONSE##*$'\n'}"
JSON="${RESPONSE%$'\n'*}"

echo "HTTP ${STATUS}"
echo "$JSON"

if [[ "$STATUS" == 2* ]]; then
  echo "OK: message accepted. Check the phone for the Hello World message."
else
  echo "FAILED. See error codes in the troubleshooting list." >&2
  exit 1
fi
