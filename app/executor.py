"""Runs an approved action. The ONLY code that calls Buffer, pushes the site or opens PRs.

The model never reaches this module: it is called from the button/yes handler after a human
taps Approve, and it re-checks ownership, role and status itself (docs/10).
"""

import json
import logging
import shutil
import sqlite3
from pathlib import Path

from app import actions, channels, db, site_ops
from app.buffer import BufferClient, BufferError
from app.config import Settings
from app.gateway import reply_text
from app.github import GitHubClient, GitHubError
from app.site_git import SITE_LOCK, SiteConflict, SiteRepo
from app.users import User

log = logging.getLogger("agent.executor")

STALE = "That draft is no longer active, so I haven't done anything. Send me a new request."


async def approve(
    settings: Settings,
    conn: sqlite3.Connection,
    wa,
    buffer: BufferClient,
    user: User,
    action_id: int,
    site: SiteRepo | None = None,
    github: GitHubClient | None = None,
) -> None:
    actions.expire_stale(conn)  # an approval tap after the 24h window must not run
    action = actions.get(conn, action_id)
    if action is None or (action["user_phone"] != user.phone and user.role != "admin"):
        await reply_text(conn, wa, user, STALE)
        return
    if not actions.can_approve(user.role, action["kind"]):
        db.audit(conn, user.phone, "approval_denied", {"action_id": action_id})
        await reply_text(conn, wa, user, "Only an admin can approve that.")
        return
    kind = action["kind"]
    if kind in ("site_commit", "site_pr") and not (
        site if kind == "site_commit" else github and settings.site_enabled
    ):
        await reply_text(
            conn, wa, user, "Website changes aren't set up yet, so I haven't done anything."
        )
        return
    # Atomic: only one tap can win. A double tap or stale button gets False here.
    if not actions.transition(conn, action_id, "AWAITING_APPROVAL", "EXECUTING"):
        await reply_text(conn, wa, user, STALE)
        return
    db.audit(conn, user.phone, "approved", {"action_id": action_id, "kind": action["kind"]})
    try:
        if kind == "social_post":
            await _post_social(settings, conn, wa, buffer, user, action_id, action["payload"])
        elif kind == "site_commit":
            await _push_site(settings, conn, wa, user, action_id, action["payload"], site)
        else:
            await _open_pr(settings, conn, wa, user, action_id, action["payload"], github)
    except Exception:
        log.exception("executor crashed")
        actions.transition(conn, action_id, "EXECUTING", "FAILED")
        db.audit(conn, user.phone, "execution_failed", {"action_id": action_id})
        where = "Buffer" if kind == "social_post" else "the staging site and GitHub"
        await reply_text(
            conn,
            wa,
            user,
            f"Sorry, something went wrong and nothing was confirmed. Please check {where} "
            "before trying again.",
        )


async def _post_social(settings, conn, wa, buffer, user, action_id, payload) -> None:
    caption, media_id = payload["caption"], payload.get("media_id")
    media_kind, targets = payload.get("media_kind"), payload["channels"]

    asset_id = None
    if media_id is not None:
        row = conn.execute("SELECT path FROM media WHERE id=?", (media_id,)).fetchone()
        if row is None or not Path(row["path"]).is_file():
            actions.transition(conn, action_id, "EXECUTING", "FAILED")
            await reply_text(conn, wa, user, "I no longer have that file. Please send it again.")
            return
        try:
            asset_id = await buffer.upload_file(Path(row["path"]))  # once, reused per channel
        except BufferError as e:
            actions.transition(conn, action_id, "EXECUTING", "FAILED")
            db.audit(
                conn, user.phone, "execution_failed", {"action_id": action_id, "step": "upload"}
            )
            await reply_text(conn, wa, user, f"The upload to Buffer failed: {e}")
            return

    ok: list[str] = []
    failed: list[tuple[str, str]] = []
    for ch in targets:
        name = channels.label(ch, media_kind)
        try:
            post_id = await buffer.create_post(
                channel=ch,
                text=caption,
                asset_id=asset_id,
                media_kind=media_kind,
                draft=settings.buffer_save_to_draft,
            )
            _record(conn, action_id, ch, post_id, "created", None)
            ok.append(name)
        except BufferError as e:
            _record(conn, action_id, ch, None, "error", str(e))
            failed.append((name, str(e)))

    actions.transition(conn, action_id, "EXECUTING", "DONE" if ok else "FAILED")
    db.audit(
        conn,
        user.phone,
        "executed",
        {
            "action_id": action_id,
            "ok": [c for c in targets if channels.label(c, media_kind) in ok],
            "failed": len(failed),
            "draft_mode": settings.buffer_save_to_draft,
        },
    )
    await reply_text(conn, wa, user, _summary(settings.buffer_save_to_draft, ok, failed))


def _record(conn, action_id, channel, post_id, status, error) -> None:
    conn.execute(
        "INSERT INTO social_posts (action_id, channel, buffer_post_id, status, error, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (action_id, channel, post_id, status, error, db.iso(db.now())),
    )
    conn.commit()


def _summary(draft_mode: bool, ok: list[str], failed: list[tuple[str, str]]) -> str:
    lines = []
    if ok:
        joined = ", ".join(ok)
        if draft_mode:
            lines.append(f"Saved as drafts in Buffer (nothing was published): {joined}.")
        else:
            lines.append(f"Sent to Buffer to publish now: {joined}.")
    for name, err in failed:
        lines.append(f"Could not post to {name}: {err}")
    if failed and ok:
        lines.append("The others went through, so don't resend the whole post.")
    return "\n".join(lines)


# ---------------------------------------------------------------- website (docs/06)


def _owner_name(conn: sqlite3.Connection, phone: str) -> str:
    row = conn.execute("SELECT name FROM users WHERE phone=?", (phone,)).fetchone()
    return row["name"] if row else "a staff member"


def _staging_link(settings: Settings, paths: list[str]) -> str:
    base = settings.staging_url.rstrip("/")
    if not base:
        return ""
    html = [p for p in paths if p.endswith(".html")]
    if len(paths) == 1 and len(html) == 1 and html[0] != "index.html":
        return f"{base}/{html[0]}"
    return f"{base}/"


def _drop_proposal_files(payload: dict) -> None:
    """Remove the processed-image scratch directories created when the proposal was made."""
    for f in payload.get("files", []):
        ip = f.get("image_path")
        if ip and Path(ip).parent.parent.name == "site-proposals":
            shutil.rmtree(Path(ip).parent, ignore_errors=True)


async def _fail(conn, wa, user, action_id, text: str, step: str) -> None:
    actions.transition(conn, action_id, "EXECUTING", "FAILED")
    db.audit(conn, user.phone, "execution_failed", {"action_id": action_id, "step": step})
    await reply_text(conn, wa, user, text)


async def _push_site(settings, conn, wa, user, action_id, payload, site: SiteRepo) -> None:
    owner = _owner_name(conn, actions.get(conn, action_id)["user_phone"])
    message = f"site: {payload['summary']}\n\nRequested by {owner} via WhatsApp"
    try:
        async with SITE_LOCK:
            await site.sync()
            site_ops.recheck(settings, site, payload)
            sha = await site.apply_and_push(payload["files"], message)
    except SiteConflict as e:
        await _fail(conn, wa, user, action_id, str(e), "sync")
        return
    except site_ops.USER_ERRORS as e:
        await _fail(conn, wa, user, action_id, f"I didn't change anything on the site. {e}", "push")
        return
    paths = [f["path"] for f in payload["files"]]
    conn.execute(
        "INSERT INTO website_changes (action_id, commit_sha, files, created_at) VALUES (?,?,?,?)",
        (action_id, sha, json.dumps(paths), db.iso(db.now())),
    )
    conn.commit()
    actions.transition(conn, action_id, "EXECUTING", "DONE")
    db.audit(
        conn, user.phone, "executed", {"action_id": action_id, "files": paths, "sha": sha[:10]}
    )
    _drop_proposal_files(payload)
    link = _staging_link(settings, paths)
    lines = [f"Pushed to staging: {link}" if link else "Pushed to staging."]
    lines.append("The staging site can take a minute to update.")
    lines.append(
        'When it looks right, say "publish" and an admin can open the pull request to main.'
    )
    await reply_text(conn, wa, user, "\n".join(lines))


async def _open_pr(settings, conn, wa, user, action_id, payload, github: GitHubClient) -> None:
    head, base = settings.github_staging_branch, settings.github_main_branch
    ids = payload["commit_action_ids"]
    marks = ",".join("?" * len(ids))
    commits = conn.execute(
        "SELECT a.id, a.user_phone, a.payload, w.files FROM pending_actions a "
        f"LEFT JOIN website_changes w ON w.action_id = a.id WHERE a.id IN ({marks}) ORDER BY a.id",
        ids,
    ).fetchall()
    try:
        existing = await github.find_open_pr(head, base)
        if existing:
            url = existing["html_url"]
            note = "A pull request from staging to main is already open"
        else:
            summaries, files, people = [], [], []
            for c in commits:
                summaries.append(json.loads(c["payload"]).get("summary", ""))
                files += json.loads(c["files"] or "[]")
                people.append(_owner_name(conn, c["user_phone"]))
            link = _staging_link(settings, [])
            body = (
                "Changes made through the SWSA marketing assistant:\n"
                + "\n".join(f"- {t}" for t in summaries)
                + "\n\nFiles: "
                + ", ".join(sorted(set(files)))
                + (f"\nStaging: {link}" if link else "")
                + f"\nRequested by: {', '.join(sorted(set(people)))}"
                + f"\nPR requested by: {user.name} via WhatsApp"
            )
            title = f"site: {payload.get('summary') or 'website changes'}"[:72]
            pr = await github.open_pr(head, base, title, body)
            url, note = pr["html_url"], "Opened the pull request from staging to main"
    except GitHubError as e:
        await _fail(conn, wa, user, action_id, str(e), "pr")
        return
    conn.execute(
        f"UPDATE website_changes SET pr_url=? WHERE pr_url IS NULL AND action_id IN ({marks})",
        [url, *ids],
    )
    conn.commit()
    actions.transition(conn, action_id, "EXECUTING", "DONE")
    db.audit(conn, user.phone, "executed", {"action_id": action_id, "pr": url})
    await reply_text(
        conn, wa, user, f"{note}: {url}\nA person still needs to review and merge it on GitHub."
    )
