# 04 - Claude Agent

## Model
Default `claude-sonnet-5-5`, set by `CLAUDE_MODEL`. Use the Anthropic Python SDK with a **manual tool-use loop** so the app controls which tools run.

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
