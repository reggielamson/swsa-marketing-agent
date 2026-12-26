# 14 - Costs

Estimates only; verify current pricing before committing.

| Item | Monthly | Notes |
|---|---|---|
| DigitalOcean droplet (1 GB) | ~$6 | Add ~$1.20 for droplet backups |
| Domain | ~$1 | ~$12/year; may reuse an existing domain |
| Phone number | $0 (Google Voice) | $1-1.15 with Twilio/Telnyx fallback |
| WhatsApp Cloud API | ~$0 | Replies within 24h of a user message are free-form; no templates used |
| Claude API | a few dollars | Depends on usage; a few dozen requests/week with prompt caching is small. Set a spend limit in the console |
| Buffer | $0 to plan price | Free plan has limited channels and an API key limit; 3 channels may need a paid plan - check |
| Caddy / Let's Encrypt | $0 | |
| GitHub | $0 | Existing repo |

**Expected total:** roughly $10-25/month, mostly the droplet and Buffer plan.

## Cost controls
- Anthropic spend limit.
- Per-user daily message cap (`DAILY_MESSAGE_CAP`) and estimated Claude spend caps per day and per month (`DAILY_COST_CAP_USD`, `MONTHLY_COST_CAP_USD`), enforced before every model call from the `usage` table.
- Iteration cap per agent turn.
- Media retention of 30 days to bound disk use.
