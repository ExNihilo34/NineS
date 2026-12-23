"""Wall plugs and voltage by country. A wrong word here can burn a hair dryer, so nothing in it is from memory.

The table was made by a script on 2026-12-23 from two public lists, and keeps a country only where both agree on the
voltage; the plug letters are those named by both:
- WorldStandards, worldstandards.eu/electricity/plug-voltage-by-country (single-phase voltage)
- Wikipedia, "Mains electricity by country", which rests on the IEC's World Plugs list
Saudi Arabia is left out on purpose: the lists disagree. The twelve countries in weather_currency.py have their own entries.
"""
from __future__ import annotations

POWER: dict[str, tuple[str, str]] = {
    "AE": ("G", "230"), "AL": ("CF", "230"), "AR": ("I", "230"), "AT": ("CF", "230"), "BB": ("AB", "115"),
    "BE": ("CE", "230"), "BG": ("CF", "230"), "BR": ("CN", "127/220"), "BS": ("AB", "120"), "BZ": ("AB", "110"),
    "CH": ("CJ", "230"), "CL": ("CL", "230"), "CN": ("AI", "230"), "CO": ("AB", "110"), "CR": ("AB", "120"),
    "CY": ("G", "230"), "CZ": ("CE", "230"), "DK": ("CFK", "230"), "DO": ("AB", "120"), "EC": ("AB", "120"),
    "EE": ("CF", "230"), "EG": ("CF", "230"), "FI": ("CF", "230"), "FJ": ("I", "240"), "GE": ("CF", "230"),
    "GR": ("CF", "230"), "GT": ("AB", "120"), "HK": ("G", "230"), "HR": ("CF", "230"), "HU": ("CF", "230"),
    "ID": ("CF", "230"), "IE": ("G", "230"), "IL": ("CH", "230"), "IN": ("DM", "230"), "IS": ("CF", "230"),
    "JM": ("AB", "110"), "JO": ("CFG", "230"), "KE": ("G", "240"), "KH": ("ACG", "230"), "LA": ("ABC", "230"),
    "LK": ("G", "230"), "LT": ("CF", "230"), "LU": ("CF", "230"), "LV": ("CF", "230"), "MA": ("CE", "230"),
    "ME": ("CF", "230"), "MO": ("G", "230"), "MT": ("G", "230"), "MV": ("DG", "230"), "MY": ("G", "230/240"),
    "NL": ("CF", "230"), "NO": ("CF", "230"), "NP": ("CDM", "230"), "NZ": ("I", "230"), "PA": ("AB", "120"),
    "PE": ("ABC", "230"), "PH": ("ABC", "230"), "PL": ("CE", "230"), "PR": ("AB", "120"), "PT": ("CF", "230"),
    "QA": ("G", "240"), "RO": ("CF", "230"), "RS": ("CF", "230"), "SE": ("CF", "230"), "SG": ("G", "230"),
    "SI": ("CF", "230"), "SK": ("CE", "230"), "TR": ("CF", "230"), "TW": ("AB", "110"), "TZ": ("G", "230"),
    "UA": ("CF", "230"), "VN": ("ABC", "230"), "ZA": ("CMN", "230"),
}
_SHAPES = {"C": "two round pins", "E": "two round pins", "F": "two round pins", "G": "three rectangular pins",
           "I": "slanted flat pins", "J": "three round pins", "L": "round pins in a row", "N": "three round pins",
           "D": "three round pins", "M": "three large round pins", "H": "three pins", "K": "round pins", "O": "round pins"}


def power(cc: str) -> tuple[str, str] | None:
    """(plugs, voltage) in plain words for a traveler with American plugs, or None when it isn't known."""
    row = POWER.get((cc or "").upper())
    if row is None:
        return None
    letters, volts = row
    high = min(int(v) for v in volts.split("/")) >= 150
    kinds = "Type " + " / ".join(letters)
    if "A" in letters:
        plugs = f"{kinds}: American two-pin plugs fit" + (", but the voltage is higher than at home" if high else ", same as home")
    else:
        plugs = f"{kinds} ({_SHAPES[letters[0]]}): American plugs do not fit, bring an adapter"
    if high:
        voltage = f"{volts}V, about double the US: only plug in what says 100-240V on its label (most phone and laptop chargers do), never a US hair dryer"
    elif "/" in volts:
        voltage = f"{volts}V depending on the city: ask before plugging in anything that isn't marked 100-240V"
    else:
        voltage = f"{volts}V, close to the US: American devices work"
    return plugs, voltage
