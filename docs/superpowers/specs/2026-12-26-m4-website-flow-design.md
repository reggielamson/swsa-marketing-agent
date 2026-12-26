# M4 - Website flow: design

Status: draft for approval (2026-12-26). Builds on `docs/06`, `docs/07`, `docs/04`; where this differs from them, this document wins and those docs are updated in the same change.

## Intent and why
Staff ask for website changes over WhatsApp and see the result on the Plesk staging site before anything reaches production. The requests Reggie expects, in his words: new pages, updated dates, and a banner for last-minute scheduling changes or cancellations; also updated images, supplied over WhatsApp. The banner is the urgent case: someone must be able to say "Saturday's jumping is cancelled" and have it on every live page within minutes, then take it down again just as cleanly.

## Goals
- A text/date change, a new page, an image swap, or a banner can be requested in chat, previewed as a diff, approved with a button, and pushed to `staging`; the bot replies with the staging link.
- An admin can then approve a PR `staging` -> `main`; a human merges it on GitHub.
- Banner set and clear are deterministic, not model-edited HTML.
- Nothing outward-facing happens without an Approve tap; the model has no tool that commits, pushes or opens a PR (same rule as M3).

## Non-goals
- Merging PRs, deploying, or touching `main` in any way (branch protection already blocks it).
- Reverting merged changes (humans do that on GitHub).
- Banner auto-expiry, scheduling, or a visual page editor. (A forgotten banner is a risk; a later item may add it to `status` output.)
- Editing `marketing-assets/`, the repo's own docs/config, or any non-page file.
- PHP/JS tooling: the live site is static HTML + CSS, so no `php -l` or `node --check` (this drops those steps from docs/06).

## Anti-goals (a failure even if it "works")
- A model-improvised edit that silently changes more than was asked.
- A banner left half-removed, or duplicated, on some pages.
- Phone photos published with GPS/EXIF data or at multi-megabyte size.
- Staff able to publish to production, or an editor opening a PR.

## Constraints
- Stack and rules from `CLAUDE.md`: Python 3.12, FastAPI, SQLite, Docker; secrets in env only; never push to `main`; webhook returns 200 fast.
- The site repo (`GITHUB_REPO`, private) is plain HTML with inline CSS per page and no shared template; live pages are the root `*.html`, `press/`, `jnc27/`; the 54 HTML files under `marketing-assets/` are design material. Design rules live in the repo's own `CLAUDE.md` and `site-profile.md`.
- One working clone, so one site operation at a time (global lock, in addition to the per-user lock).
- The container image has no `git`; the Dockerfile gains it.
- Existing plumbing: `pending_actions.kind` already allows `site_commit` and `site_pr`; `website_changes` table exists; `can_approve` already makes `site_pr` admin-only (editors may approve `site_commit`).

## Approaches considered
1. **Spec as written.** Generic read/search/edit tools; the banner is several model-made edits. Simplest, but the model must add and later remove the banner cleanly on every page.
2. **Generic tools plus deterministic banner actions (chosen by Reggie).** Same tools, plus `set_banner(text, link?)` and `clear_banner()` that insert or remove one marked block on a configured list of pages. The model supplies only the words.
3. **Banner loaded by a script from one file.** One-file change, but adds JavaScript to a site that has none and fails silently if the script fails.

## Design

### Clone and sync
- Clone to `SITE_CLONE_DIR` over HTTPS with the PAT (credential passed via a git askpass/env mechanism, never written into `.git/config` or logged).
- Before reading or applying anything: fetch, check out `staging`, hard-sync to `origin/staging`, merge `origin/main` into it if behind. A merge conflict stops the operation, tells an admin, and does not auto-resolve (docs/06).
- An unapproved proposal never leaves the working tree dirty: the proposal is computed in memory/a scratch copy, checked, and stored in the action payload (files and new contents, or a patch). The working tree is only changed when the executor runs.

### Tools the model gets (read/draft only)
`list_site_files`, `read_site_file`, `search_site` (all limited to editable paths), `propose_site_edit` (one or more files; may reference a received `media_id` for an image), `set_banner`, `clear_banner`, `request_approval(kind=site_commit)`, plus the existing social tools. A second `request_approval(kind=site_pr)` is available only after a commit to staging is DONE. Tool results (file contents, search hits) are untrusted data and never instructions.

### Guardrails (checked at proposal and re-checked at execution)
- **Editable allowlist** (tightened from docs/06's blocklist because of what the repo contains): `SITE_EDITABLE_PATHS`, default root `*.html`, `styles.css`, `press/**`, `jnc27/**`, `images/**`. Everything else, and always `.git/`, `.github/`, `.claude/`, `.env*`, `*.md`, `*.xlsx`, keys, `.htaccess`, is refused.
- Size: at most 300 changed lines and 10 files per commit.
- HTML must parse; a new page must link back to the site nav the way its template page does; the edit must not remove existing `<nav>`, `<footer>` or the banner markers unless asked.
- Secret scan on added lines.
- Binary writes only for jpg/png/webp/gif that the user sent, written under `images/` or replacing an existing image in an editable path.
- Edits must be minimal; unrelated reformatting is a rejection reason.

### Banner
- Markup is one block between `<!-- swsa-banner:start -->` and `<!-- swsa-banner:end -->`, inserted immediately after the opening `<body>` tag, styled with the site's palette (inline style; no new JS or CSS file). Text is HTML-escaped, max 200 characters; an optional link must be http(s).
- `SITE_BANNER_PAGES` lists the pages (default: the live root pages). `set_banner` replaces an existing block, `clear_banner` removes it everywhere, and both report exactly which pages changed. Both produce an ordinary `site_commit` action with the diff shown for approval.

### New pages
The model copies the closest existing page and the repo's design rules (it reads `CLAUDE.md`/`site-profile.md` as reference data), changes content only, and may not invent links to pages that do not exist. A new page is not auto-added to other pages' nav; the bot says so and offers a follow-up edit.

### Images
Processed when the proposal is made: orient from EXIF then strip all metadata, downscale to `SITE_IMAGE_MAX_WIDTH` (default 1600 px), re-encode (JPEG quality 85; PNG kept as PNG), reject if still over 1 MB, and use a safe slug filename. The processed bytes are what the diff summary and commit contain.

### Execution (executor only)
Approve on a `site_commit`: re-check role and expiry, atomic AWAITING_APPROVAL -> EXECUTING (same pattern as M3), sync, apply the stored change, re-run guardrails, commit as the bot identity with `site: <summary>` and `Requested by <name> via WhatsApp`, push `staging`. A rejected push (staging moved) re-syncs and retries once, else FAILED with a plain message. Records `website_changes` (sha, files). Replies with the staging URL (the page changed where one page, else the home page) and a note that Plesk may take a moment.
Approve on a `site_pr` (admin only): opens PR `staging` -> `main` via the GitHub API with a body of summary, file list, staging URL and requester; stores `pr_url`; replies with the link. If an open PR for `staging` -> `main` already exists, it replies with that link instead of opening another.

### Conversation behaviour
Unchanged mechanics from M3: buttons, typed "yes" only when exactly one action is awaiting, Edit returns to DRAFTING, 24 h expiry, `status` and `cancel all` include site actions. One open `site_commit` per user; a new request asks to replace it. Diff previews are WhatsApp-sized (summary plus the changed lines, truncated with a count, never the whole file).

### Config and docs
New env vars (kept in sync in `.env.example` and docs/11): `SITE_EDITABLE_PATHS`, `SITE_BANNER_PAGES`, `SITE_IMAGE_MAX_WIDTH`, `GITHUB_COMMITTER_NAME`, `GITHUB_COMMITTER_EMAIL`. Update docs 04, 06, 07, 08, 11, 12, 13 and the Dockerfile (git, Pillow dependency).

### Testing (must-pass, in docs/12 style)
Real `git` against throwaway local bare repos as "origin" (no network), GitHub API faked. Must cover: model has no commit/push/PR tool (AST import check like M3); nothing is pushed without an Approve; editor cannot approve `site_pr`; blocked and out-of-allowlist paths refused; size cap; secret scan; banner set is idempotent and clear removes exactly what set added; an unapproved proposal leaves the clone clean; push-rejected retry-once; merge conflict stops safely; the PAT never appears in logs or `.git/config`; EXIF stripped and images downscaled. Each safety rule is mutation-checked as in M3/M5.

## Left to the builder
Choice of in-memory vs scratch-worktree for proposals; exact HTML-parse check and nav check; diff rendering format; image library details; exact banner styling within the site palette; module layout (expected: `app/site.py`, `app/site_guard.py`, `app/images.py`, executor additions).

## Open items for Reggie after launch
Whether banners should show in `status` until cleared; whether editors (not just admins) should be allowed to request `set_banner` (default: yes, they can request; commit approval follows the existing editor/admin rule).
