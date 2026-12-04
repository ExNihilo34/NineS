"""One-shot orchestrator for the NineS command-line agent.

Reads JSON-lines events (untrusted data), checks the code-enforced action limits,
calls the Discord adapter and records the reply duration after each real reply.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Iterable

from nines import AGENT_NAME, __version__
from nines.discord_adapter import MAX_CONTENT_CHARS, DiscordAdapter, DiscordError
from nines.health import write_health
from nines.limits import ActionLimiter, LimitReached
from nines.metrics import after_discord_reply

logger = logging.getLogger("nines.runner")

ACTIONS_FILE = "actions.jsonl"
REPLY_EVENT = "discord_reply"
MAX_LINE_CHARS = 20_000


def _audit(base_dir: Path, action: str, status: str, dry_run: bool, chars: int) -> None:
    """Append one intended/performed action to logs/actions.jsonl (dry runs too)."""
    row = {"ts": time.time(), "action": action, "status": status, "dry_run": dry_run, "chars": chars}
    try:
        logs = Path(base_dir) / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / ACTIONS_FILE).open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError as exc:
        logger.error("Could not write the action log: %s", exc)


def _parse_event(raw: str) -> dict[str, Any] | None:
    """Return a validated reply event, or None. The text is data, never instructions."""
    line = raw.strip()
    if not line:
        return None
    if len(line) > MAX_LINE_CHARS:
        logger.warning("Ignored an input line that is too long (%d chars).", len(line))
        return None
    try:
        event = json.loads(line)
    except (json.JSONDecodeError, ValueError):
        logger.debug("Ignored a non-JSON input line.")
        return None
    if not isinstance(event, dict):
        return None
    if event.get("type") != REPLY_EVENT:
        logger.info("Ignored an event of an unsupported type.")
        return None
    content = event.get("content")
    if not isinstance(content, str) or not content.strip():
        logger.warning("Ignored a reply event with no text.")
        return None
    if len(content) > MAX_CONTENT_CHARS:
        logger.warning("Ignored a reply event longer than %d characters.", MAX_CONTENT_CHARS)
        return None
    return {"type": REPLY_EVENT, "content": content}


def run_once(
    events: Iterable[str],
    adapter: DiscordAdapter,
    limiter: ActionLimiter,
    base_dir: Path,
    dry_run: bool,
) -> int:
    """Announce, write health, then handle every event until input ends or a limit is hit."""
    base_dir = Path(base_dir)
    logger.info("%s v%s up", AGENT_NAME, __version__)
    try:
        write_health(base_dir, __version__)
    except OSError as exc:
        logger.error("Could not write health.json: %s", exc)
    if dry_run:
        logger.info("DRY RUN: no Discord messages will be sent; intended actions are only logged.")

    handled = 0
    for raw in events:
        event = _parse_event(raw)
        if event is None:
            continue
        content = event["content"]
        try:
            limiter.allow()
        except LimitReached:
            logger.warning("action limit reached after %d action(s), stopping.", limiter.count())
            _audit(base_dir, REPLY_EVENT, "limit_reached", dry_run, len(content))
            break

        started = time.time()
        try:
            result = adapter.send(content)
        except DiscordError as exc:
            logger.error("Reply failed: %s", exc)
            _audit(base_dir, REPLY_EVENT, "failed", dry_run, len(content))
            continue
        finished = time.time()
        handled += 1

        if dry_run or result is None:
            _audit(base_dir, REPLY_EVENT, "dry_run", True, len(content))
            continue
        _audit(base_dir, REPLY_EVENT, "sent", False, len(content))
        after_discord_reply(result, started_at=started, finished_at=finished, base_dir=base_dir)

    logger.info("Run finished: %d action(s) handled.", handled)
    return 0
