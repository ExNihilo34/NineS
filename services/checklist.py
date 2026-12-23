"""The "get ready" list of a trip (3.7.0): what to do before leaving, ticked off one by one.

It lives inside the trip (`Trip.todo`), so removing, restoring and backing up a trip takes it along. The starter list is
plain reminders plus facts NineS already has from its tables (plugs); nothing on it is written by a language model."""
from __future__ import annotations

from typing import Any

from services.power import power

MAX_ITEMS = 40
MAX_CHARS = 160
HOME = "US"                     # like the money and plug facts: written for a traveler from the United States


def clean(raw: Any) -> list[dict[str, Any]]:
    """The list as saved, whatever state the file is in. `by`: how many days before the trip it should be done."""
    out: list[dict[str, Any]] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and str(item.get("text") or "").strip():
            by = item.get("by")
            out.append({"text": " ".join(str(item["text"]).split())[:MAX_CHARS], "done": bool(item.get("done")),
                        "by": by if isinstance(by, int) and not isinstance(by, bool) and 0 <= by <= 365 else 1})
    return out[:MAX_ITEMS]


def starter(country_code: str, booked: bool = False) -> list[dict[str, Any]]:
    """A first list for this trip, soonest needed first. Trips abroad get the paperwork and the plugs as well."""
    code = (country_code or "").upper()
    abroad = bool(code) and code != HOME
    rows: list[tuple[int, str]] = []
    if abroad:
        rows += [(60, "Check the passport's expiry date (many countries want six months left on it)"),
                 (45, "Look up the entry rules for US citizens on travel.state.gov")]
    if not booked:
        rows += [(45, "Book the way there and back"), (30, "Book a place to stay")]
    if abroad:
        rows += [(30, "Check whether the doctor recommends any shots (cdc.gov/travel)")]
        plugs = power(code)
        if plugs and "bring an adapter" in plugs[0]:
            rows.append((7, f"Pack a plug adapter: {plugs[0].split(':')[0]}"))
        rows += [(7, "Get a travel eSIM or switch on roaming"), (7, "Tell the bank where the cards will be used"),
                 (3, "Pack a card without foreign transaction fees")]
    rows += [(7, "Refill medicines and keep them in the carry-on"), (3, "Save the hotel, so its taxi card is ready"),
             (2, "Save the offline pack and send it to the phone"), (1, "Check in for the flight"),
             (1, "Charge the phone, the headphones and a power bank")]
    return [{"text": text, "done": False, "by": by} for by, text in sorted(rows, key=lambda row: -row[0])]


def change(items: list[dict[str, Any]], what: str, text: str, by: int = 1) -> list[dict[str, Any]] | None:
    """One change to the list: "add", "tick", "untick" or "remove". None when it changes nothing."""
    text = " ".join(text.split())[:MAX_CHARS]
    at = next((i for i, item in enumerate(items) if item["text"].casefold() == text.casefold()), -1)
    items = [dict(item) for item in items]
    if what == "add":
        if not text or at >= 0 or len(items) >= MAX_ITEMS:
            return None
        return items + [{"text": text, "done": False, "by": by}]
    if at < 0:
        return None
    if what == "remove":
        del items[at]
    elif what in ("tick", "untick"):
        items[at]["done"] = what == "tick"
    else:
        return None
    return items


def ready(items: list[dict[str, Any]]) -> list[int]:
    """[done, all of them]"""
    return [sum(1 for item in items if item["done"]), len(items)]


def left(items: list[dict[str, Any]], limit: int = 4) -> str:
    """"3 things left: a, b, c" for the countdown note; "" without a list."""
    open_items = [item["text"] for item in sorted(items, key=lambda i: -i["by"]) if not item["done"]]
    if not items:
        return ""
    if not open_items:
        return "Everything on your list is done."
    more = len(open_items) - limit
    return (f"{len(open_items)} thing{'s' if len(open_items) != 1 else ''} left on your list: "
            + "; ".join(open_items[:limit]) + (f"; and {more} more" if more > 0 else ""))
