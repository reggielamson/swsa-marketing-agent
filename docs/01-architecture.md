# 01 - Architecture

```mermaid
flowchart LR
  U[Staff on WhatsApp] -->|message| M[Meta Cloud API]
  M -->|webhook HTTPS| C[Caddy]
  C --> W[FastAPI app]
  W --> Q[Worker queue]
  Q --> A[Agent loop - Claude API]
  A --> T[Tools]
  T --> DB[(SQLite)]
  A -->|pending action + preview| W
  W -->|reply + buttons| M
  U -->|Approve| M
  W --> X[Executor]
  X --> B[Buffer GraphQL API]
  X --> G[GitHub + local clone]
  G --> P[Plesk staging deploy]
  C -->|/media/*| F[(Media files)]
  B -->|fetches media URL| C
```

## Components
- **Caddy:** TLS termination (automatic HTTPS), reverse proxy to the app, serves `/media/<random-id>.<ext>` read-only.
- **FastAPI app:** `GET /webhook` (Meta verification), `POST /webhook` (messages), `GET /healthz`.
- **Worker queue:** in-process `asyncio` queue. The webhook returns 200 immediately and enqueues the message.
- **Agent:** Claude tool-use loop (see 04). Read-only tools run freely; outward actions create pending actions.
- **Executor:** runs approved pending actions: Buffer posts, git commit/push, PR creation.
- **SQLite:** state, history, audit log (see 08).

## Request lifecycle
1. Webhook arrives. Verify `X-Hub-Signature-256`; drop duplicates by WhatsApp message id.
2. Check the sender against the allowlist. Unknown senders are logged and ignored.
3. Download any image/video from WhatsApp, store under a random public URL.
4. Run the agent loop with that user's recent history and tools.
5. If the agent proposes an outward action, store a `pending_action` and send a preview with Approve / Edit / Cancel buttons.
6. On Approve, the executor runs the action and reports the result. On Edit, the conversation returns to DRAFTING. On Cancel, the action is closed.

## Tech stack
Python 3.12, FastAPI + uvicorn, Anthropic SDK, httpx (GitHub REST), the `git` CLI, Pillow, SQLite (WAL mode), Pydantic settings, Docker Compose, Caddy.

## Single instance
Run exactly one app instance. The queue is in-process and the SQLite file is local; scale is not a requirement.
