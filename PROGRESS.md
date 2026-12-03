# Progress

Living status file. Update it at the end of every working session. **Never put secret values here**, only whether they exist.

## Current milestone
**M0 - Accounts and infrastructure** (steps: [docs/15-m0-setup-checklist.md](docs/15-m0-setup-checklist.md))

## Next action
Start step 0 (password manager, shared email), then kick off the slow items: Meta business verification, Google Voice, DNS.

## How to resume
Start a new Claude Code session in this repo and say: **"continue M0"**. Claude should read this file and `docs/15-m0-setup-checklist.md`, then pick up at "Next action".

## Status by step
Legend: `todo` / `in progress` / `waiting` (blocked on an outside party) / `done`

| Step | Item | Status | Notes |
|---|---|--------|---|
| 0 | Password manager, shared email, admins chosen | done   | Using LastPass (folder: "SWSA Marketing Agent") |
| 1 | Anthropic API key + spend limit | done   | Spend limit set to $20/month |
| 2 | Domain, agent hostname, staging URL | in progress   | Domain owned. Agent hostname: agents.reggielamson.com (DNS done). Staging URL: https://staging.swsa.org |
| 3 | DigitalOcean droplet + DNS record | done   | Droplet up (Ubuntu 24.04). IP: 157.245.0.169. Non-root user: reggielamson, Docker working. Verified: ufw active (22/80/443), root + password SSH login disabled. DNS: agents.reggielamson.com -> 157.245.0.169 resolves. Done. |
| 4 | Meta app, test number, system-user token | in progress   | All four WhatsApp credentials obtained. "Try It Out" done. Permanent token verified with scripts/test-whatsapp-send.sh (hello_world delivered). Waiting on business verification (Meta). Webhook setup deferred to M1. Optional: add more recipient phones |
| 5 | Google Voice number | done   | Number obtained (stored in LastPass, not in this repo). Checked via wa.me: not on WhatsApp. Still to do: set a monthly "use the number" reminder. Registration with Meta happens in M5 |
| 6 | Buffer channels + API key + channel ids | done   | Obtained via scripts/get-buffer-ids.sh |
| 7 | GitHub staging branch, protection, token | done   | Token expiry: (add date here) |
| 8 | Plesk staging deploy from `staging` | done   | Confirmed manually: push to `staging` deploys to https://staging.swsa.org |
| 9 | Staff list + brand voice drafts | todo   | |

## Credentials obtained (yes/no only)
| Env var | Have it? |
|---|----------|
| `ANTHROPIC_API_KEY` | yes      |
| `PUBLIC_BASE_URL` | yes      |
| `STAGING_URL` | yes      |
| `WHATSAPP_PHONE_NUMBER_ID` | yes      | 1441709902369869
| `WHATSAPP_ACCESS_TOKEN` | yes      |
| `WHATSAPP_APP_SECRET` | yes      |
| `WHATSAPP_VERIFY_TOKEN` | yes      |
| `BUFFER_API_KEY` | yes      |
| `BUFFER_ORGANIZATION_ID` | yes      |
| `BUFFER_CHANNEL_INSTAGRAM` | yes      |
| `BUFFER_CHANNEL_FACEBOOK` | yes      |
| `BUFFER_CHANNEL_TIKTOK` | yes      |
| `GITHUB_REPO` | yes      |
| `GITHUB_TOKEN` | yes      |

## Decisions made
- Python + FastAPI; official WhatsApp Cloud API; Buffer GraphQL API for posting.
- Always confirm in WhatsApp before posting or pushing.
- Website: HTML/JS/PHP in GitHub; agent pushes to `staging`, then PR to `main`; Plesk handles deploys.
- Development on Meta's free test number; production number is Google Voice with Twilio/Telnyx as fallback.

## Open questions / blockers
- (none yet)

## Session log
| Date | What happened |
|---|---|
| 2026-12-03 | Specs written (docs 00-14) and committed. M0 checklist and this file created. |
| 2026-12-03 | LastPass chosen. Meta business verification submitted; Meta app and test number created. Google Voice in progress. |
