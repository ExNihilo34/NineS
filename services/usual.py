"""What the weather was really like on a trip's dates in past years (3.13.0), for trips too far away for a forecast.

Weather records from Open-Meteo's historical archive (reanalysis of real measurements, five days behind; https://open-meteo.com/en/docs/historical-weather-api),
the same free service NineS uses for the forecast. No AI, nothing from memory."""
from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any, Optional

logger = logging.getLogger("nines.usual")
URL = "https://archive-api.open-meteo.com/v1/archive"
YEARS = 5
WIDER = 3                # days added on both sides, so a short trip isn't judged by a handful of days
LONGEST = 45             # days looked at for a very long trip
RETRY_WAIT_S = 1.5
RAINY_MM = 1.0           # the usual line between a dry and a rainy day


def _years_back(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:                                  # February 29
        return day.replace(year=day.year - years, day=28)


def windows(start: date, end: Optional[date], today: date) -> list[tuple[date, date]]:
    """The same days in the last years that are already measured (the archive runs a few days behind)."""
    length = min((max(end or start, start) - start).days, LONGEST)
    out, back = [], 1
    while len(out) < YEARS and back < YEARS + 5:
        first = _years_back(start, back) - timedelta(days=WIDER)
        last = first + timedelta(days=length + 2 * WIDER)
        if last < today - timedelta(days=7):
            out.append((first, last))
        back += 1
    return out


def summarize(days: list[tuple[float, float, float]], years: list[int]) -> Optional[dict[str, Any]]:
    """(high °F, low °F, rain mm) of every day → what to expect. None with too few days to say anything."""
    if len(days) < 14 or len(years) < 2:
        return None
    highs, lows = sorted(d[0] for d in days), sorted(d[1] for d in days)
    mean = lambda values: round(sum(values) / len(values))
    wet = round(10 * sum(d[2] >= RAINY_MM for d in days) / len(days))
    out = {"high_f": mean(highs), "low_f": mean(lows), "hottest_f": round(highs[-1]), "coldest_f": round(lows[0]),
           "wet_of_ten": wet, "days": len(days), "from": min(years), "to": max(years)}
    for name in ("high", "low"):
        out[f"{name}_c"] = round((out[f"{name}_f"] - 32) * 5 / 9)
    # Any cold evening counts for the coat, but one freak night in five years doesn't: the coldest tenth is left out.
    out["pack"] = pack(lows[len(lows) // 10], highs[-1 - len(highs) // 10], wet)
    return out


def pack(cool: float, warm: float, wet_of_ten: int) -> str:
    things = ["a heavy coat", "hat", "gloves"] if cool < 25 else ["a warm coat"] if cool < 40 else ["a jacket"] if cool < 56 else ["a light layer"] if cool < 66 else []
    if warm >= 84:
        things.append("sun protection")
    if wet_of_ten >= 2:
        things.append("boots" if warm < 34 else "an umbrella")
    return "Pack " + (" and ".join(things) if len(things) < 3 else ", ".join(things[:-1]) + " and " + things[-1]) + "." if things else ""


def rain_words(wet_of_ten: int) -> str:
    return ("almost never any rain" if wet_of_ten == 0 else "rain or snow almost every day" if wet_of_ten >= 9
            else f"rain or snow on about {wet_of_ten} of 10 days")


def line(usual: Optional[dict[str, Any]]) -> str:
    """One sentence with both units, for Discord and for the trip planner."""
    if not usual:
        return ""
    return (f"Usually {usual['high_f']}°F ({usual['high_c']}°C) by day and {usual['low_f']}°F ({usual['low_c']}°C) at night, "
            f"{rain_words(usual['wet_of_ten'])} (weather records of {usual['from']} to {usual['to']}). {usual['pack']}").strip()


async def fetch(client: Any, lat: float, lon: float, start: date, end: Optional[date], today: Optional[date] = None) -> Optional[dict[str, Any]]:
    """None when fewer than two years could be read."""
    gate = asyncio.Semaphore(2)                          # the free service refuses many questions at once

    async def year(first: date, last: date) -> list[tuple[float, float, float]]:
        params = {
            "latitude": f"{lat:.2f}", "longitude": f"{lon:.2f}", "start_date": first.isoformat(), "end_date": last.isoformat(),
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum", "temperature_unit": "fahrenheit", "timezone": "auto"}
        async with gate:
            resp = await client.get(URL, params=params)
            if resp.status_code == 429:
                await asyncio.sleep(RETRY_WAIT_S)
                resp = await client.get(URL, params=params)
        resp.raise_for_status()
        d = resp.json()["daily"]
        return [(hi, lo, mm) for hi, lo, mm in zip(d["temperature_2m_max"], d["temperature_2m_min"], d["precipitation_sum"])
                if None not in (hi, lo, mm)]

    spans = windows(start, end, today or date.today())
    got = await asyncio.gather(*(year(*s) for s in spans), return_exceptions=True)
    days, years = [], []
    for (first, _), rows in zip(spans, got):
        if isinstance(rows, BaseException):
            logger.warning("Past weather for %d was not available: %s", first.year, type(rows).__name__)
        elif rows:
            days += rows
            years.append((first + timedelta(days=WIDER)).year)
    return summarize(days, years)
