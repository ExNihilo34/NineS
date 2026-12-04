"""Command-line entry: ``python -m nines --once --dry-run``."""

from __future__ import annotations

import argparse
import logging
import math
import os
import sys
import threading
from pathlib import Path
from typing import Iterable

from nines.discord_adapter import DiscordAdapter, sandbox_active
from nines.health import DEFAULT_INTERVAL, start_heartbeat
from nines.limits import ActionLimiter
from nines.runner import run_once

logger = logging.getLogger("nines.cli")

AGENT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MAX_PER_RUN = 20
DEFAULT_MAX_PER_DAY = 200


def _non_negative_int(value: str) -> int:
    """Parse an action cap, where zero intentionally disables all actions."""
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a whole number") from None
    if number < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return number


def _positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number") from None
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be a finite number above 0")
    return number


def _env_limit(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        number = int(raw)
    except ValueError:
        logger.warning("%s is not a whole number; using %d.", name, default)
        return default
    if number < 0:
        logger.warning("%s must be 0 or more; using %d.", name, default)
        return default
    return number


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader: KEY=VALUE lines, never overrides existing variables."""
    if not path.is_file():
        return
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("Could not read .env: %s", exc)
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def _stdin_lines(once: bool) -> Iterable[str]:
    stream = sys.stdin
    if stream is None:
        return []
    try:
        if once and stream.isatty():
            return []
    except (AttributeError, ValueError):
        return []
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except (AttributeError, ValueError):
        pass
    return stream


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nines", description="NineS command-line agent.")
    parser.add_argument("--once", action="store_true", help="Handle the events on stdin once and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Log intended actions without performing them.")
    parser.add_argument("--max-actions", type=_non_negative_int, default=None,
                        help=f"Per-run action limit; 0 disables actions (default {DEFAULT_MAX_PER_RUN}).")
    parser.add_argument("--max-per-day", type=_non_negative_int, default=None,
                        help=f"Per-day action limit; 0 disables actions (default {DEFAULT_MAX_PER_DAY}).")
    parser.add_argument("--interval", type=_positive_float, default=DEFAULT_INTERVAL,
                        help="Seconds between health.json writes when not using --once (default 60).")
    parser.add_argument("--base-dir", type=Path, default=None,
                        help="Folder that holds logs/ (default: current folder).")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    dry_run = bool(args.dry_run) or sandbox_active()
    if not dry_run:
        _load_dotenv(AGENT_DIR / ".env")

    base_dir = (args.base_dir or Path.cwd()).resolve()
    max_per_run = (
        args.max_actions
        if args.max_actions is not None
        else _env_limit("NINES_MAX_ACTIONS_PER_RUN", DEFAULT_MAX_PER_RUN)
    )
    max_per_day = (
        args.max_per_day
        if args.max_per_day is not None
        else _env_limit("NINES_MAX_ACTIONS_PER_DAY", DEFAULT_MAX_PER_DAY)
    )

    token = os.environ.get("DISCORD_TOKEN") or os.environ.get("DISCORD_BOT_TOKEN")
    channel_id = os.environ.get("DISCORD_ALERT_CHANNEL_ID")
    try:
        adapter = DiscordAdapter(token=token, channel_id=channel_id, dry_run=dry_run)
    except ValueError as exc:
        logger.error("Configuration error: %s", exc)
        return 2

    state_path = None if dry_run else base_dir / "logs" / "limits_state.json"
    limiter = ActionLimiter(max_per_run=max_per_run, max_per_day=max_per_day, state_path=state_path)

    events = _stdin_lines(args.once)
    if args.once:
        return run_once(events, adapter=adapter, limiter=limiter, base_dir=base_dir, dry_run=dry_run)

    from nines import __version__  # noqa: PLC0415

    stop = threading.Event()
    start_heartbeat(base_dir, __version__, interval=args.interval, stop_event=stop)
    try:
        return run_once(events, adapter=adapter, limiter=limiter, base_dir=base_dir, dry_run=dry_run)
    except KeyboardInterrupt:
        logger.info("Stopped by user.")
        return 0
    finally:
        stop.set()


if __name__ == "__main__":
    sys.exit(main())
