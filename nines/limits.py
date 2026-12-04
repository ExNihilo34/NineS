"""Per-run and per-day action limits, enforced in code.

The per-day count is stored in a JSON file (normally
``logs/limits_state.json``) as ``{"date": "YYYY-MM-DD", "count": n}``.
``ActionLimiter.allow()`` must be called before every external action. It
raises ``LimitReached`` when either cap would be exceeded.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import date
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)


class LimitReached(Exception):
    """Raised when a per-run or per-day action limit has been reached."""


def _validate_cap(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be a whole number, got {value!r}")
    if value < 0:
        raise ValueError(f"{label} must be 0 or more, got {value}")
    return value


class ActionLimiter:
    def __init__(
        self,
        max_per_run: int,
        max_per_day: int,
        state_path: Path | None,
        today: Callable[[], date] = date.today,
    ) -> None:
        self.max_per_run = _validate_cap(max_per_run, "max_per_run")
        self.max_per_day = _validate_cap(max_per_day, "max_per_day")
        self.state_path = Path(state_path) if state_path is not None else None
        self._today = today
        self._run_count = 0
        self._memory_day: tuple[str, int] = (self._today().isoformat(), 0)

    # -- persistence -----------------------------------------------------
    def _load_day_count(self, day: str) -> int:
        if self.state_path is None:
            stored_day, count = self._memory_day
            return count if stored_day == day else 0
        if not self.state_path.exists():
            return 0
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("state is not an object")
            if data.get("date") != day:
                return 0
            count = data.get("count", 0)
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError("invalid count")
            return count
        except (OSError, ValueError) as exc:
            # Fail closed: an unreadable counter must not unlock more actions.
            logger.error("limits: daily state unreadable (%s); treating today's limit as reached", exc)
            return self.max_per_day

    def _save_day_count(self, day: str, count: int) -> None:
        if self.state_path is None:
            self._memory_day = (day, count)
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_name(f"{self.state_path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"date": day, "count": count}), encoding="utf-8")
        os.replace(tmp, self.state_path)

    # -- public API ------------------------------------------------------
    def allow(self) -> None:
        """Reserve one action, or raise LimitReached."""
        if self._run_count >= self.max_per_run:
            raise LimitReached(f"per-run action limit reached ({self.max_per_run})")
        day = self._today().isoformat()
        day_count = self._load_day_count(day)
        if day_count >= self.max_per_day:
            raise LimitReached(f"per-day action limit reached ({self.max_per_day})")
        try:
            self._save_day_count(day, day_count + 1)
        except OSError as exc:
            raise LimitReached(f"could not record action in daily limit state: {exc}") from exc
        self._run_count += 1

    def count(self) -> int:
        """Actions allowed so far in this run."""
        return self._run_count

    def day_count(self) -> int:
        """Actions recorded today, from the stored state."""
        return self._load_day_count(self._today().isoformat())
