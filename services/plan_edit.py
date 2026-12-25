"""5.5.0: change a trip's plan by hand: put a place in, move one to another day or time of day, take one out.

The plan stays what it always was, a text with a heading per day ("**Fri Dec 25 — Hills and tiles**") and the times of day
in it. Only the lines that are touched change; everything the traveler or NineS wrote around them stays as it is.
No model is asked, so it is instant.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, NamedTuple, Optional
from urllib.parse import quote

from services import trip as trips
from services.shapes import _BOLD_PIN, _PIN, part_head

WHEN = {"morning": "Morning", "afternoon": "Afternoon", "evening": "Evening"}
_ORDER = {"morning": 0, "noon": 1, "afternoon": 2, "evening": 3, "night": 4}
# The end of a sentence: not after "St." or an initial, and only before something that can begin a new one.
_STOP = re.compile(r"(?<=[.!?])(?<!\bSt\.)(?<!\bDr\.)(?<!\bMt\.)(?<!\bSta\.)(?<!\b[A-Z]\.)\s+(?=[*\[(“\"']*[A-ZÀ-ÖØ-Þ0-9])")


class PlanError(ValueError):
    """Said to the traveler as it is."""


class Part(NamedTuple):
    kind: str          # "" for lines before any time of day
    first: int         # its line with "**Morning:**", or the first line without one
    last: int          # the line after its last one that has something in it


def pin(name: str, lat: float, lon: float) -> str:
    """A place the way the writer of plans links it, so it gets its number on the map."""
    clean = re.sub(r"[\[\]\n*]+", " ", name).strip()[:120]
    return f"**[{clean}](<https://www.google.com/maps/search/?api=1&query={quote(f'{lat:.6f},{lon:.6f}')}>)**"


def _days(t: Any, lines: list[str], today: date) -> list[tuple[date, int, int]]:
    """(day, its heading's line, the line after its last one that has something in it)."""
    found: list[tuple[date, int, int]] = []
    open_, start = None, 0
    for n, line in enumerate([*lines, "Before you go"]):
        day = trips._heading_date(line, t, today)
        if day is not None or trips._AFTER_DAYS.match(line):
            if open_ is not None:
                end = n
                while end > start + 1 and lines[end - 1].strip() in ("", "---", "***", "___"):
                    end -= 1
                found.append((open_, start, end))
            open_, start = day, n
    return found


def _parts(lines: list[str], start: int, end: int) -> list[Part]:
    out: list[Part] = []
    for n in range(start + 1, end):
        head = part_head(lines[n])
        if head is not None:
            out.append(Part(head[1], n, n + 1))
        elif lines[n].strip():
            out = [*out[:-1], out[-1]._replace(last=n + 1)] if out else [Part("", n, n + 1)]
    return out


def _pins(text: str) -> list[re.Match]:
    return sorted((*_PIN.finditer(text), *_BOLD_PIN.finditer(text)), key=lambda m: m.start())


def names(text: str) -> list[str]:
    return [m.group(1).strip() for m in _pins(text)]


def _heading(day: date) -> str:
    return f"**{day:%a %b} {day.day}**"


def put(t: Any, itinerary: str, day: date, when: str, text: str, today: Optional[date] = None) -> str:
    """`text` as one more line in that time of that day; day and time are made when they are not there yet."""
    today = today or date.today()
    if when not in WHEN:
        raise PlanError("Morning, afternoon or evening?")
    lines = itinerary.splitlines()
    days = _days(t, lines, today)
    hit = next((d for d in days if d[0] == day), None)
    if hit is None and (t.start_date is None or not t.start_date <= day <= (t.end_date or t.start_date)):
        raise PlanError("That day is not part of the trip.")
    fresh = f"**{WHEN[when]}:** {text}"
    if hit is None:
        later = next((d[1] for d in days if d[0] > day), None)
        if later is None:
            later = next((n for n, line in enumerate(lines) if trips._AFTER_DAYS.match(line)), len(lines))
        before = lines[:later]
        while before and not before[-1].strip():
            before.pop()
        return "\n".join([*before, *([""] if before else []), _heading(day), fresh, *([""] if lines[later:] else []), *lines[later:]])
    _, start, end = hit
    parts = _parts(lines, start, end)
    same = [p for p in parts if p.kind == when]
    if same:
        head = part_head(lines[same[-1].first])
        empty = head is not None and not head[2].strip() and same[-1].last == same[-1].first + 1
        lines[same[-1].last:same[-1].last] = [text if empty else f"- {text}"]
    else:
        after = next((p.first for p in parts if p.kind and _ORDER.get(p.kind, 9) > _ORDER[when]), end)
        lines[after:after] = [fresh]
    return "\n".join(lines)


def cut(t: Any, itinerary: str, day: date, name: str, today: Optional[date] = None) -> tuple[str, str]:
    """(the plan without that place on that day, what was written about it). Words that belong to other places as well stay,
    and the name in them stays as a plain word."""
    lines = itinerary.splitlines()
    hit = next((d for d in _days(t, lines, today or date.today()) if d[0] == day), None)
    if hit is None:
        raise PlanError("That day is not in the plan any more.")
    _, start, end = hit
    said, gone = "", []
    for n in range(start + 1, end):
        head = part_head(lines[n])
        body = head[2] if head is not None else re.sub(r"^\s*(?:[-•*]|\d+\.)\s+", "", lines[n])
        if name not in names(body):
            continue
        lead = lines[n][:len(lines[n]) - len(body)] if lines[n].endswith(body) else ""
        rest, moved = _take(body, name)
        said = said or moved
        if rest:
            lines[n] = lead + rest
        elif head is None:
            gone.append(n)
        else:
            follows = n + 1 < end and any(line.strip() for line in lines[n + 1:end]) and next((p.last for p in _parts(lines, start, end) if p.first == n), n + 1) > n + 1
            if follows:
                lines[n] = lead.rstrip()
            else:
                gone.append(n)
    if not said:
        raise PlanError(f"{name} is not on that day any more.")
    return "\n".join(line for n, line in enumerate(lines) if n not in gone), said


def _take(body: str, name: str) -> tuple[str, str]:
    """(what stays, what goes along with the place)."""
    if set(names(body)) == {name}:
        return "", body.strip()
    kept, moved = [], []
    for sentence in _STOP.split(body):
        (moved if set(names(sentence)) == {name} else kept).append(sentence)
    if moved:
        body = " ".join(kept)
    alone = ""
    for m in reversed([m for m in _pins(body) if m.group(1).strip() == name]):
        a, b = m.start(), m.end()
        while body[a - 1:a] == "*" and body[b:b + 1] == "*":
            a, b = a - 1, b + 1
        alone, body = body[a:b], body[:a] + name + body[b:]
    return body.strip(), " ".join(moved).strip() or alone
