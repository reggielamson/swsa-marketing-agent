# CLAUDE.md

Conventions for working in this repo. Specs live in `docs/`; read the relevant doc before changing code, and update the doc in the same change if behavior changes.

## Stack
Python 3.12, FastAPI, Anthropic Python SDK, httpx, PyGithub + local git clone, SQLite, Pydantic settings, pytest. Docker Compose with Caddy in production.

## Rules
- **Nothing outward-facing runs without approval.** Posting to Buffer, pushing to `staging`, and opening PRs only happen from the executor after the user taps Approve. The model never calls those tools directly (see `docs/04-claude-agent.md`).
- Only senders in `config/users.yaml` are processed. Everyone else is ignored and logged.
- Never push to `main`. Only open PRs `staging` -> `main`.
- Secrets come from environment variables only. Never log tokens or full message bodies at INFO.
- Use the official WhatsApp Cloud API. Do not add unofficial WhatsApp libraries.
- Webhook handlers return 200 fast and do the work in the background; dedupe on the WhatsApp message id.
- Env var names are defined in `docs/11-configuration.md` and `.env.example`; keep them in sync.
- Conversation state names are defined in `docs/07-conversation-flows.md`; keep the DB enum in sync (`docs/08-data-model.md`).

## Commands (planned)
- `pytest` - run tests
- `ruff check . && ruff format .` - lint/format
- `uvicorn app.main:app --reload` - run locally
