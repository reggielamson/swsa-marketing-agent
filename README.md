# SWSA Marketing Agent

A long-running agent that takes requests from approved staff over **WhatsApp**, uses the **Claude API** to draft social posts and edit the company website, and only acts after the requester approves in chat.

- **Social:** Claude drafts the post, then it is published through **Buffer**. Posts without video go to Instagram and Facebook. Posts with video also go to TikTok.
- **Website:** Claude edits the site (mostly HTML, plus small JS/PHP) in a GitHub repo. Changes are pushed to the `staging` branch, which Plesk deploys for review. After approval, the agent opens a PR from `staging` to `main`.
- **Hosting:** one DigitalOcean droplet running Docker Compose.

Status: **specs only, no code yet.** Build order is in [docs/13-roadmap.md](docs/13-roadmap.md). Current progress and next action: [PROGRESS.md](PROGRESS.md).

## Documentation

| Doc | Contents |
|---|---|
| [00-overview](docs/00-overview.md) | Goals, non-goals, roles, glossary |
| [01-architecture](docs/01-architecture.md) | Components, request lifecycle, tech stack |
| [02-whatsapp-integration](docs/02-whatsapp-integration.md) | Meta Cloud API setup, webhooks, media |
| [03-phone-number](docs/03-phone-number.md) | Getting a (free) number, Google Voice |
| [04-claude-agent](docs/04-claude-agent.md) | Agent loop, tools, prompts |
| [05-social-posting-buffer](docs/05-social-posting-buffer.md) | Buffer API, channel routing |
| [06-website-updates-github](docs/06-website-updates-github.md) | Staging/PR flow, guardrails |
| [07-conversation-flows](docs/07-conversation-flows.md) | State machine and example chats |
| [08-data-model](docs/08-data-model.md) | SQLite schema |
| [09-deployment-digitalocean](docs/09-deployment-digitalocean.md) | Droplet, Docker, Caddy, backups |
| [10-security](docs/10-security.md) | Threat model and controls |
| [11-configuration](docs/11-configuration.md) | Env vars, users file, brand voice |
| [12-testing](docs/12-testing.md) | Test strategy |
| [13-roadmap](docs/13-roadmap.md) | Milestones and acceptance criteria |
| [14-costs](docs/14-costs.md) | Monthly cost estimate |
| [15-m0-setup-checklist](docs/15-m0-setup-checklist.md) | Accounts and credentials to obtain |
| [16-buffer-github-credentials](docs/16-buffer-github-credentials.md) | Step-by-step Buffer and GitHub tokens |

## Quickstart (once code exists)

1. Complete milestone M0 in the roadmap (accounts, number, droplet).
2. `cp .env.example .env` and fill in values.
3. Edit `config/users.yaml` and `config/brand-voice.md`.
4. `docker compose up -d` on the droplet.
