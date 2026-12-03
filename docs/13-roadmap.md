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
- [ ] Echo bot: message the test number, get a reply via a signed webhook over HTTPS
- [ ] Buffer drafts to IG, FB, TikTok using a media URL served from the droplet
- [ ] Update docs 02 and 05 with real field names and limits

**Done when:** an echo works and draft posts appear in Buffer for all three channels.

## M2 - Gateway
- [ ] Webhook with signature check, dedupe, allowlist
- [ ] SQLite schema, migrations
- [ ] Media download and public serving
- [ ] Outbound text, buttons, and media messages

**Done when:** an allowlisted user's text and video are stored, strangers are ignored, and tests in 12 pass.

## M3 - Agent and social flow
- [ ] Agent loop, brand voice, prompt caching
- [ ] `draft_social_post`, `request_approval`, state machine
- [ ] Executor posting to Buffer with channel routing
- [ ] Edit and cancel flows

**Done when:** from WhatsApp, a video post goes to IG, FB, and TikTok after Approve, and an image post goes to IG and FB only.

## M4 - Website flow
- [ ] Site clone, sync, file tools
- [ ] Guardrails and syntax checks
- [ ] Commit to `staging`, staging URL reply
- [ ] PR to `main`, admin-only

**Done when:** a text change requested by chat appears on the Plesk staging site, and an admin-approved PR opens against `main`.

## M5 - Hardening and go-live
- [ ] Retries, rate/cost caps, error messages
- [ ] Backups, log rotation, uptime monitor
- [ ] Register the production number (Google Voice, fallback Twilio/Telnyx) and cut over
- [ ] Staff onboarding and a short how-to message

**Done when:** the production number is live with all staff using it and a backup restore has been tested.
