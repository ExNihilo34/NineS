"""NineS 2.6.0: catching up on versions you skipped, and `/whatsnew`.

The what's-new notes live in bot.py (`WHATS_NEW`, one short note per version). These helpers pick the
headline out of a note and work out which versions went by since the last one the owner was told about.
"""
from __future__ import annotations

import re
from typing import Iterable, Mapping

_LEAD = re.compile(r"^\W*\**\s*(?:What's new in\s+)?NineS\s+[\d.]+\**\s*:?\s*", re.IGNORECASE)


def vkey(version: str) -> tuple[int, ...]:
    """'2.10.1' -> (2, 10, 1), so versions sort as numbers. Anything unreadable sorts first."""
    try:
        return tuple(int(part) for part in str(version).strip().split("."))
    except ValueError:
        return (0,)


def headline(note: str) -> str:
    """The first line of a note without its 'NineS 2.1.0:' lead: 'a check-up you can ask for'."""
    first = (note or "").strip().splitlines()[0] if (note or "").strip() else ""
    text = _LEAD.sub("", first).strip().rstrip(".")
    return text or "small fixes"


def skipped(notes: Mapping[str, str], seen: Iterable[str], current: str) -> list[str]:
    """Versions with a note that are newer than the newest one already announced and older than
    `current`, oldest first. Nothing announced yet (a fresh install) means nothing was skipped."""
    seen_keys = [vkey(v) for v in seen if vkey(v) < vkey(current)]
    if not seen_keys:
        return []
    last = max(seen_keys)
    return sorted((v for v in notes if last < vkey(v) < vkey(current)), key=vkey)


def catch_up(notes: Mapping[str, str], versions: list[str], since: str, limit: int = 1800) -> str:
    """One message: a line per skipped version."""
    if not versions:
        return ""
    lines = [f"📚 **Also new since {since}** (`/whatsnew` shows any of these again):"]
    for version in versions:
        lines.append(f"• **{version}**: {headline(notes[version])}")
    text = "\n".join(lines)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def recent(notes: Mapping[str, str], current: str, count: int = 8) -> list[str]:
    """The newest `count` versions up to `current`, newest first."""
    return sorted((v for v in notes if vkey(v) <= vkey(current)), key=vkey, reverse=True)[:count]
