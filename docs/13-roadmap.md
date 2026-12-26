# 13 - Roadmap

## M0 - Accounts and infrastructure
- [ ] Meta Business account, developer app, WhatsApp product, test number, system-user token
- [ ] Google Voice number created (attempt production registration in M5)
- [ ] Buffer account with IG, FB, TikTok channels connected; API key; channel ids
- [ ] GitHub: `staging` branch, branch protection on `main`, fine-grained PAT, bot git identity
- [ ] Plesk: staging site deploying from `staging`
- [ ] DigitalOcean droplet, domain/DNS, Docker, firewall
- [ ] Anthropic API key with a spend limit

**Done when:** every credential in `.env.example` has a value.

## M1 - Spikes
- [x] Echo bot: message the test number, get a reply via a signed webhook over HTTPS
- [x] Buffer drafts to IG, FB, TikTok using a media URL served from the droplet
- [x] Update docs 02 and 05 with real field names and limits

**Done when:** an echo works and draft posts appear in Buffer for all three channels.

## M2 - Gateway
- [x] Webhook with signature check, dedupe, allowlist
- [x] SQLite schema, migrations
- [x] Media download and public serving
- [x] Outbound text, buttons, and media messages

**Done when:** an allowlisted user's text and video are stored, strangers are ignored, and tests in 12 pass.

## M3 - Agent and social flow
- [x] Agent loop, brand voice, prompt caching
- [x] `draft_social_post`, `request_approval`, state machine
- [x] Executor posting to Buffer with channel routing
- [x] Edit and cancel flows

**Done when:** from WhatsApp, a video post goes to IG, FB, and TikTok after Approve, and an image post goes to IG and FB only.

## M4 - Website flow
- [x] Site clone, sync, file tools
- [x] Guardrails (allowlist, size cap, secret scan, HTML sanity; no PHP/JS on this site)
- [x] Commit to `staging`, staging URL reply (built; live check pending)
- [x] PR to `main`, admin-only (built; live check pending)

- [x] Banner set/clear, new pages, image swaps (added in the M4 design)

**Done when:** a text change requested by chat appears on the Plesk staging site, and an admin-approved PR opens against `main`. (Code complete and tested with local git; the live run against the real repo is the remaining step.)

## M5 - Hardening and go-live
- [x] Retries (WhatsApp and Buffer), message/cost caps, user-facing limit messages
- [x] Backup/restore scripts, log rotation, container healthcheck, CI (tests + pip-audit) - built; cron, restore test and external uptime monitor still to do on the droplet
- [ ] Register the production number (Google Voice, fallback Twilio/Telnyx) and cut over
- [ ] Staff onboarding and a short how-to message

**Done when:** the production number is live with all staff using it and a backup restore has been tested.
