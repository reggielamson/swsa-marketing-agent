"""The local clone of the website repo, driven by the git CLI (docs/06).

Reads (`read`, `list_files`, `search`, `blob_sha`) look only at tracked files at HEAD. Writes happen
only in `apply_and_push`, called by the executor after an Approve tap. The GitHub token is handed to
git through a throwaway GIT_ASKPASS script and an environment variable; it is never put in the URL,
the git config, a log line or an error message.
"""

import asyncio
import logging
import os
import stat
import subprocess
import tempfile
import weakref
from pathlib import Path

from app.config import Settings

log = logging.getLogger("agent.site")


def _text(x: str | bytes | None) -> str:
    if isinstance(x, bytes):
        return x.decode("utf-8", "replace")
    return x or ""


class _PerLoopLock:
    """An asyncio lock per running event loop.

    Production has one loop, so this is one lock: one working clone, one site operation at a time.
    Tests run many short event loops in one process, and a plain asyncio.Lock binds to the first
    loop that contends it.
    """

    def __init__(self) -> None:
        self._locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            weakref.WeakKeyDictionary()
        )

    def _lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = self._locks.get(loop)
        if lock is None:
            lock = self._locks[loop] = asyncio.Lock()
        return lock

    async def acquire(self) -> None:
        await self._lock().acquire()

    def release(self) -> None:
        self._lock().release()

    async def __aenter__(self) -> None:
        await self.acquire()

    async def __aexit__(self, *exc) -> None:
        self.release()


SITE_LOCK = _PerLoopLock()


class SiteError(Exception):
    """User-safe message; never contains the token."""


def write_askpass(path: Path) -> Path:
    """Write the GIT_ASKPASS helper. It holds no secret: it reads the token from $SITE_GIT_TOKEN."""
    path.write_text(
        '#!/bin/sh\ncase "$1" in *sername*) echo x-access-token;; *) echo "$SITE_GIT_TOKEN";; esac\n'
    )
    path.chmod(stat.S_IRWXU)
    return path


class SiteConflict(SiteError):
    """Merging main into staging conflicted. A human must resolve it."""


class SiteRepo:
    def __init__(self, settings: Settings):
        self._s = settings
        self.dir = Path(settings.site_clone_dir)

    # ------------------------------------------------------------------ plumbing

    @property
    def _remote(self) -> str:
        return self._s.site_remote_url or f"https://github.com/{self._s.github_repo}.git"

    def _scrub(self, text: str) -> str:
        t = self._s.github_token
        return text.replace(t, "***") if t else text

    def _run(
        self, args: list[str], *, cwd: Path | None, auth: bool = False, binary: bool = False
    ) -> str | bytes:
        env = {
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        askpass = None
        try:
            if auth and self._s.github_token:
                fd, name = tempfile.mkstemp(prefix="askpass-", suffix=".sh")
                os.close(fd)
                askpass = write_askpass(Path(name))
                env["GIT_ASKPASS"] = str(askpass)
                env["SITE_GIT_TOKEN"] = self._s.github_token
            cmd = [
                "git",
                "-c",
                f"user.name={self._s.github_committer_name}",
                "-c",
                f"user.email={self._s.github_committer_email}",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ]
            r = subprocess.run(
                cmd,
                check=False,
                cwd=cwd,
                env=env,
                capture_output=True,
                timeout=120,
                # Text mode (universal newlines) would rewrite CRLF pages: reads that feed edits
                # use binary mode and decode themselves.
                **({} if binary else {"text": True, "errors": "replace"}),
            )
        except subprocess.TimeoutExpired as e:
            raise SiteError(f"git {args[0]} timed out") from e
        finally:
            if askpass:
                askpass.unlink(missing_ok=True)
        if r.returncode:
            err, out = (_text(r.stderr), _text(r.stdout))
            detail = self._scrub((err or out).strip())
            log.warning("git %s failed: %s", args[0], detail[:300])
            raise SiteError(
                f"git {args[0]} failed: {detail.splitlines()[-1][:200] if detail else ''}"
            )
        return r.stdout

    async def _git(self, *args: str, auth: bool = False) -> str:
        return await asyncio.to_thread(self._run, list(args), cwd=self._cwd(args), auth=auth)

    def _cwd(self, args) -> Path | None:
        return self.dir if (self.dir / ".git").exists() else None

    # ------------------------------------------------------------------ sync

    async def sync(self) -> None:
        """Clone if needed, hard-sync to origin/staging, merge origin/main if staging is behind."""
        s = self._s
        if not (self.dir / ".git").exists():
            self.dir.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(
                self._run, ["clone", "-q", self._remote, str(self.dir)], cwd=None, auth=True
            )
        if (await self._git("status", "--porcelain")).strip():
            raise SiteError("The site copy has uncommitted changes, so I stopped. Ask an admin.")
        await self._git("fetch", "-q", "origin", auth=True)
        staging, main = s.github_staging_branch, s.github_main_branch
        have_staging = bool(
            (await self._git("branch", "-r", "--list", f"origin/{staging}")).strip()
        )
        await self._git(
            "checkout", "-q", "-B", staging, f"origin/{staging if have_staging else main}"
        )
        behind = (await self._git("rev-list", "--count", f"HEAD..origin/{main}")).strip()
        if behind != "0":
            try:
                await self._git("merge", "--no-edit", "-q", f"origin/{main}")
            except SiteError as e:
                await self._git("merge", "--abort")
                raise SiteConflict(
                    "Merging main into staging has a conflict, so I stopped. An admin needs to "
                    "resolve it on GitHub."
                ) from e

    # ------------------------------------------------------------------ reads (tracked files at HEAD)

    def _read_run(self, args: list[str], *, binary: bool = False):
        try:
            return self._run(args, cwd=self.dir, binary=binary)
        except SiteError:
            return None

    def read(self, path: str) -> str | None:
        """Exact text of a tracked file at HEAD (line endings kept). None if it is missing or is
        not valid UTF-8, so a page in another encoding is never silently rewritten."""
        raw = self._read_run(["show", f"HEAD:{path}"], binary=True)
        if raw is None:
            return None
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def link_in_path(self, path: str) -> bool:
        """True if the path, or any folder above it, is a symbolic link in the working copy."""
        cur = self.dir
        for part in path.split("/"):
            cur = cur / part
            if cur.is_symlink():
                return True
            if not cur.exists():
                return False
        return False

    def list_files(self, prefix: str = "") -> list[str]:
        out = self._read_run(["ls-files", "-z"]) or ""
        files = [f for f in out.split("\0") if f]
        if prefix:
            p = prefix.rstrip("/")
            files = [f for f in files if f == p or f.startswith(p + "/")]
        return sorted(files)

    def search(self, query: str, limit: int = 20) -> list[tuple[str, int, str]]:
        out = self._read_run(["grep", "-n", "-I", "-F", "-i", "-z", "-e", query, "HEAD"]) or ""
        hits: list[tuple[str, int, str]] = []
        for rec in out.split("\n"):
            parts = rec.split("\0")
            if len(parts) < 3 or not parts[0].startswith("HEAD:"):
                continue
            try:
                hits.append((parts[0][5:], int(parts[1]), parts[2]))
            except ValueError:
                continue
            if len(hits) >= limit:
                break
        return hits

    def blob_sha(self, path: str) -> str | None:
        out = self._read_run(["rev-parse", f"HEAD:{path}"])
        return out.strip() if out else None

    # ------------------------------------------------------------------ write (executor only)

    def _assert_bases(self, files: list[dict]) -> None:
        """Every file must still be as it was when the change was proposed (same rule as recheck)."""
        for f in files:
            if "base_sha" not in f:
                continue
            current = self.blob_sha(f["path"])
            if f["base_sha"] is None:
                if current is not None:
                    raise SiteError(
                        f"{f['path']} already exists on staging now. Please ask me again."
                    )
            elif current != f["base_sha"]:
                raise SiteError(
                    f"{f['path']} changed on staging since you asked. Please ask me again."
                )

    def _write(self, f: dict) -> None:
        if self.link_in_path(f["path"]):
            raise SiteError(f"{f['path']} is (or is inside) a link, so I won't write to it.")
        target = (self.dir / f["path"]).resolve()
        try:
            rel = target.relative_to(self.dir.resolve())
        except ValueError as e:
            raise SiteError("Refusing to write outside the site copy.") from e
        if rel.parts and rel.parts[0] == ".git":
            raise SiteError("Refusing to write inside .git.")
        target.parent.mkdir(parents=True, exist_ok=True)
        if f.get("op") == "image":
            target.write_bytes(Path(f["image_path"]).read_bytes())
        else:
            target.write_bytes(f["content"].encode("utf-8"))

    async def _discard(self) -> None:
        """Throw away anything half-written so the next sync is not blocked by a dirty clone."""
        try:
            await self._git("reset", "-q", "--hard", "HEAD")
            await self._git("clean", "-fdq")
        except SiteError:
            log.exception("could not clean the site copy after a failed change")

    async def apply_and_push(self, files: list[dict], message: str) -> str:
        """Write the files, commit as the bot, push to staging. One resync-and-retry if rejected."""
        branch = self._s.github_staging_branch
        for attempt in range(2):
            self._assert_bases(files)
            try:
                for f in files:
                    self._write(f)
                await self._git("add", "-A")
                if not (await self._git("status", "--porcelain")).strip():
                    raise SiteError("Nothing to change: those files already look that way.")
                await self._git("commit", "-q", "-m", message)
            except Exception as e:
                await self._discard()
                if isinstance(e, SiteError):
                    raise
                raise SiteError("I couldn't write those files, so nothing was changed.") from e
            try:
                await self._git("push", "-q", "origin", f"HEAD:refs/heads/{branch}", auth=True)
            except SiteError:
                if attempt == 1:
                    raise SiteError(
                        "I couldn't push to staging because it keeps changing. Please try again."
                    ) from None
                await self.sync()  # drops our unpushed commit and picks up the new staging
                continue
            return (await self._git("rev-parse", "HEAD")).strip()
        raise AssertionError("unreachable")
