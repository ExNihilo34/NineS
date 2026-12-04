"""Reply-duration metrics written as JSON lines.

Each Discord reply appends exactly one line to ``logs/metrics.jsonl``::

    {"ts": <finished_at>, "metric": "reply_seconds", "seconds": <duration>}

The hook is best-effort. Invalid timings (NaN, inf, negative) and file
errors are logged and skipped, and never raised. The reply object is always
returned unchanged, so Discord reply behaviour is not affected.

Writing this local file is not an external action, so it is allowed in
dry-run and sandbox mode as well.
"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

METRICS_FILE = "metrics.jsonl"
LOGS_DIR = "logs"
REPLY_METRIC = "reply_seconds"

_write_lock = threading.Lock()


def _as_finite_float(value: Any, label: str) -> float | None:
    """Return value as a finite float, or None (with a warning) if invalid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        logger.warning("metrics: %s is not a number; metric skipped", label)
        return None
    number = float(value)
    if not math.isfinite(number):
        logger.warning("metrics: %s is not finite; metric skipped", label)
        return None
    return number


def _metrics_path(base_dir: Path | None) -> Path:
    root = Path(base_dir) if base_dir is not None else Path.cwd()
    return root / LOGS_DIR / METRICS_FILE


def record_metric(
    name: str,
    seconds: float,
    ts: float,
    base_dir: Path | None = None,
) -> Path | None:
    """Append one ``{ts, metric, seconds}`` line.

    Returns the metrics file path on success, or None if the value was
    rejected or the write failed.
    """
    if not isinstance(name, str) or not name.strip():
        logger.warning("metrics: empty metric name; metric skipped")
        return None
    value = _as_finite_float(seconds, "seconds")
    stamp = _as_finite_float(ts, "ts")
    if value is None or stamp is None:
        return None
    if value < 0:
        logger.warning("metrics: negative duration %.6f; metric skipped", value)
        return None

    row = {"ts": stamp, "metric": name, "seconds": round(value, 6)}
    path = _metrics_path(base_dir)
    line = json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
    try:
        with _write_lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(line)
    except OSError as exc:
        logger.warning("metrics: could not write %s: %s", path, exc)
        return None
    return path


def after_discord_reply(
    reply: Any = None,
    *,
    started_at: float,
    finished_at: float | None = None,
    base_dir: Path | None = None,
) -> Any:
    """Record how long a Discord reply took, then return ``reply`` unchanged.

    ``finished_at`` defaults to the current time. Logs go under
    ``base_dir`` or the current working directory, resolved at call time.
    """
    try:
        end = time.time() if finished_at is None else finished_at
        start = _as_finite_float(started_at, "started_at")
        stop = _as_finite_float(end, "finished_at")
        if start is not None and stop is not None:
            record_metric(REPLY_METRIC, stop - start, stop, base_dir=base_dir)
    except Exception as exc:  # the hook must never break a reply
        logger.warning("metrics: reply hook failed: %s", exc)
    return reply
