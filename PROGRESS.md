# Progress
Living status file. Update it at the end of every working session. **Never put secret values here**, only whether they exist.
## Current milestone
**M1 - Spikes** (echo bot done; Buffer spike done; M1 ready to close, see Next action). M0 checklist: [docs/15-m0-setup-checklist.md](docs/15-m0-setup-checklist.md)
## Next action
**M1 spikes are done.** Echo bot works end to end; Buffer spike confirmed (2026-12-25): upload to `uploads.buffer.com`, attach by asset id, drafts for IG (Reel), FB (Reel) and TikTok all created. Details in [docs/05](docs/05-social-posting-buffer.md).
1. **You:** delete the 3 test drafts in Buffer (captions start "TEST DRAFT from the SWSA agent spike").
2. Optional leftovers from the spike: image upload, text-only Facebook draft, and a real publish/schedule test (these publish, so only with your say-so).
3. Move on to M2 (see `docs/13-roadmap.md`). Step 9 (staff list + brand voice) is needed before M2/M3.
Left over from M0 (none block): Google Voice monthly reminder, Meta business verification (waiting on Meta), GITHUB token expiry date in step 7 notes.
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
| 9 | Staff list + brand voice drafts | todo   | |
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
- Buffer media: upload bytes to Buffer, attach by asset id (no public URL needed at publish time). One upload, one `createPost` per channel.
- Python + FastAPI; official WhatsApp Cloud API; Buffer GraphQL API for posting.
- Always confirm in WhatsApp before posting or pushing.
- Website: HTML/JS/PHP in GitHub; agent pushes to `staging`, then PR to `main`; Plesk handles deploys.
- Development on Meta's free test number; production number is Google Voice with Twilio/Telnyx as fallback.
## Open questions / blockers
- Python tooling: defaulted to uv in Docker + local .venv with pip (confirm or change).
- Should `config/users.yaml` stay out of git (Claude's suggestion: commit only `users.example.yaml`; real file on the droplet)?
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
