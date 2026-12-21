"""NineS 2.5.0: NineS keeps its own numbers.

A handful of plain counters per day (how many location points came in and from which device, which
commands were used and which failed, how many questions were answered and how long each took, how often
the weather service failed), kept for five weeks in `data/metrics.json`. Nothing private is counted: no
text, no place, no position.

Two readers: `/health` shows the last seven days in one field, and `tools/iteration_brief.py` prints the
same numbers for whoever plans the next version, so each change starts from what really happened.

Off until `enable(path)` is called (run.py does that), so tests and dry runs never write a file.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

KEEP_DAYS = 35
FLUSH_SECONDS = 60.0
MAX_NAMES = 60          # per day and kind, so a stream of odd names cannot grow the file
BARS = "▁▂▃▄▅▆▇█"

_lock = threading.Lock()
_path: Optional[Path] = None
_days: dict[str, dict[str, Any]] = {}
_dirty = False
_last_flush = 0.0


def enable(path: Path | str) -> None:
    """Start counting into `path` (existing numbers are read back first)."""
    global _path, _days, _dirty, _last_flush
    with _lock:
        _path = Path(path)
        _days = _load(_path)
        _dirty = False
        _last_flush = time.time()


def disable() -> None:
    global _path, _days, _dirty
    with _lock:
        _path, _days, _dirty = None, {}, False


def enabled() -> bool:
    return _path is not None


def _load(path: Path) -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        days = data.get("days") if isinstance(data, dict) else None
        return {k: v for k, v in days.items() if isinstance(v, dict)} if isinstance(days, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception:
        logger.warning("The numbers file could not be read; starting a fresh one")
        return {}


def _today() -> str:
    return date.today().isoformat()


def _prune() -> None:
    cutoff = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
    for key in [k for k in _days if k < cutoff]:
        del _days[key]


def _write_locked() -> None:
    global _dirty, _last_flush
    if _path is None:
        return
    _prune()
    try:
        _path.parent.mkdir(parents=True, exist_ok=True)
        tmp = _path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "days": _days}, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, _path)
        _dirty = False
    except Exception:
        logger.debug("Could not save the numbers file", exc_info=True)
    _last_flush = time.time()


def _touched() -> None:
    global _dirty
    _dirty = True
    if time.time() - _last_flush >= FLUSH_SECONDS:
        _write_locked()


def count(kind: str, name: str = "", n: int = 1) -> None:
    """Add `n` to today's counter `kind` (or to `name` inside the group `kind`). Never raises."""
    if _path is None:
        return
    try:
        with _lock:
            day = _days.setdefault(_today(), {})
            if name:
                group = day.setdefault(kind, {})
                if not isinstance(group, dict):
                    return
                key = str(name)[:40]
                if key not in group and len(group) >= MAX_NAMES:
                    key = "other"
                group[key] = int(group.get(key, 0)) + n
            else:
                day[kind] = int(day.get(kind, 0) or 0) + n
            _touched()
    except Exception:
        logger.debug("Counting failed", exc_info=True)


def timed(kind: str, seconds: float) -> None:
    """One more `kind` that took `seconds` (kept as a count, a total and the slowest)."""
    if _path is None:
        return
    try:
        with _lock:
            day = _days.setdefault(_today(), {})
            day[kind] = int(day.get(kind, 0) or 0) + 1
            day[f"{kind}_seconds"] = round(float(day.get(f"{kind}_seconds", 0.0) or 0.0) + max(0.0, seconds), 2)
            day[f"{kind}_slowest"] = round(max(float(day.get(f"{kind}_slowest", 0.0) or 0.0), seconds), 2)
            _touched()
    except Exception:
        logger.debug("Timing failed", exc_info=True)


def flush() -> None:
    with _lock:
        if _dirty:
            _write_locked()


def _sum_group(rows: list[dict[str, Any]], kind: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in rows:
        group = row.get(kind)
        if isinstance(group, dict):
            for name, n in group.items():
                try:
                    out[name] = out.get(name, 0) + int(n)
                except (TypeError, ValueError):
                    continue
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def _num(row: dict[str, Any], key: str) -> float:
    try:
        return float(row.get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def summary(days: int = 7, source: Optional[dict[str, dict[str, Any]]] = None) -> dict[str, Any]:
    """The last `days` days added up. `source` is for the brief tool, which reads the file itself."""
    if source is None:
        with _lock:
            source = json.loads(json.dumps(_days))
    keys = [(date.today() - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    rows = [source.get(k) if isinstance(source.get(k), dict) else {} for k in keys]
    pings = _sum_group(rows, "pings")
    commands = _sum_group(rows, "commands")
    failed = _sum_group(rows, "failed")
    chats = int(sum(_num(r, "chats") for r in rows))
    chat_seconds = sum(_num(r, "chats_seconds") for r in rows)
    return {
        "days": days,
        "day_keys": keys,
        "days_with_numbers": sum(1 for r in rows if r),
        "pings": pings,
        "pings_total": sum(pings.values()),
        "pings_per_day": [sum(int(v) for v in (r.get("pings") or {}).values()) if isinstance(r.get("pings"), dict) else 0
                          for r in rows],
        "commands": commands,
        "commands_total": sum(commands.values()),
        "failed": failed,
        "failed_total": sum(failed.values()),
        "chats": chats,
        "chat_typical_s": round(chat_seconds / chats, 1) if chats else None,
        "chat_slowest_s": max((_num(r, "chats_slowest") for r in rows), default=0.0) or None,
        "weather_failures": int(sum(_num(r, "weather_failures") for r in rows)),
        "restarts": int(sum(_num(r, "starts") for r in rows)),
        "reconnects": int(sum(_num(r, "reconnects") for r in rows)),
    }


def spark(values: list[int]) -> str:
    """A tiny bar chart, one bar per day: ▁▃▅█. A day with nothing is a dot."""
    top = max(values, default=0)
    if top <= 0:
        return "·" * len(values)
    return "".join("·" if v <= 0 else BARS[min(len(BARS) - 1, int((v / top) * (len(BARS) - 1) + 0.5))] for v in values)


def _plural(n: int, word: str) -> str:
    return f"{n:,} {word}" + ("" if n == 1 else "s")


def lines(s: dict[str, Any], public: bool = False) -> list[str]:
    """The summary in plain sentences. `public` leaves the phone's numbers out."""
    if not s.get("days_with_numbers"):
        return ["No numbers yet. I started counting with version 2.5.0; look again tomorrow."]
    out: list[str] = []
    if not public:
        if s["pings_total"]:
            devices = ", ".join(f"{name} {n:,}" for name, n in list(s["pings"].items())[:3])
            out.append(f"📍 `{spark(s['pings_per_day'])}` {_plural(s['pings_total'], 'location point')} ({devices})")
        else:
            out.append("📍 no location points")
    if s["commands_total"]:
        top = ", ".join(f"/{name} {n}" for name, n in list(s["commands"].items())[:4])
        bad = f", **{s['failed_total']} failed** ({', '.join('/' + n for n in list(s['failed'])[:3])})" if s["failed_total"] else ", none failed"
        out.append(f"⌨️ {_plural(s['commands_total'], 'command')}{bad}: {top}")
    else:
        out.append("⌨️ no commands used")
    if s["chats"]:
        slow = f", slowest {s['chat_slowest_s']:.0f} s" if s.get("chat_slowest_s") else ""
        out.append(f"💬 {_plural(s['chats'], 'question')} answered, typically in {s['chat_typical_s']:.1f} s{slow}")
    else:
        out.append("💬 no questions asked")
    extras = []
    if s["weather_failures"]:
        extras.append(_plural(s["weather_failures"], "weather lookup") + " failed")
    if s["restarts"]:
        extras.append(_plural(s["restarts"], "start"))
    if s.get("reconnects"):
        extras.append(_plural(s["reconnects"], "Discord reconnect"))
    if extras:
        out.append("🔧 " + ", ".join(extras))
    return out


def read_file(path: Path | str) -> dict[str, dict[str, Any]]:
    """The saved days, for a tool that runs outside NineS."""
    return _load(Path(path))


def stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")
