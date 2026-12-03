# 15 - M0 Setup Checklist (accounts and credentials)

Work through this in any order that fits the day. Steps marked **(slow)** have waiting periods, so start them first. Track what is done in [PROGRESS.md](../PROGRESS.md), not here; this doc is the reference.

## Ground rules for secrets
- Never paste tokens or keys into chat, commits, or docs.
- Keep every secret in a password manager first, then copy it into `.env` (gitignored) when needed.
- PROGRESS.md records only "have it: yes/no", never values.

## Suggested order
1. Password manager and shared admin email (step 0)
2. Start the slow items in parallel: Meta business verification (4), Google Voice (5), domain DNS (2)
3. Everything else

---

## 0. Foundations
- [ ] Password manager entry/vault for this project
- [ ] A shared business email to own the accounts (avoid personal emails where possible)
- [ ] Decide who the admins are (at least two people so access isn't lost)

## 1. Anthropic API
- [ ] Console account, API key -> `ANTHROPIC_API_KEY`
- [ ] Set a monthly spend limit (suggest $20 to start)

## 2. Domain and DNS
- [ ] Choose the agent hostname, e.g. `agent.<yourdomain>` -> `PUBLIC_BASE_URL`
- [ ] Decide the staging site URL (the Plesk staging site) -> `STAGING_URL`
- [ ] Access to DNS for the domain (registrar or Plesk DNS)

## 3. DigitalOcean droplet
- [ ] Account with payment method
- [ ] Add your SSH public key
- [ ] Create droplet: Ubuntu 24.04, 1 GB / 25 GB, closest region
- [ ] Create A record: agent hostname -> droplet IP **(slow: DNS propagation)**
- [ ] Note the droplet IP in PROGRESS.md

## 4. Meta / WhatsApp Cloud API
- [ ] Meta Business account (business.facebook.com)
- [ ] Start **business verification** **(slow: can take days)**; not needed for the test number, needed for production limits
- [ ] Developer account and an app (type: Business), add the **WhatsApp** product
- [ ] Note the test number's **Phone number ID** -> `WHATSAPP_PHONE_NUMBER_ID`
- [ ] Add and verify up to 5 recipient phones (the staff phones for testing)
- [ ] App secret (App settings > Basic) -> `WHATSAPP_APP_SECRET`
- [ ] Create a **system user** (Business settings > Users), assign the app and WhatsApp account with full control, generate a **permanent token** with `whatsapp_business_messaging` and `whatsapp_business_management` -> `WHATSAPP_ACCESS_TOKEN`
- [ ] Make up a random string -> `WHATSAPP_VERIFY_TOKEN` (webhook is configured later, once the droplet serves HTTPS, in M1)

## 5. Phone number (production)
- [ ] Create a Google Voice number (needs a US mobile/landline for Google's check)
- [ ] Confirm the number has never been used with WhatsApp
- [ ] Put a monthly "use the number" reminder on a calendar
- [ ] Registering it with Meta happens in M5; fallback is Twilio/Telnyx (see [03-phone-number](03-phone-number.md))

## 6. Buffer
- [ ] Buffer account and plan that supports 3 channels (check current limits)
- [ ] Connect **Instagram** (must be a Business or Creator account linked to a Facebook Page)
- [ ] Connect **Facebook** Page
- [ ] Connect **TikTok**
- [ ] Create an API key at developers.buffer.com -> `BUFFER_API_KEY`
- [ ] Look up the three channel ids via the API -> `BUFFER_CHANNEL_INSTAGRAM`, `BUFFER_CHANNEL_FACEBOOK`, `BUFFER_CHANNEL_TIKTOK` (I can help with this query once the key exists)

## 7. GitHub (website repo)
- [ ] Repo name -> `GITHUB_REPO` (`owner/repo`)
- [ ] `staging` branch exists
- [ ] Branch protection on `main`: require a pull request, block direct pushes
- [ ] Fine-grained personal access token, scoped to **this repo only**: Contents read/write, Pull requests read/write -> `GITHUB_TOKEN` (note the expiry date)
- [ ] Optional: a dedicated bot GitHub account to own the token, so commits are not under a person

## 8. Plesk
- [ ] Staging site exists and deploys from the `staging` branch
- [ ] Production deploys from `main`
- [ ] Confirm the staging URL loads after a push to `staging`

## 9. People and content
- [ ] List of staff: name, WhatsApp number (digits with country code), role (`admin` or `editor`) -> `config/users.yaml`
- [ ] Brand voice notes: tone, standard hashtags, emoji policy, things never to say, 3-5 example posts -> `config/brand-voice.md`

---

## Credential map
| Env var | Step | Have it? |
|---|---|---|
| `ANTHROPIC_API_KEY` | 1 | see PROGRESS.md |
| `PUBLIC_BASE_URL` | 2 | |
| `STAGING_URL` | 2 | |
| `WHATSAPP_PHONE_NUMBER_ID` | 4 | |
| `WHATSAPP_ACCESS_TOKEN` | 4 | |
| `WHATSAPP_APP_SECRET` | 4 | |
| `WHATSAPP_VERIFY_TOKEN` | 4 | |
| `BUFFER_API_KEY` | 6 | |
| `BUFFER_CHANNEL_INSTAGRAM` / `_FACEBOOK` / `_TIKTOK` | 6 | |
| `GITHUB_REPO` | 7 | |
| `GITHUB_TOKEN` | 7 | |

## M0 is done when
Every row above is checked in PROGRESS.md, the droplet is reachable over SSH, the agent hostname resolves to it, a push to `staging` shows on the Plesk staging site, and `config/users.yaml` and `config/brand-voice.md` have drafts.
