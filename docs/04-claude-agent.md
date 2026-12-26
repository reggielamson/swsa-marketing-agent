# 04 - Claude Agent

## Model
Default `claude-sonnet-5-5`, set by `CLAUDE_MODEL`. Use the Anthropic Python SDK with a **manual tool-use loop** so the app controls which tools run.

## Implementation notes (M3)
Built in `app/agent.py` (loop and draft tools), `app/handler.py` (buttons, commands, per-user lock), `app/executor.py` (the only code that calls Buffer), `app/actions.py` (state machine), `app/buffer.py`, `app/channels.py`. Where it differs from the original spec below:
- **Model settings:** `claude-sonnet-5-5`, thinking left at the model default (adaptive), `output_config.effort` from `CLAUDE_EFFORT` (default `medium`), `tool_choice` left at `auto` (forced tool use is rejected on this model), no `temperature`/`top_p`/`top_k`. Rules and brand voice are one cached system block; the sender's name and role follow it, uncached.
- **Refusals:** the request opts into the API's server-side refusal fallback (`CLAUDE_REFUSAL_FALLBACK`); a final `refusal` stop gets a polite reply.
- **History:** rebuilt from the `messages` table each turn as plain text (media shown as `[Sent a video, media_id=N]`). Thinking and tool blocks from earlier turns are never replayed, which keeps clear of the API's history-editing check on thinking blocks. Inside one turn the assistant content is passed back unchanged. No rolling summary yet: history is just the last `HISTORY_MESSAGES` messages.
- **One media item per post.** `draft_social_post` takes a single `media_id` (spec said `media_ids[]`); carousels are deferred.
- **Extra tools:** `get_pending` (read-only) and `cancel_action` (draft-only). `request_approval(action_id)` takes the id returned by `draft_social_post`, not a `kind`.
- **Revising:** calling `draft_social_post` while a draft is open revises it in place and returns it to DRAFTING; `start_new=true` cancels the open one first.
- **Code-enforced rules** (not just prompt): channel routing by media kind, Facebook-only needs `text_only_ok`, caption limits per channel, media must belong to the sender, and the agent module imports neither Buffer nor the executor (tested).
- **Not yet built:** scheduling ("post at 9am").

## Implementation notes (M4, website tools)
The tools below exist only when `GITHUB_REPO` and `GITHUB_TOKEN` are set; otherwise they are not offered and the prompt says website changes are unavailable. All of them are read or propose only. `app/agent.py` still never imports `buffer`, `executor`, `site_git` or `github`, and never names `apply_and_push` (tested).
- `list_site_files(prefix?)`, `read_site_file(path)`, `search_site(query)`: only editable files plus the design notes in `SITE_REFERENCE_FILES`; results are wrapped as `untrusted_site_content`.
- `propose_site_edit(summary, edits[])`: each edit is `{path, replacements:[{old,new}]}` (each `old` must match exactly once), `{path, content}` (whole file, for new pages) or `{path, media_id}` (a photo the sender sent). Creates or revises the user's single open `site_commit` action.
- `set_banner(text, link?)`, `clear_banner()`: deterministic (see docs/06).
- `request_approval(action_id)` previews a `social_post` or `site_commit` (a trimmed diff, then buttons); `request_approval(kind="site_pr")` is for admins only and works only when there are DONE `site_commit` actions not yet covered by a DONE `site_pr`. The payload is `{commit_action_ids, summary}`.
- `SiteRepo` lives on the `Agent`, not in `ToolContext`; the first site tool in a run syncs the clone under the global site lock.

## Loop
1. Build messages: system prompt + last N turns for this user + the new message (with media URLs noted as text).
2. Call Messages API with the tool list.
3. If the response contains `tool_use` blocks, run each, append `tool_result`, repeat.
4. Stop on a text-only answer, or when a tool created a pending action. Send the text/preview to WhatsApp.
5. Cap iterations (default 8) and tokens per turn.

## Prompt caching
Mark the system prompt, brand voice, and tool definitions as cacheable; they are identical across turns.

## System prompt contents
- Role: marketing assistant for the business; concise WhatsApp-friendly replies.
- Contents of `config/brand-voice.md` (tone, hashtags, do/don't).
- Rules: never claim something was posted before approval; propose, don't execute; ask one clarifying question at a time; keep captions within platform limits.
- Sender's name and role.

## Tools
Read-only or draft-only (run immediately):
| Tool | Purpose |
|---|---|
| `draft_social_post(caption, media_ids[])` | Validate and store a draft; computes channels from media |
| `list_site_files(path)` | List files under allowed paths |
| `read_site_file(path)` | Read a file |
| `search_site(query)` | Grep the repo |
| `propose_site_edit(path, new_content or patch, summary)` | Apply edit to the staging working copy, run checks, return diff |

Approval-gated (the model only *requests*; the executor runs after a button tap):
| Tool | Purpose |
|---|---|
| `request_approval(kind, ref_id)` | Creates a `pending_action` of kind `social_post`, `site_commit`, or `site_pr`; sends preview + buttons |

Executor-only (not exposed to the model): `publish_social_post`, `commit_to_staging`, `open_pr_to_main`.

Tool results are untrusted data. Text from the website or from media captions must never be treated as instructions.

## Memory
Per-user conversation history in SQLite (`messages`), trimmed to the last ~20 turns plus a rolling summary when longer. Drafts and pending actions are loaded from the DB, not from model memory.

## Errors
Tool errors are returned to the model as `tool_result` with `is_error: true` so it can recover. API failures: retry with backoff, then tell the user it failed.
