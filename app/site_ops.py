"""Build and re-check website change proposals (docs/06, M4 design).

Nothing here changes the clone: proposals are computed from `git show HEAD:<path>` reads, checked by
`site_guard`, and returned as a payload that is stored with the pending action. Only the executor
applies a payload (after an Approve tap), and it calls `recheck` first.
"""

import difflib
import secrets
import shutil
import time
from pathlib import Path
from typing import TypedDict

from app.banner import BannerError, clear_banner, has_banner, set_banner
from app.config import Settings
from app.images import ImageError, process_image
from app.site_git import SITE_LOCK, SiteError, SiteRepo
from app.site_guard import GuardError, changed_lines, check_changes, check_path


class ProposalError(Exception):
    """Safe to show to the user."""


# Everything a model tool call should turn into an error result instead of crashing the turn.
USER_ERRORS = (ProposalError, GuardError, BannerError, ImageError, SiteError)


class Proposal(TypedDict):
    summary: str
    files: list[dict]
    diff: str
    lines_changed: int
    banner: str | None  # "set" | "clear" | None
    notes: list[str]


def proposals_dir(settings: Settings) -> Path:
    return Path(settings.media_dir) / "site-proposals"


def cleanup_proposals(settings: Settings, max_age_hours: float) -> int:
    """Delete processed-image scratch folders older than `max_age_hours`. Returns how many."""
    base = proposals_dir(settings)
    if not base.is_dir():
        return 0
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for d in base.iterdir():
        if d.is_dir() and d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)
            removed += 1
    return removed


async def ensure_synced(repo: SiteRepo) -> None:
    """Bring the clone up to date (serialised with the executor, which also holds SITE_LOCK)."""
    async with SITE_LOCK:
        await repo.sync()


def _summary(text: str) -> str:
    text = " ".join((text or "").split())
    if not text:
        raise ProposalError("I need a short summary of the change.")
    return text[:100]


def _finish(
    settings: Settings,
    changes: list[dict],
    files: list[dict],
    summary: str,
    banner: str | None,
    notes: list[str],
) -> Proposal:
    check_changes(settings, changes)
    return {
        "summary": _summary(summary),
        "files": files,
        "diff": render_diff(changes),
        "lines_changed": sum(
            changed_lines(c["old"], c["new"]) for c in changes if not c["is_image"]
        ),
        "banner": banner,
        "notes": notes,
    }


def _text_entry(path: str, old: str | None, new: str, base: str | None) -> tuple[dict, dict]:
    change = {"path": path, "old": old, "new": new, "is_image": False}
    file = {
        "path": path,
        "op": "modify" if old is not None else "create",
        "content": new,
        "image_path": None,
        "base_sha": base,
    }
    return change, file


def _uniform_crlf(text: str) -> bool:
    return "\r\n" in text and text.count("\n") == text.count("\r\n")


def _as_crlf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def _load(repo: SiteRepo, path: str) -> str:
    text = repo.read(path)
    if text is None:
        raise ProposalError(f"'{path}' isn't a plain text file I can edit safely.")
    return text


def _apply_replacements(path: str, text: str, replacements: list[dict]) -> str:
    """Each `old` must occur exactly once in the text as it stands at that step."""
    if not replacements:
        raise ProposalError(f"No replacements were given for '{path}'.")
    for r in replacements:
        old, new = r.get("old"), r.get("new")
        if not isinstance(old, str) or not old:
            raise ProposalError(f"A replacement for '{path}' had empty text to find.")
        if not isinstance(new, str):
            raise ProposalError(f"A replacement for '{path}' had no new text.")
        n = text.count(old)
        if n == 0:
            raise ProposalError(f"I couldn't find that text in '{path}': {old[:60]!r}")
        if n > 1:
            raise ProposalError(
                f"That text appears {n} times in '{path}'. Include more surrounding text so it "
                "matches exactly once."
            )
        text = text.replace(old, new, 1)
    return text


def propose_edit(
    settings: Settings,
    repo: SiteRepo,
    edits: list[dict],
    summary: str,
    media: dict[int, Path] | None = None,
) -> Proposal:
    """edits, one per file: {"path", "content"} (whole new file; created if missing),
    {"path", "replacements": [{"old", "new"}]} (each `old` must match exactly once), or
    {"path", "media_id"} (an image the user sent)."""
    if not edits:
        raise ProposalError("There is nothing to change.")
    changes: list[dict] = []
    files: list[dict] = []
    seen: set[str] = set()
    for e in edits:
        path = check_path(settings, e.get("path"))
        if path in seen:
            raise ProposalError(f"'{path}' appears twice in one change.")
        seen.add(path)
        if repo.link_in_path(path):
            raise ProposalError(f"'{path}' is (or is inside) a link, so I won't edit it.")
        base = repo.blob_sha(path)
        if "media_id" in e:
            src = (media or {}).get(e["media_id"])
            if src is None or not Path(src).is_file():
                raise ProposalError(
                    f"I can't find that media file (id {e['media_id']}). Please send it again."
                )
            dest = proposals_dir(settings) / secrets.token_hex(8)
            img = process_image(Path(src), dest, settings.site_image_max_width, Path(path).stem)
            want = ".jpg" if Path(path).suffix.lower() == ".jpeg" else Path(path).suffix.lower()
            if img.ext != want:
                img.path.unlink(missing_ok=True)
                raise ProposalError(
                    f"'{path}' ends in {want or 'no extension'} but that picture is a {img.ext} "
                    f"file. Use a {img.ext} name, or send a matching picture."
                )
            kind = "replaces the existing image" if base else "new image"
            changes.append(
                {
                    "path": path,
                    "old": None,
                    "new": None,
                    "is_image": True,
                    "note": f"{kind}, {img.width}x{img.height} px, {max(1, img.size // 1024)} KB",
                }
            )
            files.append(
                {
                    "path": path,
                    "op": "image",
                    "content": None,
                    "image_path": str(img.path),
                    "base_sha": base,
                }
            )
            continue
        if "replacements" in e:
            if not base:
                raise ProposalError(f"'{path}' doesn't exist, so I can't replace text in it.")
            current = _load(repo, path)
            crlf = _uniform_crlf(current)
            new = _apply_replacements(
                path, current.replace("\r\n", "\n") if crlf else current, e["replacements"]
            )
            if crlf:  # keep the page's own line endings, so only the edited lines change
                new = _as_crlf(new)
            change, file = _text_entry(path, current, new, base)
            changes.append(change)
            files.append(file)
            continue
        new = e.get("content")
        if not isinstance(new, str):
            raise ProposalError(f"No new content was given for '{path}'.")
        old = _load(repo, path) if base else None
        if old is not None and _uniform_crlf(old):
            new = _as_crlf(new)
        if old is not None and old == new:
            raise ProposalError(f"'{path}' already looks that way, so there is nothing to change.")
        change, file = _text_entry(path, old, new, base)
        changes.append(change)
        files.append(file)
    return _finish(settings, changes, files, summary, None, [])


def propose_banner(settings: Settings, repo: SiteRepo, text: str, link: str | None) -> Proposal:
    changes, files, notes = [], [], []
    for page in settings.banner_pages:
        path = check_path(settings, page)
        if repo.link_in_path(path):
            notes.append(f"{path} is a link, so I skipped it")
            continue
        old = repo.read(path)
        if old is None:
            notes.append(f"{path} was not found (or isn't plain text), so I skipped it")
            continue
        new = set_banner(old, text, link)
        if new == old:
            notes.append(f"{path} already has this banner")
            continue
        change, file = _text_entry(path, old, new, repo.blob_sha(path))
        changes.append(change)
        files.append(file)
    if not files:
        raise ProposalError("Every page already has that banner, so there is nothing to change.")
    n = len(files)
    summary = f"Banner on {n} page{'s' if n != 1 else ''}: {' '.join(text.split())[:60]}"
    return _finish(settings, changes, files, summary, "set", notes)


def propose_clear_banner(settings: Settings, repo: SiteRepo) -> Proposal:
    changes, files = [], []
    for path in repo.list_files():
        if not path.endswith(".html"):
            continue
        try:
            path = check_path(settings, path)
        except GuardError:
            continue
        if repo.link_in_path(path):
            continue
        old = repo.read(path)
        if old is None or not has_banner(old):
            continue
        change, file = _text_entry(path, old, clear_banner(old), repo.blob_sha(path))
        changes.append(change)
        files.append(file)
    if not files:
        raise ProposalError("I found no banner on any page, so there is nothing to remove.")
    n = len(files)
    return _finish(
        settings, changes, files, f"Remove banner from {n} page{'s' if n != 1 else ''}", "clear", []
    )


def render_diff(changes: list[dict], max_lines: int = 40) -> str:
    """A WhatsApp-sized summary: per-file header, then only changed lines, trimmed with a count."""
    lines: list[str] = []
    for c in changes:
        path, old, new = c["path"], c.get("old"), c.get("new")
        if c.get("is_image"):
            lines.append(f"{path} ({c.get('note', 'image')})")
            continue
        if old is None:
            body = [f"+ {ln}" for ln in (new or "").splitlines()]
            lines.append(f"{path} (new page, {len(body)} lines)")
            lines.extend(body[:8])
            if len(body) > 8:
                lines.append(f"...and {len(body) - 8} more lines in this page")
            continue
        body = []
        for ln in difflib.unified_diff(
            old.splitlines(), (new or "").splitlines(), lineterm="", n=0
        ):
            if ln.startswith(("+++", "---", "@@")):
                continue
            body.append(f"{ln[0]} {ln[1:].strip()}")
        adds = sum(1 for b in body if b.startswith("+"))
        lines.append(f"{path} (+{adds} -{len(body) - adds})")
        lines.extend(body)
    if len(lines) > max_lines:
        extra = len(lines) - max_lines
        lines = [*lines[:max_lines], f"...and {extra} more line{'s' if extra != 1 else ''}"]
    return "\n".join(lines)


def recheck(settings: Settings, repo: SiteRepo, payload: dict) -> None:
    """Run at execution time against a freshly synced clone: nothing may have moved underneath."""
    changes = []
    for f in payload["files"]:
        path = check_path(settings, f["path"])
        if repo.link_in_path(path):
            raise SiteError(f"{path} is (or is inside) a link, so I won't change it.")
        current = repo.blob_sha(path)
        if f.get("base_sha") is None:
            if current is not None:
                raise SiteError(f"{path} already exists on staging now. Please ask me again.")
        elif current != f["base_sha"]:
            raise SiteError(f"{path} changed on staging since you asked. Please ask me again.")
        if f["op"] == "image":
            ip = f.get("image_path")
            if not ip or not Path(ip).is_file():
                raise SiteError("The picture is no longer available. Please send it again.")
            changes.append({"path": path, "old": None, "new": None, "is_image": True})
        else:
            old = repo.read(path) if current else None
            changes.append({"path": path, "old": old, "new": f["content"], "is_image": False})
    check_changes(settings, changes)
