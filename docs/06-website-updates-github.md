# 06 - Website Updates via GitHub

## Setup
The site repo (`GITHUB_REPO`) is HTML with some small JS/PHP. The agent keeps a local clone at `SITE_CLONE_DIR`. Plesk deploys the `staging` branch to a review site (`STAGING_URL`) and `main` to production; the agent does not deploy.

Auth: a fine-grained PAT (`GITHUB_TOKEN`) limited to this repo with Contents: read/write and Pull requests: read/write. Branch protection on `main` requires a PR and blocks direct pushes, so the agent physically cannot push to `main`.

## Flow
1. **Sync:** fetch; check out `staging`; if it is behind `main`, merge `main` into it. Refuse to continue if the working tree is dirty.
2. **Edit:** the agent uses `list_site_files`, `read_site_file`, `search_site`, then `propose_site_edit`.
3. **Check:** run guardrails (below). Return the diff to the agent.
4. **Approve (commit):** user sees a diff summary and taps Approve. The executor commits and pushes to `staging`.
5. **Review:** Plesk deploys; the agent sends `STAGING_URL`.
6. **Approve (PR):** when the user says it looks good, the agent requests approval to open a PR. Only `admin` can approve this. The executor opens PR `staging` -> `main` and sends the link.
7. A human reviews and merges on GitHub.

If a staging commit is later rejected, the user asks for changes and the flow repeats with new commits on `staging`.

## Guardrails
- **Path allowlist:** editable only under configured paths (default: whole repo except blocked).
- **Blocked files:** `.git/`, `.github/`, `.env*`, `*.key`, `wp-config.php`, `config*.php`, anything matching secrets patterns, `.htaccess` unless an admin explicitly allows.
- **Size cap:** diff over 300 changed lines or more than 10 files requires splitting.
- **Syntax checks:** `php -l` for PHP, HTML parse check, `node --check` for JS.
- **No binary writes** except images the user sent, placed in an `images/` path.
- **Secret scan:** reject diffs that add strings resembling keys/tokens.
- Edits must be minimal; the agent must not reformat unrelated code.

## Commit format
```
site: <short summary>

Requested by <name> via WhatsApp
```
Committer identity is a bot user configured in git config.

## PR body
Summary of changes, list of files, staging URL, requester name.

## Failure cases
- Push rejected (staging moved): re-sync and retry once, else report.
- Merge conflict syncing from main: stop and tell an admin; do not auto-resolve.
