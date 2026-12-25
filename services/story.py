"""5.6.0: how a trip went, day by day: where the phone was, which planned places were seen, what was written down, what it cost.

Everything here is counted or quoted from what is saved. Nothing is written by a model."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from services import spending
from services import today as today_plan
from services.shapes import day_span, entry_dict, stop_dict, thin_trail, trail_miles, without_jumps

MOST_DAYS = 60
SHORT_STOP = 10          # minutes: a shorter stop is a traffic light or a shop window


def tell(t: Any, zone: str, plan: list[dict], history: list[dict], stops: list[Any], entries: list[Any], today: date) -> dict:
    """`plan` is the trip's days as the desktop reads them; the rest may hold more than the trip, it is cut by the clock there."""
    first = t.start_date
    last = min(today, t.end_date or today, first + timedelta(days=MOST_DAYS - 1))
    planned = {d["date"]: d for d in plan}
    rows, trail = [], []
    day = first
    while day <= last:
        iso = day.isoformat()
        start, end = day_span(iso, zone)
        lines = thin_trail(without_jumps([p for p in history if start <= p["recorded_at"] < end]))
        here = [s for s in stops if start <= s.arrived_at < end]
        notes = [entry_dict(e) for e in entries if start <= e.created_at < end]
        found = planned.get(iso)
        seen = today_plan.plan_of(day, [found], t.been, here) if found else None
        named: list[str] = []
        for s in here:
            row = stop_dict(s)
            if row["minutes"] >= SHORT_STOP and row["place"] and row["place"] not in named:
                named.append(row["place"])
        rows.append({"date": iso, "label": f"{day:%a %b} {day.day}", "title": (found or {}).get("title") or "", "miles": trail_miles(lines), "lines": lines,
                     "seen": [{"name": p["name"], "lat": p["lat"], "lon": p["lon"]} for p in (seen or {}).get("places", []) if p["been"]],
                     "stops": named, "notes": [{k: n[k] for k in ("id", "title", "body", "place", "rating", "at", "lat", "lon")} | {"zone": zone} for n in notes],
                     "usd": round(sum(r["usd"] or 0 for r in t.spent if r["date"] == iso), 2)})
        trail += lines
        day += timedelta(days=1)
    money = spending.summary(t.spent, t.budget, first, t.end_date, today) if t.spent else None
    best = sorted((n for r in rows for n in r["notes"] if n["rating"] >= 4), key=lambda n: (-n["rating"], n["at"]))[:3]
    return {"id": t.id, "days": rows, "miles": round(sum(r["miles"] for r in rows), 1), "seen": sum(len(r["seen"]) for r in rows),
            "notes": sum(len(r["notes"]) for r in rows), "usd": money["total"] if money else None, "budget": t.budget or None, "best": best,
            "tracked": sum(1 for r in rows if r["lines"]), "over": bool(t.end_date and today > t.end_date)}
