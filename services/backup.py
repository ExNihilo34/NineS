"""Daily copies of the NineS database (trip journal, stops, history, learned strategy)."""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from pathlib import Path

logger = logging.getLogger("nines.backup")

BACKUP_INTERVAL_SECONDS = 24 * 3600
KEEP_BACKUPS = 14


def backup_dir(db_path: Path) -> Path:
    return db_path.parent / "backups"


def _all_backups(out_dir: Path) -> list[Path]:
    """NineS backups plus any left from before the 9S -> NineS rename, oldest first."""
    files = list(out_dir.glob("nines_companion-*.db")) + list(out_dir.glob("9s_companion-*.db"))
    return sorted(files, key=lambda f: f.stat().st_mtime)


def latest_backup(db_path: Path) -> Path | None:
    files = _all_backups(backup_dir(db_path)) if backup_dir(db_path).exists() else []
    return files[-1] if files else None


def _backup_now(db_path: Path) -> Path:
    out_dir = backup_dir(db_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"nines_companion-{time.strftime('%Y-%m-%d')}.db"
    tmp = out.with_suffix(".db.tmp")
    # SQLite's online backup API makes a consistent copy even while NineS is writing.
    src = sqlite3.connect(str(db_path), timeout=15)
    try:
        dst = sqlite3.connect(str(tmp))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    tmp.replace(out)
    for old in _all_backups(out_dir)[:-KEEP_BACKUPS]:
        try:
            old.unlink()
        except OSError:
            pass
    return out


async def backup_once(db_path: Path) -> Path | None:
    if not db_path.exists():
        return None
    try:
        out = await asyncio.to_thread(_backup_now, db_path)
        logger.info("Backed up database to %s", out)
        return out
    except Exception:
        logger.exception("Database backup failed")
        return None


async def backup_loop(db_path: Path) -> None:
    """Back up at startup if today's copy is missing, then once a day."""
    while True:
        latest = latest_backup(db_path)
        if latest is None or latest.stat().st_mtime < time.time() - BACKUP_INTERVAL_SECONDS + 600:
            await backup_once(db_path)
        await asyncio.sleep(3600)
