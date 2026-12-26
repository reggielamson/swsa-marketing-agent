"""Guardrails for website edits (docs/06). Checked when a change is proposed and again at execution.

Everything here raises GuardError with a message that is safe to show to a WhatsApp user.
"""

import difflib
import re
from collections import Counter
from fnmatch import fnmatchcase
from html.parser import HTMLParser

from app.config import Settings

MAX_FILES = 10
MAX_CHANGED_LINES = 300
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif")
TEXT_EXTS = (".html", ".css")

# Never editable, whatever SITE_EDITABLE_PATHS says.
_BLOCKED_SEGMENT_PREFIXES = (".git", ".claude", ".env", ".htaccess", ".ds_store")
_BLOCKED_FIRST_SEGMENTS = {"marketing-assets"}
_BLOCKED_SUFFIXES = (".md", ".xlsx", ".key", ".pem", ".p12", ".php", ".js")

_SECRET = [
    re.compile(p)
    for p in (
        r"ghp_[A-Za-z0-9]{20,}",
        r"github_pat_[A-Za-z0-9_]{20,}",
        r"sk-ant-[A-Za-z0-9_-]{10,}",
        r"\bsk-[A-Za-z0-9]{20,}",
        r"\bAKIA[0-9A-Z]{16}\b",
        r"\bxox[baprs]-[A-Za-z0-9-]{10,}",
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        r"(?i)(token|secret|api[_-]?key|password|passwd)\s*[:=]\s*['\"]?[A-Za-z0-9/+_=-]{20,}",
    )
]
_SCRIPTY = re.compile(r"(?i)<\s*script|javascript\s*:|\son[a-z]+\s*=")

# Tags that can run code, load other sites into the page or send visitors elsewhere. A page that
# already has one keeps it; a change may not add or alter one.
_RISKY_TAGS = {"script", "iframe", "frame", "frameset", "object", "embed", "applet", "form", "base"}
_URL_ATTRS = {"href", "src", "action", "formaction", "data", "xlink:href", "poster", "background"}
_NO_SCRIPTS = "I can't add scripts, frames, forms, redirects or JavaScript handlers. An admin can."


class GuardError(Exception):
    """Safe to show to the user."""


def _match(pattern: str, path: str) -> bool:
    if pattern.endswith("/**"):
        return path.startswith(pattern[:-2])
    if "/" not in pattern:  # a bare pattern means the site root only
        return "/" not in path and fnmatchcase(path, pattern)
    return fnmatchcase(path, pattern)


def check_path(settings: Settings, path: str) -> str:
    """Return the normalised repo-relative path or raise GuardError."""
    if not isinstance(path, str) or not path.strip():
        raise GuardError("I need a file path.")
    if "\x00" in path or "\\" in path or path.startswith("/"):
        raise GuardError(f"I can't use the path '{path[:60]}'.")
    parts = [p for p in path.strip().split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        raise GuardError(f"I can't use the path '{path[:60]}'.")
    norm = "/".join(parts)
    if norm != norm.lower():
        raise GuardError(f"'{norm}': I only edit lowercase file names. An admin can edit that one.")
    if (
        any(seg.startswith(_BLOCKED_SEGMENT_PREFIXES) for seg in parts)
        or parts[0] in _BLOCKED_FIRST_SEGMENTS
        or norm.endswith(_BLOCKED_SUFFIXES)
    ):
        raise GuardError(f"'{norm}' is not something I'm allowed to edit.")
    if not any(_match(g.lower(), norm) for g in settings.editable_globs):
        raise GuardError(f"'{norm}' is outside the pages I'm allowed to edit.")
    return norm


def changed_lines(old: str | None, new: str | None) -> int:
    a = (old or "").splitlines()
    b = (new or "").splitlines()
    n = 0
    for line in difflib.unified_diff(a, b, lineterm="", n=0):
        if line.startswith(("+++", "---", "@@")):
            continue
        n += 1
    return n


def _added_lines(old: str | None, new: str | None) -> list[str]:
    before = Counter((old or "").splitlines())
    out = []
    for line in (new or "").splitlines():
        if before[line] > 0:
            before[line] -= 1
        else:
            out.append(line)
    return out


class _Tags(HTMLParser):
    WATCH = ("html", "head", "body", "nav", "footer")

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.opened = Counter()
        self.closed = Counter()

    def handle_starttag(self, tag, attrs):
        if tag in self.WATCH:
            self.opened[tag] += 1

    def handle_endtag(self, tag):
        if tag in self.WATCH:
            self.closed[tag] += 1


class _Risky(HTMLParser):
    """Collects risky markup as it is really parsed (entities decoded, odd spacing tolerated)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: Counter = Counter()

    def handle_starttag(self, tag, attrs):
        attrs = [(k.lower(), v or "") for k, v in attrs]
        if tag in _RISKY_TAGS:
            self.found[("tag", tag, tuple(sorted(attrs)))] += 1
        elif tag == "meta" and any(
            k == "http-equiv" and v.strip().lower() == "refresh" for k, v in attrs
        ):
            self.found[("refresh", tuple(sorted(attrs)))] += 1
        for k, v in attrs:
            if k.startswith("on") and k[2:].isalpha():
                self.found[("handler", tag, k, v)] += 1
            elif k == "srcdoc":
                self.found[("srcdoc", tag, v)] += 1
            elif k in _URL_ATTRS:
                norm = "".join(ch for ch in v if ord(ch) > 32 and not ch.isspace()).lower()
                is_image = tag == "img" and k == "src" and norm.startswith("data:image/")
                if norm.startswith(("javascript:", "vbscript:")) or (
                    norm.startswith("data:") and not is_image
                ):
                    self.found[("url", tag, k, norm)] += 1


def _adds_risky_markup(old: str | None, new: str) -> bool:
    def scan(html: str) -> Counter:
        p = _Risky()
        p.feed(html)
        p.close()
        return p.found

    before, after = scan(old or ""), scan(new)
    return any(n > before[k] for k, n in after.items())


def _tags(html: str) -> _Tags:
    p = _Tags()
    p.feed(html)
    p.close()
    return p


def check_html(old: str | None, new: str) -> None:
    t = _tags(new)
    for tag in _Tags.WATCH:
        if t.opened[tag] != t.closed[tag]:
            raise GuardError(f"That would leave a <{tag}> tag unclosed or unmatched.")
    if old is None:
        for tag in ("html", "head", "body"):
            if not t.opened[tag]:
                raise GuardError(f"A new page needs a <{tag}> section.")
        return
    before = _tags(old)
    for tag in _Tags.WATCH:
        if before.opened[tag] and not t.opened[tag]:
            raise GuardError(f"That would remove the page's <{tag}>.")


def check_changes(settings: Settings, changes: list[dict]) -> None:
    """changes: [{"path", "old": str|None, "new": str|None, "is_image": bool}]"""
    if len(changes) > MAX_FILES:
        raise GuardError(
            f"That touches {len(changes)} files (the limit is {MAX_FILES}). "
            "Please split it into smaller requests."
        )
    total = 0
    for c in changes:
        path = check_path(settings, c["path"])
        if c.get("is_image"):
            if not path.endswith(IMAGE_EXTS):
                raise GuardError(f"'{path}' is not an image file name.")
            continue
        if not path.endswith(TEXT_EXTS):
            raise GuardError(f"I can only edit .html and .css files, not '{path}'.")
        new = c.get("new")
        if new is None:
            raise GuardError(f"No new content was given for '{path}'.")
        total += changed_lines(c.get("old"), new)
        added = _added_lines(c.get("old"), new)
        if any(p.search(line) for line in added for p in _SECRET):
            raise GuardError(
                f"'{path}': that looks like it contains a secret or key, so I stopped."
            )
        if path.endswith(".html"):
            if any(_SCRIPTY.search(line) for line in added) or _adds_risky_markup(
                c.get("old"), new
            ):
                raise GuardError(f"'{path}': {_NO_SCRIPTS}")
            check_html(c.get("old"), new)
    if total > MAX_CHANGED_LINES:
        raise GuardError(
            f"That changes {total} lines (the limit is {MAX_CHANGED_LINES}). "
            "Please split it into smaller requests."
        )
