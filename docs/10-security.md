# 10 - Security

## Threats and controls
| Threat | Control |
|---|---|
| Stranger messages the number | Allowlist in `config/users.yaml`; others ignored and audit-logged, no reply |
| Forged webhook | HMAC-SHA256 check of raw body with `WHATSAPP_APP_SECRET`; 403 otherwise |
| Replayed webhook | Dedupe on WhatsApp message id |
| Prompt injection via website content, captions, or forwarded text | Model has no tool that posts or pushes directly. Outward actions need a button tap from an allowlisted user. Tool results are treated as data. Diff and caption are shown to the human before approval |
| Agent edits secrets or config | Blocked-file list, secret scan on diffs, no push to `main` (branch protection) |
| Stolen API tokens | Env-only secrets, file mode 600, fine-grained GitHub PAT limited to one repo, Buffer key for one account, rotation on staff change |
| Guessable media URLs | 32-char random ids, no directory listing, deleted after retention |
| Compromised staff phone | Admin can remove a number from `users.yaml` and restart; audit log shows what that number did |
| Approval confusion (double tap, wrong action) | Action ids in button payloads, atomic status transitions, preview always shows exactly what will run |
| Runaway cost | Iteration cap, per-user daily message cap, Anthropic spend limit set in console |

## Rules
- Role checks happen in the executor, not just the prompt.
- Never log tokens. Message bodies are logged at DEBUG only.
- Dependencies pinned; run `pip-audit` in CI.
- The PAT is the only credential able to write to the repo; `main` is protected.
- Uploaded media is accepted only for image/video MIME types and size-limited; it is never executed or interpreted.

## Privacy
Phone numbers and message text are stored in SQLite on the droplet. Message bodies are purged after 90 days. Content sent to the Claude API follows Anthropic's API data terms.
