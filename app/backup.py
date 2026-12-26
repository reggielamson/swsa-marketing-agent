"""SQLite backups: online copy, verify, prune, restore (docs/09).

CLI (run inside the app container so paths match):
  python -m app.backup create               -> /data/backups/agent-YYYY-MM-DD.db (+ prune old)
  python -m app.backup verify FILE
  python -m app.backup restore FILE         -> replaces DATABASE_PATH (stop the app first)
"""

import argparse
import re
import shutil
import sqlite3
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

_NAME = re.compile(r"agent-(\d{4}-\d{2}-\d{2})\.db")


class BackupError(Exception):
    pass


def verify(path: str | Path) -> int:
    """Return the schema version if `path` is a healthy agent database, else raise."""
    p = Path(path)
    if not p.is_file():
        raise BackupError(f"not found: {p}")
    try:
        # immutable: no -wal/-shm files are needed or created, so this works on any backup file
        conn = sqlite3.connect(f"file:{p}?mode=ro&immutable=1", uri=True)
        try:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BackupError(f"integrity check failed: {p}")
            tables = {
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            missing = {"users", "messages", "media", "pending_actions", "audit_log"} - tables
            if missing:
                raise BackupError(f"not an agent database, missing {sorted(missing)}")
            return conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.DatabaseError as e:
        raise BackupError(f"unreadable database: {e}") from e


def create_backup(
    src: str | Path, dest_dir: str | Path, keep_days: int = 14, today: date | None = None
) -> Path:
    """Copy `src` with SQLite's online backup API (safe while the app is writing), verify the
    copy, then delete backups older than `keep_days`."""
    today = today or datetime.now(UTC).date()
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / f"agent-{today.isoformat()}.db"
    tmp = dest_dir / f".agent-{today.isoformat()}.db.part"
    tmp.unlink(missing_ok=True)
    source = sqlite3.connect(src)  # not read-only: a WAL database needs its -shm to be readable
    try:
        target = sqlite3.connect(tmp)
        try:
            source.backup(target)
            # Make the copy one self-contained file (no -wal/-shm) so it can be moved or opened anywhere.
            target.execute("PRAGMA journal_mode=DELETE")
        finally:
            target.close()
    finally:
        source.close()
    try:
        verify(tmp)
    except BackupError:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(final)
    prune(dest_dir, keep_days, today)
    return final


def prune(dest_dir: str | Path, keep_days: int, today: date | None = None) -> list[Path]:
    today = today or datetime.now(UTC).date()
    cutoff = today - timedelta(days=keep_days)
    removed = []
    for f in Path(dest_dir).glob("agent-*.db"):
        m = _NAME.fullmatch(f.name)
        if m and date.fromisoformat(m.group(1)) < cutoff:
            f.unlink()
            removed.append(f)
    return removed


def restore(backup: str | Path, dest: str | Path) -> Path | None:
    """Replace `dest` with a verified backup. The old file is kept as `<dest>.pre-restore-<ts>`.

    The app must be stopped. Stale WAL/SHM files are removed so they cannot be replayed over
    the restored data. Returns the path of the saved old database, if there was one.
    """
    verify(backup)
    dest = Path(dest)
    saved = None
    if dest.exists():
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        saved = dest.with_name(f"{dest.name}.pre-restore-{stamp}")
        shutil.copy2(dest, saved)
    for suffix in ("-wal", "-shm"):
        Path(str(dest) + suffix).unlink(missing_ok=True)
    tmp = dest.with_name(dest.name + ".restoring")
    shutil.copy2(backup, tmp)
    tmp.replace(dest)
    verify(dest)
    return saved


def main(argv: list[str] | None = None) -> int:
    from app.config import get_settings

    ap = argparse.ArgumentParser(prog="app.backup")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("create")
    v = sub.add_parser("verify")
    v.add_argument("file")
    r = sub.add_parser("restore")
    r.add_argument("file")
    a = ap.parse_args(argv)
    s = get_settings()
    try:
        if a.cmd == "create":
            out = create_backup(s.database_path, s.backup_dir, s.backup_keep_days)
            print(f"backup ok: {out} (schema v{verify(out)})")
        elif a.cmd == "verify":
            print(f"ok: schema v{verify(a.file)}")
        else:
            saved = restore(a.file, s.database_path)
            print(f"restored {a.file} -> {s.database_path}; previous saved as {saved}")
    except BackupError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
