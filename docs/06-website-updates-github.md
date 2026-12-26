# 06 - Website Updates via GitHub

Design: `docs/superpowers/specs/2026-12-26-m4-website-flow-design.md`. Plan: `docs/superpowers/plans/2026-12-26-m4-website-flow.md`.

## Setup
The site repo (`GITHUB_REPO`, private) is static HTML and CSS: no PHP, no JavaScript, no shared template (every page has its own inline CSS). The agent keeps a local clone at `SITE_CLONE_DIR`, driven by the `git` CLI (installed in the image). Plesk deploys the `staging` branch to a review site (`STAGING_URL`) and `main` to production; the agent does not deploy.

Auth: a fine-grained PAT (`GITHUB_TOKEN`) limited to this repo with Contents: read/write and Pull requests: read/write. Branch protection on `main` requires a PR and blocks direct pushes. The token is handed to git through a throwaway `GIT_ASKPASS` script and an environment variable: it is never in the remote URL, `.git/config`, logs, error text or replies.

## What staff can ask for
- **Text and date changes** on existing pages.
- **New pages** (copied from the closest existing page, following the repo's own `CLAUDE.md` / `site-profile.md`, which the agent may read but not edit). A new page is not added to other pages' menus automatically; the bot says so.
- **Photos** sent over WhatsApp: placed under `images/` (or replacing an existing image of the same type and name).
- **A notice banner** for cancellations or schedule changes, and removing it again.

## Flow
1. **Sync** (once per message that uses a site tool, and again at execution, under a global lock): fetch; hard-sync the clone to `origin/staging`; merge `origin/main` into it if behind. A dirty clone stops the operation. A merge conflict is aborted and reported (an admin resolves it on GitHub; nothing is auto-resolved).
2. **Read/propose:** the model uses `list_site_files`, `read_site_file`, `search_site` (results are untrusted data) and `propose_site_edit` / `set_banner` / `clear_banner`. A proposal is computed in memory from `git show HEAD:<path>`, guardrail-checked, and stored in the pending action's payload. **The clone is never changed by a proposal**, so an abandoned request blocks nobody.
3. **Approve (commit):** the user sees the file list, a trimmed diff and Approve / Edit / Cancel. On Approve the executor re-syncs, **re-checks** that no touched file changed on `staging` since the proposal and that the guardrails still pass, writes the files, commits as the bot and pushes to `staging`. A rejected push re-syncs and retries once.
4. **Review:** Plesk deploys; the bot replies with the staging link (the page itself when exactly one page changed).
5. **Approve (PR):** when the user says it looks good, an **admin** asks for the PR (`request_approval` with `kind=site_pr`; editors are told to ask an admin) and taps Approve. The executor opens PR `staging` -> `main`, or replies with the one already open. It covers every committed change since the last PR.
6. A human reviews and merges on GitHub.

## Guardrails (`app/site_guard.py`, applied at proposal and again at execution)
- **Editable allowlist** `SITE_EDITABLE_PATHS` (default root `*.html`, `styles.css`, `press/**`, `jnc27/**`, `images/**`). Bare patterns mean the site root only.
- **Never editable:** `.git*`, `.claude`, `.env*`, `.htaccess`, `marketing-assets/`, `*.md`, `*.xlsx`, keys, `*.php`, `*.js`.
- Paths must be normalised, relative, free of `..`, backslashes and NUL, and **all lowercase** (stops case-variant tricks and duplicate files).
- Only `.html` and `.css` are edited as text; images only as jpg/png/webp/gif names from photos the user sent.
- **Size:** at most 10 files and 300 changed lines per commit.
- **Secret scan** on added lines (GitHub/Anthropic/AWS/Slack keys, private keys, `token=...`).
- **No scripts or redirects:** the new HTML is parsed (entities decoded, odd spacing tolerated) and a change may not add or alter `<script>`, `<iframe>`/`<frame>`, `<object>`/`<embed>`, `<form>`, `<base>`, `<meta http-equiv=refresh>`, any `on...` handler, or a `javascript:`/`vbscript:`/`data:` URL. A page that already has one keeps it. Raw `<script`, `javascript:` and `on...=` text on added lines is also refused.
- **No links:** a path that is, or sits inside, a symbolic link is refused at proposal, at execution (`recheck`) and at write time; banner operations skip such pages with a note.
- **Byte-exact edits:** files are read and written as UTF-8 bytes. A page that uses CRLF keeps CRLF (only the edited lines change); a page that is not valid UTF-8 is refused rather than saved with replacement characters.
- **Branches:** `GITHUB_STAGING_BRANCH` and `GITHUB_MAIN_BRANCH` must differ (startup fails otherwise).
- **HTML sanity:** `html/head/body/nav/footer` tags must balance; an edit may not remove a `<nav>`, `<footer>`, `<body>` or `<html>` the page had; new pages need `html`, `head` and `body`.
- Edits are minimal: the model prefers `replacements` where each `old` text must match exactly once; whole-file content is for new pages.
- The editor-visible diff is trimmed for WhatsApp.

## Banner
One block between `<!-- swsa-banner:start -->` and `<!-- swsa-banner:end -->`, inserted right after the opening `<body>` tag as `"\n" + start + block + end`. Inline style only (site palette: `#BF0000` / white), text HTML-escaped (max 200 chars), optional `http(s)` link. `set_banner` replaces an existing banner on `SITE_BANNER_PAGES` and reports pages that are missing or already up to date; `clear_banner` removes it from **every** editable page that has one and restores each page byte for byte. Damaged markers stop the operation.

## Images
Orientation applied, **all metadata (EXIF/GPS) stripped**, downscaled to `SITE_IMAGE_MAX_WIDTH` (1600), re-encoded (JPEG q85, PNG stays PNG, WEBP ok; GIF refused), rejected over 1 MB or about 64 megapixels. Processed files wait in `<MEDIA_DIR>/site-proposals/` until the commit (then deleted) or the hourly cleanup removes them after 2 x the approval window.

## Commit format
```
site: <short summary>

Requested by <name> via WhatsApp
```
Committer identity is `GITHUB_COMMITTER_NAME` / `GITHUB_COMMITTER_EMAIL`.

## PR body
Summaries of each change, list of files, staging URL, who requested the changes and who asked for the PR.

## Failure cases (the action becomes FAILED and the user is told in plain words)
- A touched file changed on `staging` since the request: nothing is overwritten; ask again.
- Push rejected twice: try again.
- A write fails half way (disk full, a folder where a file is expected): everything half-written is discarded so the clone stays clean and the next request works.
- Merge conflict syncing from `main`: an admin must resolve it; the clone is left clean.
- GitHub rejects the token or the PR: a fixed, safe message (no response bodies, no token).
