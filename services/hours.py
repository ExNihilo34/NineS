"""Opening hours in plain words. OpenStreetMap writes them as "Mo-Fr 06:00-19:00; Sa,Su 07:00-19:00; PH off"; this
reads the everyday part of that format and says nothing (None) about the rest instead of guessing. Standard library only."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Optional

DAYS = ("mo", "tu", "we", "th", "fr", "sa", "su")
NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_SPAN = re.compile(r"(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})")
_WHEN = re.compile(r"^((?:mo|tu|we|th|fr|sa|su|ph|sh)(?:\s*[-,]\s*(?:mo|tu|we|th|fr|sa|su|ph|sh))*)\s*:?\s*(.*)$")


def _days(text: str) -> Optional[set[int]]:
    out: set[int] = set()
    for part in re.split(r"\s*,\s*", text.strip()):
        if part in ("ph", "sh"):
            continue
        ends = re.split(r"\s*-\s*", part)
        if any(e not in DAYS for e in ends) or len(ends) > 2:
            return None
        first, last = DAYS.index(ends[0]), DAYS.index(ends[-1])
        out.update((first + i) % 7 for i in range((last - first) % 7 + 1))
    return out


def week(text: str) -> Optional[list[list[tuple[int, int]]]]:
    """Seven lists (Monday first) of (from, to) in minutes; `to` is past 1440 when it closes after midnight.
    None when the text holds anything this does not read."""
    low = (text or "").strip().lower()
    if not low:
        return None
    if low in ("24/7", "mo-su 00:00-24:00", "00:00-24:00"):
        return [[(0, 1440)] for _ in DAYS]
    table: list[list[tuple[int, int]]] = [[] for _ in DAYS]
    for rule in (r.strip() for r in low.split(";")):
        if not rule:
            continue
        match = _WHEN.match(rule)
        days, rest = (_days(match.group(1)), match.group(2).strip()) if match else (set(range(7)), rule)
        if days is None:
            return None
        if rest in ("off", "closed"):
            for d in days:
                table[d] = []
            continue
        spans = []
        for piece in re.split(r"\s*,\s*", rest):
            m = _SPAN.fullmatch(piece)
            if not m:
                return None
            a, b = int(m[1]) * 60 + int(m[2]), int(m[3]) * 60 + int(m[4])
            if a > 1440 or b > 2880:
                return None
            spans.append((a, b if b > a else b + 1440))
        for d in days:
            table[d] = sorted(spans)
    return table


def clock(minutes: int) -> str:
    h, m = divmod(minutes % 1440, 60)
    return f"{h % 12 or 12}{f':{m:02d}' if m else ''} {'AM' if h < 12 else 'PM'}"


def now_at(text: str, moment: datetime) -> Optional[dict]:
    """{"open": bool, "text": "Open until 7 PM"} at that local moment, or None when the hours can't be read."""
    table = week(text)
    if table is None or not any(table):
        return None
    if all(spans == [(0, 1440)] for spans in table):
        return {"open": True, "text": "Open day and night"}
    day, minute = moment.weekday(), moment.hour * 60 + moment.minute
    for back in (0, 1):                                    # still open from last night?
        for a, b in table[(day - back) % 7]:
            if a <= minute + back * 1440 < b:
                return {"open": True, "text": f"Open until {clock(b)}"}
    for ahead in range(8):
        for a, _ in table[(day + ahead) % 7]:
            if ahead or a > minute:
                name = "" if ahead == 0 else " tomorrow" if ahead == 1 else f" {NAMES[(moment + timedelta(days=ahead)).weekday()]}"
                return {"open": False, "text": f"Closed, opens{name} {clock(a)}" if name else f"Opens at {clock(a)}"}
    return None
