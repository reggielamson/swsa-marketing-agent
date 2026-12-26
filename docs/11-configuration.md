# 11 - Configuration

All settings load from environment variables via Pydantic settings. `.env.example` is the canonical template.

## Environment variables
| Variable | Required | Description |
|---|---|---|
| `WHATSAPP_PHONE_NUMBER_ID` | yes | Cloud API phone number id |
| `WHATSAPP_ACCESS_TOKEN` | yes | Permanent system-user token |
| `WHATSAPP_APP_SECRET` | yes | Verifies webhook signatures |
| `WHATSAPP_VERIFY_TOKEN` | yes | Webhook verification token |
| `WHATSAPP_GRAPH_VERSION` | no | Graph API version, default `v21.0` |
| `ANTHROPIC_API_KEY` | yes | Claude API key |
| `CLAUDE_MODEL` | no | Default `claude-sonnet-5-5` |
| `CLAUDE_EFFORT` | no | Default `medium`. `low`/`medium`/`high`/`xhigh`/`max`; trades thoroughness for token cost |
| `CLAUDE_MAX_TOKENS` | no | Default `8000` per model call (thinking counts toward it) |
| `CLAUDE_MAX_ITERATIONS` | no | Default `8`. Tool-loop cap per inbound message |
| `CLAUDE_REFUSAL_FALLBACK` | no | Default `true`. Sends the API's server-side `fallbacks: "default"` so a safety refusal is retried on a fallback model; set `false` to use the plain endpoint |
| `HISTORY_MESSAGES` | no | Default `20`. Recent text/media messages replayed to the model |
| `BUFFER_API_KEY` | yes | Buffer API key |
| `BUFFER_ORGANIZATION_ID` | yes | Buffer organization id (used for media uploads) |
| `BUFFER_CHANNEL_INSTAGRAM` | yes | Buffer channel id |
| `BUFFER_CHANNEL_FACEBOOK` | yes | Buffer channel id |
| `BUFFER_CHANNEL_TIKTOK` | yes | Buffer channel id |
| `BUFFER_SAVE_TO_DRAFT` | no | Default **`true`**. While true, tapping Approve saves Buffer **drafts** and nothing is published. Set `false` only when you are ready for real posting |
| `APPROVAL_TTL_HOURS` | no | Default `24`. Open drafts older than this are cancelled; a late Approve tap is refused |
| `DAILY_MESSAGE_CAP` | no | Default `100`. Model-bound messages per user in a rolling 24 h; over it, the user gets a polite refusal and no model call is made. Buttons, `status` and `cancel all` are not counted against it |
| `DAILY_COST_CAP_USD` | no | Default `2.0`. Estimated Claude spend (all users, rolling 24 h) at which model calls stop |
| `MONTHLY_COST_CAP_USD` | no | Default `15.0`. Same, per calendar month (UTC). Estimates use `PRICE_INPUT_PER_MTOK`, `PRICE_OUTPUT_PER_MTOK`, `PRICE_CACHE_READ_PER_MTOK`, `PRICE_CACHE_WRITE_PER_MTOK` (defaults match claude-sonnet-5-5: 2.0, 10.0, 0.10, 2.50; change them if you change `CLAUDE_MODEL`); the Anthropic console spend limit remains the hard backstop |
| `BACKUP_DIR` / `BACKUP_KEEP_DAYS` | no | Defaults `/data/backups` and `14` |
| `GITHUB_COMMITTER_NAME` / `GITHUB_COMMITTER_EMAIL` | no | Bot identity on site commits (defaults `SWSA Marketing Agent` / `swsa-agent@users.noreply.github.com`) |
| `SITE_EDITABLE_PATHS` | no | Comma-separated globs the agent may edit. Default `*.html,styles.css,press/**,jnc27/**,images/**`. Blocked regardless: `.git`, `.github`, `.claude`, `.env*`, `*.md`, `*.xlsx`, keys, `.htaccess`, `marketing-assets/` |
| `SITE_BANNER_PAGES` | no | Pages that get the banner. Default: the six live root pages |
| `SITE_IMAGE_MAX_WIDTH` | no | Default `1600`. Photos for the site are downscaled to this width and stripped of metadata |
| `SITE_REFERENCE_FILES` | no | Default `CLAUDE.md,site-profile.md`. Read-only design notes the agent may read when building new pages |
| `GITHUB_REPO` | yes | `owner/repo` |
| `GITHUB_TOKEN` | yes | Fine-grained PAT |
| `GITHUB_STAGING_BRANCH` | no | Default `staging` |
| `GITHUB_MAIN_BRANCH` | no | Default `main` |
| `SITE_CLONE_DIR` | no | Default `/data/site` |
| `STAGING_URL` | yes | Base URL of the Plesk staging site |
| `PUBLIC_BASE_URL` | yes | Public HTTPS base of the agent |
| `MEDIA_DIR` | no | Default `/data/media` |
| `DATABASE_PATH` | no | Default `/data/agent.db` |
| `USERS_FILE` | no | Default `config/users.yaml` |
| `BRAND_VOICE_FILE` | no | Default `config/brand-voice.md` |
| `MEDIA_RETENTION_DAYS` | no | Default `30`. Inbound media files and rows are deleted after this |
| `MEDIA_MAX_BYTES` | no | Default `67108864` (64 MB). Larger inbound files are refused |
| `MESSAGE_RETENTION_DAYS` | no | Default `90`. Older message bodies are blanked (rows are kept for dedupe) |
| `LOG_LEVEL` | no | Default `INFO` |

## `config/users.yaml`
```yaml
users:
  - phone: "15555550100"   # WhatsApp wa_id, digits only
    name: "Sam"
    role: admin
  - phone: "15555550101"
    name: "Alex"
    role: editor
```
Loaded at startup; restart to apply changes. The app refuses to start if the file is missing or invalid (empty list, bad phone, unknown role, duplicate phone), so a mistake is noticed immediately rather than silently ignoring everyone. `phone` is digits only with the country code and no `+`. The real file is gitignored and lives on the droplet in `config/`.

## `config/brand-voice.md`
Free-form markdown given to the model: tone, vocabulary, standard hashtags, emoji policy, things never to say, example posts. Cached in the prompt.

## Other settings (in `config/settings.yaml`, optional)
- Business time zone for scheduling.
- Blocked and allowed site paths.
- Diff size cap.
- Media retention days.
