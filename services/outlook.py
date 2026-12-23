"""The next 24 hours in one or two plain sentences (3.9.0): when it rains, how warm it gets, what to wear.

Works on the rows of `WeatherAndCurrencyService.get_hours`; no AI and no network."""
from __future__ import annotations

from typing import Optional

from services.hours import clock

WET = 50                 # per cent: from here on it counts as rain
SNOW = (71, 73, 75, 77, 85, 86)
STORM = (95, 96, 99)


def _wet(row: dict) -> bool:
    return (row.get("rain") or 0) >= WET


def _word(rows: list[dict]) -> str:
    codes = [r.get("code") for r in rows if _wet(r)]
    if any(c in STORM for c in codes):
        return "thunderstorms"
    return "snow" if codes and sum(c in SNOW for c in codes) * 2 > len(codes) else "rain"


def _when(rows: list[dict], i: int) -> str:
    """"2 PM", or "2 PM tomorrow" once the day has changed."""
    hour = int(rows[i]["at"][11:13])
    if hour in (0, 12):
        return "midnight" if hour == 0 else "noon" + (" tomorrow" if rows[i]["at"][:10] != rows[0]["at"][:10] else "")
    said = clock(hour * 60)
    return said + (" tomorrow" if rows[i]["at"][:10] != rows[0]["at"][:10] else "")


def rain(rows: list[dict]) -> str:
    """When it is wet and when it is dry. Single dry hours inside a wet spell don't count as dry."""
    wet = [_wet(r) for r in rows]
    if not any(wet):
        most = max(r.get("rain") or 0 for r in rows)
        return "No rain in sight." if most < 20 else f"Probably dry ({most}% chance of rain at most)."
    for i in range(1, len(wet) - 1):
        if wet[i - 1] and wet[i + 1]:
            wet[i] = True
    word = _word(rows)
    first = wet.index(True)
    end = next((i for i in range(first, len(wet)) if not wet[i]), None)
    again = end is not None and any(wet[end:])
    if first == 0:
        if end is None:
            return f"{word.capitalize()} for the next {len(rows)} hours."
        back = f", then more from {_when(rows, wet.index(True, end))}" if again else ", then dry"
        return f"{word.capitalize()} until about {_when(rows, end)}{back}."
    start = f"Dry until about {_when(rows, first)}, then {word}"
    if end is None:
        return start + "."
    return start + (" on and off." if again else f" until about {_when(rows, end)}.")


def wear(rows: list[dict]) -> str:
    """What to take along for the hours people are out (7 AM to 10 PM): the rest of today, or tomorrow at night."""
    out = [r for r in rows if 7 <= int(r["at"][11:13]) <= 22]
    ahead = [r for r in out if r["at"][:10] == out[0]["at"][:10]] if out else rows
    felt = [r["feels"] for r in ahead]
    low, high = min(felt), max(felt)
    things = []
    if low < 25:
        things.append("a heavy coat, hat and gloves")
    elif low < 42:
        things.append("a warm coat")
    elif low < 58:
        things.append("a jacket")
    elif low < 68:
        things.append("a light layer")
    if high >= 84:
        things.append("water and sun protection")
    if any(_wet(r) for r in ahead):
        things.append("shoes that stand snow" if _word(ahead) == "snow" else "an umbrella")
    if not things:
        return "Nothing extra to wear."
    return "Take " + (" and ".join(things) if len(things) < 3 else ", ".join(things[:-1]) + " and " + things[-1]) + "."


def outlook(rows: Optional[list[dict]]) -> dict:
    """{"rain", "warm", "wear"}; {} without rows."""
    if not rows or len(rows) < 6:
        return {}
    temps = [r["temp"] for r in rows]
    top, low = temps.index(max(temps)), temps.index(min(temps))
    warm = (f"Between {temps[low]}° and {temps[top]}°, warmest around {_when(rows, top)}." if temps[top] - temps[low] >= 5
            else f"Around {round(sum(temps) / len(temps))}° the whole time.")
    return {"rain": rain(rows), "warm": warm, "wear": wear(rows)}
