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
| `BUFFER_API_KEY` | yes | Buffer API key |
| `BUFFER_ORGANIZATION_ID` | yes | Buffer organization id (used for media uploads) |
| `BUFFER_CHANNEL_INSTAGRAM` | yes | Buffer channel id |
| `BUFFER_CHANNEL_FACEBOOK` | yes | Buffer channel id |
| `BUFFER_CHANNEL_TIKTOK` | yes | Buffer channel id |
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
| `LOG_LEVEL` | no | Default `INFO` |
| `ECHO_ALLOWED_PHONES` | M1 only | Comma-separated wa_ids the M1 echo bot replies to; empty = nobody. Removed in M2 when `users.yaml` is wired in |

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
Loaded at startup; restart to apply changes.

## `config/brand-voice.md`
Free-form markdown given to the model: tone, vocabulary, standard hashtags, emoji policy, things never to say, example posts. Cached in the prompt.

## Other settings (in `config/settings.yaml`, optional)
- Business time zone for scheduling.
- Blocked and allowed site paths.
- Diff size cap.
- Media retention days.
