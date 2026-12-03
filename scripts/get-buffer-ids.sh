#!/usr/bin/env bash
# Looks up your Buffer organization id and the Instagram / Facebook / TikTok channel ids,
# then prints lines you can paste into .env. It never prints the API key and never edits .env.
#
# Usage: scripts/get-buffer-ids.sh
# Needs BUFFER_API_KEY in .env. If you have several organizations, also set BUFFER_ORGANIZATION_ID.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${ROOT}/.env"
API="https://api.buffer.com"

[[ -f "$ENV_FILE" ]] || { echo "Missing ${ENV_FILE}" >&2; exit 1; }
set -a; source "$ENV_FILE"; set +a
[[ -n "${BUFFER_API_KEY:-}" ]] || { echo "BUFFER_API_KEY is not set in .env" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }

gql() {
  local body
  body=$(python3 -c 'import json,sys; print(json.dumps({"query": sys.argv[1]}))' "$1")
  curl -sS -X POST "$API" \
    -H "Authorization: Bearer ${BUFFER_API_KEY}" \
    -H "Content-Type: application/json" \
    -d "$body"
}

# Parses a GraphQL response. Prints errors and exits 2 if any, otherwise prints
# tab-separated rows: for orgs "id<TAB>name", for channels "id<TAB>service<TAB>name".
parse() {
  KIND="$1" JSON="$2" python3 - <<'PY'
import json, os, sys
raw = os.environ["JSON"]
try:
    data = json.loads(raw)
except ValueError:
    sys.stderr.write("Unexpected (non-JSON) response from Buffer:\n" + raw[:500] + "\n")
    sys.exit(2)
if data.get("errors"):
    for e in data["errors"]:
        sys.stderr.write("Buffer error: " + str(e.get("message", e)) + "\n")
    sys.exit(2)
d = data.get("data") or {}
if os.environ["KIND"] == "orgs":
    for o in (d.get("account") or {}).get("organizations") or []:
        print("%s\t%s" % (o["id"], o.get("name", "")))
else:
    for c in d.get("channels") or []:
        print("%s\t%s\t%s" % (c["id"], c.get("service", ""), c.get("name", "")))
PY
}

# 1. Organization id
ORG_ID="${BUFFER_ORGANIZATION_ID:-}"
if [[ -z "$ORG_ID" ]]; then
  ORGS=$(parse orgs "$(gql 'query GetOrganizations { account { organizations { id name } } }')") || exit 1
  COUNT=$(printf '%s\n' "$ORGS" | grep -c . || true)
  if [[ "$COUNT" -eq 0 ]]; then
    echo "No organizations returned. Check that the API key is valid." >&2; exit 1
  elif [[ "$COUNT" -gt 1 ]]; then
    echo "Several organizations found. Set BUFFER_ORGANIZATION_ID in .env to one of these and re-run:" >&2
    printf '%s\n' "$ORGS" | awk -F'\t' '{printf "  %s  (%s)\n", $1, $2}' >&2
    exit 1
  fi
  ORG_ID=$(printf '%s\n' "$ORGS" | cut -f1)
fi

# 2. Channels
CHANNELS=$(parse channels "$(gql "query GetChannels { channels(input: { organizationId: \"${ORG_ID}\" }) { id name service } }")") || exit 1
[[ -n "$CHANNELS" ]] || { echo "No channels returned for organization ${ORG_ID}." >&2; exit 1; }

echo "Channels found:"
printf '%s\n' "$CHANNELS" | awk -F'\t' '{printf "  %-10s %-26s %s\n", $2, $1, $3}'
echo
echo "# Paste into .env:"
echo "BUFFER_ORGANIZATION_ID=${ORG_ID}"
for svc in instagram facebook tiktok; do
  MATCHES=$(printf '%s\n' "$CHANNELS" | awk -F'\t' -v s="$svc" 'tolower($2)==s {print $1}')
  N=$(printf '%s\n' "$MATCHES" | grep -c . || true)
  VAR="BUFFER_CHANNEL_$(printf '%s' "$svc" | tr '[:lower:]' '[:upper:]')"
  if [[ "$N" -eq 1 ]]; then
    echo "${VAR}=${MATCHES}"
  elif [[ "$N" -eq 0 ]]; then
    echo "# ${VAR}=   <-- no ${svc} channel found; connect it in Buffer"
  else
    echo "# ${VAR}=   <-- ${N} ${svc} channels found, pick one from the list above"
  fi
done
