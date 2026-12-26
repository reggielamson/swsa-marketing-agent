# 12 - Testing

## Layers
- **Unit (pytest):** signature verification, dedupe, allowlist and role checks, channel routing (video/image/none), caption trimming, state transitions and double-tap safety, path allowlist and blocked files, secret scan, diff size cap.
- **Fakes:** `FakeWhatsApp`, `FakeBuffer`, `FakeGitHub`, and a fake Claude client returning scripted tool-use responses. All external calls go through small interfaces so fakes drop in.
- **Webhook replay:** saved real payloads (text, image, video, button reply, status) in `tests/fixtures/` replayed against the app.
- **Git flow:** integration tests with a temporary local bare repo for `main` and `staging` covering sync, commit, push, conflict.
- **Agent evals:** a few scripted conversations run against the real Claude API (opt-in, marked `live`), checking that the agent proposes rather than executes and picks correct channels.
- **End to end (manual, M1/M5):** Meta test number + Buffer **drafts** (`saveToDraft`) + a throwaway branch.

## Must-pass safety tests
- Unknown sender produces no reply and no agent call.
- Bad signature returns 403.
- The model cannot cause a Buffer call or git push without an approved action.
- `editor` cannot approve `site_pr`.
- Same message delivered twice processes once.
- Blocked file edit is rejected (path allowlist, traversal, case variants, `marketing-assets/`, `*.md`).
- The model has no tool that commits, pushes or opens a PR, and `app/agent.py` never imports `site_git`, `github`, `executor` or `buffer`, nor names `apply_and_push` (AST test).
- Nothing is pushed before Approve; a double tap pushes once; expired and foreign actions are refused.
- Only an admin can request or approve `site_pr`; PRs are never opened twice for the same staging branch.
- A file changed on `staging` after the proposal is never overwritten (execution-time recheck).
- The GitHub token never appears in `.git/config`, logs, error text or replies.
- Photos have EXIF/GPS stripped and are downscaled; non-images and decompression bombs are rejected.
- Banner set then clear restores every page byte for byte; text and links are escaped.
- An unapproved proposal leaves the clone clean; two users' site actions serialise.

## CI
GitHub Actions: `ruff`, `pytest` (non-live), `pip-audit`.
