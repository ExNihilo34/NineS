"""Which clock a place goes by (3.15.0), so a journal shows the time it was there and not the time at home.

`data/zones.json` maps a spot (rounded to about 7 miles) to its time zone name. The weather service says which one it is;
each spot is asked about once."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable, Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger("nines.zones")
AT_ONCE = 12             # new spots looked up for one screen; the rest follow the next time


def spot(row: dict) -> str:
    lat, lon = row.get("lat") or 0.0, row.get("lon") or 0.0
    return f"{lat:.1f},{lon:.1f}" if lat or lon else ""


def clock(zone: str) -> Optional[datetime]:
    """The time there now; None without a zone, so nobody claims to know what is open."""
    try:
        return datetime.now(ZoneInfo(zone)) if zone else None
    except Exception:                                      # an unknown name, or no zone data on this PC
        return None


def read(file: Path) -> dict[str, str]:
    try:
        kept = json.loads(Path(file).read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in kept.items()} if isinstance(kept, dict) else {}
    except (OSError, ValueError):
        return {}


def mark(rows: list[dict], known: dict[str, str]) -> list[dict]:
    """Every row gets "zone": the zone's name, or "" where nobody has looked yet (then this PC's clock is used)."""
    for row in rows:
        row["zone"] = known.get(spot(row), "")
    return rows


class Zones:
    def __init__(self, file: Path, ask: Callable[[float, float], Awaitable[Optional[str]]]) -> None:
        self.file, self.ask, self.known = Path(file), ask, read(file)

    async def fill(self, rows: list[dict], wait: float = 4.0) -> list[dict]:
        new = list(dict.fromkeys(s for s in map(spot, rows) if s and s not in self.known))[:AT_ONCE]
        if new:
            async def look(key: str) -> None:
                lat, lon = key.split(",")
                zone = await self.ask(float(lat), float(lon))
                if zone:
                    self.known[key] = zone
            jobs = [asyncio.create_task(look(key)) for key in new]
            done, late = await asyncio.wait(jobs, timeout=wait)
            for job in late:
                job.cancel()
            if any(job.exception() for job in done):
                logger.warning("The time zone of some places was not available")
            self._keep()
        return mark(rows, self.known)

    def _keep(self) -> None:
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.known), encoding="utf-8")
            tmp.replace(self.file)
        except OSError:
            logger.warning("Time zones could not be kept")
