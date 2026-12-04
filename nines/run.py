"""Supervised NineS entry point: ``python -m nines.run``.

* Logs go to ``<base-dir>/logs/nines.log`` (default base dir: the current
  folder), with timestamps. Any startup or runtime error is logged with its full
  traceback and the process exits with a non-zero code. It never uses
  ``os._exit(0)``.
* The heartbeat (health.json every 60 s) starts only from :func:`on_ready`,
  after Discord has connected. A crash loop therefore never looks healthy.
* ``--dry-run`` / ``DRY_RUN=1`` logs what would happen and returns 0 without
  importing discord or opening any network connection.
* With ``TRIUMVIRATE_SANDBOX=1`` a real Discord connection is refused, and the
  ``.env`` file is not read.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import logging
import os
import re
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from . import AGENT_NAME, RUNTIME_VERSION
from .health import start_heartbeat

AGENT_DIR = Path(__file__).resolve().parent.parent
LOG_FILE_NAME = "nines.log"
TOKEN_ENV_NAMES = ("DISCORD_TOKEN", "DISCORD_BOT_TOKEN")
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

logger = logging.getLogger("nines.run")

_heartbeats: dict[Path, threading.Thread] = {}
_heartbeats_lock = threading.Lock()


class _RedactTokens(logging.Filter):
    """Blank out ``token=...`` and ``Bearer ...`` values in log lines."""

    _patterns = (
        (re.compile(r"(token=)[^&\s\"']+", re.IGNORECASE), r"\1<hidden>"),
        (re.compile(r"(Bearer\s+)[^\s\"']+", re.IGNORECASE), r"\1<hidden>"),
    )

    def _clean(self, text: str) -> str:
        for pattern, replacement in self._patterns:
            text = pattern.sub(replacement, text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._clean(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._clean(a) if isinstance(a, str) else a for a in record.args)
        return True


def setup_file_logging(base_dir: Path) -> Path:
    """Attach a rotating, timestamped ``logs/nines.log`` handler to the root logger."""
    log_dir = Path(base_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = (log_dir / LOG_FILE_NAME).resolve()

    root = logging.getLogger()
    if root.level == logging.NOTSET or root.level > logging.INFO:
        root.setLevel(logging.INFO)
    for handler in root.handlers:
        if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename).resolve() == log_path:
            return log_path

    handler = RotatingFileHandler(log_path, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.addFilter(_RedactTokens())
    root.addHandler(handler)
    return log_path


def _setup_console_logging() -> None:
    if os.environ.get("NINES_SERVICE") == "1":
        return
    root = logging.getLogger()
    if any(type(h) is logging.StreamHandler for h in root.handlers):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.addFilter(_RedactTokens())
    root.addHandler(handler)


def on_ready(base_dir: Path, version: str, announce: Callable[[str], None]) -> threading.Thread:
    """Called once Discord has connected: start the heartbeat and announce the version.

    Idempotent per base_dir. A reconnect does not start a second heartbeat thread.
    """
    key = Path(base_dir).resolve()
    with _heartbeats_lock:
        existing = _heartbeats.get(key)
        if existing is not None and existing.is_alive():
            return existing
        thread = start_heartbeat(Path(base_dir), version)
        _heartbeats[key] = thread
    announce(f"{AGENT_NAME} v{version} up")
    return thread


def _sandbox() -> bool:
    return os.environ.get("TRIUMVIRATE_SANDBOX") == "1"


def _load_dotenv(path: Path) -> None:
    """Read KEY=VALUE lines from the agent's own .env without overriding the environment."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def _discord_token() -> str | None:
    for name in TOKEN_ENV_NAMES:
        value = os.environ.get(name)
        if value is not None and value.strip():
            return value.strip()
    return None


def _run_legacy(on_ready_callback: Callable[[], object]) -> None:
    """Run the full NineS bot (run.py in the agent folder) with our on_ready hook."""
    agent_dir = str(AGENT_DIR)
    if agent_dir not in sys.path:
        sys.path.insert(0, agent_dir)
    legacy = importlib.import_module("run")
    asyncio.run(legacy.main(on_ready=on_ready_callback))


def _exit_code(exc: SystemExit) -> int:
    code = exc.code
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m nines.run",
        description="Start NineS; exit non-zero on any error; heartbeat only after Discord is ready.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log intended actions (Discord connection, heartbeat) without performing them.",
    )
    parser.add_argument(
        "--base-dir",
        default=None,
        help="Folder for logs/ and the heartbeat (default: current folder).",
    )
    return parser


def _start(
    dry_run: bool,
    base_dir: Path,
    runner: Callable[[Callable[[], object]], None],
) -> int:
    if dry_run:
        logger.info(
            "dry run: would connect to discord and start the heartbeat on on_ready "
            "(%s v%s); nothing was sent and no connection was opened",
            AGENT_NAME,
            RUNTIME_VERSION,
        )
        return 0

    if not _sandbox():
        _load_dotenv(AGENT_DIR / ".env")

    if _discord_token() is None:
        raise RuntimeError(
            "No Discord bot token: set DISCORD_BOT_TOKEN (or DISCORD_TOKEN) in .env. "
            "NineS will not report healthy without a Discord connection."
        )

    if _sandbox():
        raise RuntimeError(
            "sandbox: refusing to connect to discord (TRIUMVIRATE_SANDBOX=1); "
            "NineS did not connect and is exiting non-zero"
        )

    def _ready() -> threading.Thread:
        return on_ready(base_dir, RUNTIME_VERSION, logger.info)

    logger.info("Starting %s v%s; heartbeat waits for Discord on_ready", AGENT_NAME, RUNTIME_VERSION)
    runner(_ready)
    return 0


def main(
    argv: list[str] | None = None,
    runner: Callable[[Callable[[], object]], None] | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    base_dir = Path(args.base_dir) if args.base_dir is not None else Path.cwd()

    try:
        setup_file_logging(base_dir)
    except OSError as exc:
        print(f"NineS could not open its log file in {base_dir / 'logs'}: {exc}", file=sys.stderr)
        return 1
    _setup_console_logging()

    dry_run = bool(args.dry_run) or os.environ.get("DRY_RUN") == "1"
    chosen_runner = runner if runner is not None else _run_legacy

    try:
        return _start(dry_run, base_dir, chosen_runner)
    except KeyboardInterrupt:
        logger.info("Stopped by Ctrl+C.")
        return 0
    except SystemExit as exc:
        code = _exit_code(exc)
        if code:
            logger.error("NineS stopped with exit code %d", code)
        return code
    except Exception:
        logger.exception("NineS failed and is exiting with a non-zero code")
        return 1
    finally:
        for handler in logging.getLogger().handlers:
            try:
                handler.flush()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
