"""NineS's check-up (2.1.0): is everything working, in one glance.

`build()` turns plain facts (gathered by the bot from the parts that are running) into a verdict and a few short
lines. It holds no Discord code and makes no network or model call, so it costs nothing and is easy to test.
It never includes where the phone is: only how long ago it was last heard from, and from which device.

Levels: "ok" (green), "watch" (amber: works, but something deserves a look), "problem" (red).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

OK, WATCH, PROBLEM = "ok", "watch", "problem"
COLORS = {OK: 0x41C98A, WATCH: 0xE3B341, PROBLEM: 0xFF6B6B}
ICONS = {OK: "🟢", WATCH: "🟡", PROBLEM: "🔴"}
TITLES = {OK: "All good", WATCH: "Working, with something to look at", PROBLEM: "Something needs fixing"}
# The phone normally reports at least a few times a day; after this long without a point the line turns amber.
PHONE_QUIET_HOURS = 24.0
UPDATES_STALE_MINUTES = 15.0


def ago(seconds: Optional[float]) -> str:
    """'just now', '12 min ago', '3 h ago', '2 days ago'."""
    if seconds is None:
        return "never"
    seconds = max(0.0, float(seconds))
    if seconds < 90:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 2 * 86400:
        return f"{int(seconds // 3600)} h ago"
    return f"{int(seconds // 86400)} days ago"


def lasted(seconds: Optional[float]) -> str:
    """'under a minute', '45 min', '7 h', '3 days': how long something has been going."""
    if seconds is None:
        return "?"
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return "under a minute"
    if seconds < 3600:
        return f"{int(seconds // 60)} min"
    if seconds < 2 * 86400:
        return f"{int(seconds // 3600)} h"
    return f"{int(seconds // 86400)} days"


@dataclass
class Line:
    level: str
    label: str
    text: str

    def render(self) -> str:
        return f"{ICONS[self.level]} **{self.label}**: {self.text}"


@dataclass
class Checkup:
    level: str = OK
    lines: list = field(default_factory=list)
    footer: str = ""

    @property
    def title(self) -> str:
        return f"{ICONS[self.level]} {TITLES[self.level]}"

    @property
    def color(self) -> int:
        return COLORS[self.level]

    def text(self) -> str:
        """The whole check-up as plain Discord text (for places that cannot show a card)."""
        body = "\n".join(line.render() for line in self.lines)
        return f"**NineS check-up: {TITLES[self.level]}**\n{body}" + (f"\n-# {self.footer}" if self.footer else "")


def _worst(levels: list) -> str:
    return PROBLEM if PROBLEM in levels else WATCH if WATCH in levels else OK


def build(facts: dict[str, Any], public: bool = False) -> Checkup:
    """`facts` (every key optional; a missing part is simply left out):
        version, uptime_s
        discord: {ok, state}
        ai: {ok, provider, model, last_error, last_answer_minutes_ago}
        updates: {last_tick_minutes_ago, last_error}
        phone: {age_s, device, source}        (age_s None = never heard from)
        budget: {spent_usd, cap_usd, unreadable, damaged}
        last_backup: name or None
    `public` leaves the phone line out (for the channel the agents share)."""
    lines: list = []
    d = facts.get("discord")
    if isinstance(d, dict) and d.get("off"):
        lines.append(Line(OK, "Discord", "not set up. NineS works in its own window without it"))
    elif isinstance(d, dict):
        lines.append(Line(OK if d.get("ok") else PROBLEM, "Discord", str(d.get("state") or ("connected" if d.get("ok") else "offline"))))
    ai = facts.get("ai")
    if isinstance(ai, dict):
        if ai.get("provider") is None and not ai.get("ok"):
            lines.append(Line(PROBLEM, "AI", "no AI key is set, so I can't answer questions"))
        elif not ai.get("ok", True):
            lines.append(Line(PROBLEM, "AI", f"the last call failed ({str(ai.get('last_error') or 'no reason given')[:120]})"))
        else:
            mins = ai.get("last_answer_minutes_ago")
            tail = f", last answer {ago(mins * 60)}" if mins is not None else ""
            lines.append(Line(OK, "AI", f"{ai.get('provider') or 'ready'} ({ai.get('model') or '?'}){tail}"))
    phone = facts.get("phone")
    if isinstance(phone, dict) and not public:
        age = phone.get("age_s")
        device = str(phone.get("device") or "")
        # Some apps send a serial number instead of a name; that tells a person nothing.
        who = f" from {device}" if device and not re.fullmatch(r"[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}", device) else ""
        if age is None:
            lines.append(Line(WATCH, "Phone", "no location received yet. Connect it in the window under NineS, Your phone, or with `/tracker` on Discord"))
        elif age > PHONE_QUIET_HOURS * 3600:
            lines.append(Line(WATCH, "Phone", f"last heard{who} {ago(age)}. Is the location app still allowed to run in the background?"))
        else:
            lines.append(Line(OK, "Phone", f"last heard{who} {ago(age)}"))
    up = facts.get("updates")
    if isinstance(up, dict):
        tick = up.get("last_tick_minutes_ago")
        if up.get("last_error"):
            lines.append(Line(WATCH, "Daily notes", f"the last run hit an error ({str(up['last_error'])[:120]})"))
        elif tick is not None and tick > UPDATES_STALE_MINUTES:
            lines.append(Line(WATCH, "Daily notes", f"the background loop last ran {ago(tick * 60)}"))
        elif tick is not None:
            lines.append(Line(OK, "Daily notes", "briefs, digests and trip heads-ups are running"))
    b = facts.get("budget")
    if isinstance(b, dict):
        if b.get("unreadable") or b.get("damaged"):
            lines.append(Line(PROBLEM, "Chat budget", "the shared budget file can't be read, so chat is paused"))
        else:
            spent, cap = float(b.get("spent_usd") or 0.0), float(b.get("cap_usd") or 0.0)
            level = PROBLEM if cap > 0 and spent >= cap else WATCH if cap > 0 and spent >= 0.8 * cap else OK
            note = " (used up: chat resumes tomorrow)" if level == PROBLEM else ""
            lines.append(Line(level, "Chat budget", f"${spent:.2f} of ${cap:.2f} used today{note}"))
    if "last_backup" in facts:
        if facts.get("last_backup"):
            lines.append(Line(OK, "Backup", f"latest: `{facts['last_backup']}`"))
        else:
            lines.append(Line(WATCH, "Backup", "no database backup yet (one is made every day)"))
    bits = []
    if facts.get("version"):
        bits.append(f"NineS {facts['version']}")
    if facts.get("uptime_s") is not None:
        bits.append(f"up {lasted(facts['uptime_s'])}")
    return Checkup(level=_worst([line.level for line in lines]) if lines else OK, lines=lines, footer=" · ".join(bits))
