# Progress
Living status file. Update it at the end of every working session. **Never put secret values here**, only whether they exist.
## Current milestone
**M3 done**: deployed and verified live 2026-12-26 (video -> draft -> Approve -> 3 Buffer drafts). Buffer is in DRAFTS-only mode. Next: choose between tuning/going live, M5 hardening, or M4. M0 checklist: [docs/15-m0-setup-checklist.md](docs/15-m0-setup-checklist.md)
## Next action
**M5 hardening is deployed.** Verified live: backup and restore tested successfully; `/healthz` works (HEAD and GET) and an UptimeRobot monitor is set up. Message/cost caps, WhatsApp retries, CI are in (cdd920a).
1. Done and confirmed by you: nightly backup cron installed, DigitalOcean droplet backups on, Anthropic console monthly spend limit set, GitHub Actions green.
2. Real-publish test passed (text-only post to Facebook, 2026-12-26; post deleted, droplet reverted to drafts only). Set `BUFFER_SAVE_TO_DRAFT=false` in the droplet .env (then `docker compose up -d --force-recreate app`) when staff should post for real. Not yet tested live: a real publish with video to Instagram and TikTok.
3. Rest of M5: production number cutover (Google Voice / Meta business verification), staff onboarding and a how-to message, real staff in `users.yaml`.
4. M4: website flow **code complete on branch `m4-website-flow`** (330 tests, whole-branch review fixed). Remaining: merge, deploy, then live check on the droplet (trivial text change -> Approve -> staging link; banner set/clear; admin PR approval, closed unmerged). Docker build with git is unverified.
Left over from M0 (none block): Google Voice monthly reminder, Meta business verification (waiting on Meta), GITHUB token expiry date, check STAGING_URL in the droplet .env is not a placeholder.
## How to resume
Start a new Claude Code session in this repo and say: **"continue M1"**. Claude should read this file and `docs/13-roadmap.md`, then pick up at "Next action".
## Status by step
Legend: `todo` / `in progress` / `waiting` (blocked on an outside party) / `done`
| Step | Item | Status | Notes |
|---|---|--------|---|
| 0 | Password manager, shared email, admins chosen | done   | Using LastPass (folder: "SWSA Marketing Agent") |
| 1 | Anthropic API key + spend limit | done   | Spend limit set to $20/month |
| 2 | Domain, agent hostname, staging URL | in progress   | Domain owned. Agent hostname: agents.reggielamson.com (DNS done). Staging URL: https://staging.swsa.org |
| 3 | DigitalOcean droplet + DNS record | done   | Droplet up (Ubuntu 24.04). IP: 157.245.0.169. Non-root user: reggielamson, Docker working. Verified: ufw active (22/80/443), root + password SSH login disabled. DNS: agents.reggielamson.com -> 157.245.0.169 resolves. Done. |
| 4 | Meta app, test number, system-user token | in progress   | All four WhatsApp credentials obtained. "Try It Out" done. Permanent token verified with scripts/test-whatsapp-send.sh (hello_world delivered). Webhook set and working. Production number registered (Google Voice); app published so real inbound messages arrive. Business verification still pending (Meta). Optional: add more recipient phones |
| 5 | Google Voice number | done   | Number obtained (stored in LastPass, not in this repo). Checked via wa.me: not on WhatsApp. Still to do: set a monthly "use the number" reminder. Registered with Meta on 2026-12-04 and working for echo |
| 6 | Buffer channels + API key + channel ids | done   | Obtained via scripts/get-buffer-ids.sh |
| 7 | GitHub staging branch, protection, token | done   | Token expiry: (add date here) |
| 8 | Plesk staging deploy from `staging` | done   | Confirmed manually: push to `staging` deploys to https://staging.swsa.org |
| 9 | Staff list + brand voice drafts | in progress   | users.yaml has Reggie only (enough for now). Brand voice still needed before M3 |
## Credentials obtained (yes/no only)
| Env var | Have it? |
|---|----------|
| `ANTHROPIC_API_KEY` | yes      |
| `PUBLIC_BASE_URL` | yes      |
| `STAGING_URL` | yes      |
| `WHATSAPP_PHONE_NUMBER_ID` | yes      | now the production (Google Voice) number id; stored in .env only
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
- `config/users.yaml` stays out of git (gitignored); only `users.example.yaml` is committed; real file lives on the droplet and the app fails fast if it is missing or invalid.
- Message rows are never deleted by retention (bodies are blanked) so inbound dedupe keeps working; `audit_log` is append-only via SQLite triggers.
- Buffer media: upload bytes to Buffer, attach by asset id (no public URL needed at publish time). One upload, one `createPost` per channel.
- Python + FastAPI; official WhatsApp Cloud API; Buffer GraphQL API for posting.
- Always confirm in WhatsApp before posting or pushing.
- Website: HTML/JS/PHP in GitHub; agent pushes to `staging`, then PR to `main`; Plesk handles deploys.
- Development on Meta's free test number; production number is Google Voice with Twilio/Telnyx as fallback.
## Open questions / blockers
- Python tooling: defaulted to uv in Docker + local .venv with pip (confirm or change).
- Meta business verification pending (may limit messaging volume to new contacts).
## Session log
| Date | What happened |
|---|---|
| 2026-12-03 | Specs written (docs 00-14) and committed. M0 checklist and this file created. |
| 2026-12-03 | LastPass chosen. Meta business verification submitted; Meta app and test number created. Google Voice in progress. |
| 2026-12-03 | Completed M0 steps 0-3, 6-8: WhatsApp credentials (token verified with scripts/test-whatsapp-send.sh), droplet hardened with Docker, DNS for agents.reggielamson.com, Anthropic key ($20 limit), Buffer ids (scripts/get-buffer-ids.sh), GitHub staging + token, Plesk staging confirmed. Google Voice number obtained and confirmed not on WhatsApp. Committed as 6398005. Stopped before starting M1. |
| 2026-12-04 | M1 echo bot built (app/, tests/, Docker, Caddy) with defaults uv + Docker; tests pass. Pinned opentelemetry-api<1.46 because fastapi 0.165 is incompatible with 1.46. Not deployed; Buffer spike not started. |
| 2026-12-04 | Deployed echo bot to droplet; fixed A record typo (was 157.245.0.16, should be .169); healthz OK over HTTPS. Meta webhook + echo test pending. |
| 2026-12-04 | Registered Google Voice number with Meta, switched WHATSAPP_PHONE_NUMBER_ID, echo confirmed end to end. Added scripts/subscribe-waba.sh. App must be published for real inbound webhooks. |
| 2026-12-25 | Buffer spike done: generated cartoon test clip, uploaded to Buffer (key has assets:write), created draft Reels for IG/FB and a draft for TikTok, read back metadata. Added scripts/buffer_spike.py, updated docs/05. Test drafts still in Buffer, to be deleted by user. Not committed yet. |
| 2026-12-25 | M2 built locally: users.yaml allowlist, SQLite + migrations + audit, media storage/validation, WhatsAppClient (text split, buttons, media), gateway pipeline with stub handler, docs 02/08/11/13 updated, 43 tests (mutation-checked allowlist, signature, dedupe, sniff). Committed and pushed; not deployed. |
| 2026-12-25 | M2 deployed to droplet; fixed PUBLIC_BASE_URL placeholder in droplet .env; media link verified. |
| 2026-12-25 | M3 built locally: Claude agent loop with prompt caching, draft-only tools, approval state machine, executor + Buffer client, buttons/yes/status/cancel-all, docs 04/05/07/11/13. 96 tests; live Claude check OK. Not committed or deployed. |
| 2026-12-26 | M3 committed (42c2d4f), deployed, verified live from phone: logs show media download, Claude with caching, Buffer upload + 3 drafts, WhatsApp buttons. Drafts-only mode. |
| 2026-12-26 | Brand voice tuned from real posts (970b9a8). M5 hardening built locally: caps, retries, backups/restore, healthz, CI. 118 tests. Not committed or deployed. |
| 2026-12-26 | M5 hardening deployed (8cb6df2, cdd920a). healthz accepts HEAD (UptimeRobot got 405 before). Backup and restore tested OK on the droplet. |
| 2026-12-26 | Confirmed: backup cron, droplet backups, Anthropic monthly spend limit, CI green. |
| 2026-12-26 | Real-publish test (Facebook, text-only) succeeded; reverted to DRAFTS only. |
- 2026-12-26: M4 website flow built (9 tasks, TDD, mutation-checked) and independently reviewed; 7 review findings fixed (byte-exact edits, clean failure, symlinks, markup guard, staging!=main, retry checks, askpass test). Minors deferred (see final summary). Nothing pushed or deployed yet.
