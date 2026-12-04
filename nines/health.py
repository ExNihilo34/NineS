"""Heartbeat for the ``python -m nines`` CLI.

Writes ``<base_dir>/logs/health.json`` atomically with ts, version and pid.
It can also run a daemon thread that rewrites the file every 60 seconds. The
top-level ``heartbeat.py`` used by the Discord service is unchanged.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_INTERVAL = 60.0
HEALTH_FILE = "health.json"
LOGS_DIR = "logs"


def write_health(base_dir: Path, version: str) -> Path:
    """Atomically write the health file and return its path."""
    path = Path(base_dir) / LOGS_DIR / HEALTH_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"ts": time.time(), "version": str(version), "pid": os.getpid()}
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, path)
    return path


def start_heartbeat(
    base_dir: Path,
    version: str,
    interval: float = DEFAULT_INTERVAL,
    stop_event: threading.Event | None = None,
) -> threading.Thread:
    """Start a daemon thread that writes health.json every ``interval`` seconds."""
    try:
        seconds = float(interval)
    except (TypeError, ValueError):
        seconds = DEFAULT_INTERVAL
    import math

    if not math.isfinite(seconds) or seconds <= 0:
        logger.warning("heartbeat: invalid interval %r; using %.0f s", interval, DEFAULT_INTERVAL)
        seconds = DEFAULT_INTERVAL
    stop = stop_event if stop_event is not None else threading.Event()

    def _loop() -> None:
        while not stop.is_set():
            try:
                write_health(base_dir, version)
            except OSError as exc:
                logger.warning("heartbeat: could not write health file: %s", exc)
            stop.wait(seconds)

    thread = threading.Thread(target=_loop, name="nines-heartbeat", daemon=True)
    thread.start()
    return thread
