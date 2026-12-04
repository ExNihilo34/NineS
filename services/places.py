"""Places that are NOT where the phone is (1.6.0).

"Any good spots in Wedding?" asked from a hotel in Mitte, "what's Shibuya like?", "what did I do in Munich?":
the answer needs a search around THAT place, its weather and money, and (for a place the traveler has been to)
their own GPS log and journal from there. This module finds the place and its size (`PlaceResolver`), and
writes the context blocks that `TravelCompanionAgent.ask()` sends to the model. It makes no model calls and
knows nothing about Discord.

    focus = await resolver.resolve("Wedding, Berlin, Germany", near=(52.52, 13.40))
    focus.label -> "Wedding, Berlin"   focus.scope -> "neighborhood"   focus.radius_m -> 1500
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from services.categories import SearchFilters, match_category
from services.location import (
    GeoDetail,
    NearbyPlace,
    estimate_walk_minutes,
    haversine_meters,
    meters_to_miles,
)

logger = logging.getLogger("nines.places")

SCOPES = ("spot", "neighborhood", "city", "region", "country")
WIDE_SCOPES = ("region", "country")          # too big for "around a point": searched by name instead
CACHE_SECONDS = 24 * 3600
CACHE_MAX = 200
PHONE_NEAR_M = 50_000                        # closer than this, distances are given from the phone
DEFAULT_CATEGORIES = ["restaurant", "attraction"]   # "any good spots in X?" with nothing more specific
MAX_HISTORY_STOPS = 25
MAX_HISTORY_NOTES = 15
KIND_WORDS = {
    "spot": "a specific spot", "neighborhood": "a neighborhood / district", "city": "a city or town",
    "region": "a region", "country": "a country",
}


@dataclass
class PlaceFocus:
    """A place the traveler is asking about, found on the map."""
    query: str                       # what was looked up: "Wedding, Berlin, Germany"
    label: str                       # how to call it: "Wedding, Berlin"
    lat: float
    lon: float
    scope: str                       # one of SCOPES
    radius_m: int                    # the search radius that fits a place of this kind and size
    neighborhood: str = ""
    city: str = ""
    region: str = ""
    country: str = ""
    country_code: str = ""
    formatted_address: str = ""
    distance_m: float | None = None  # from the traveler's phone; None without a GPS fix
    partial: bool = False            # the map matched only part of the name: `label` is the closest match
    resolved_at: float = 0.0
    extent_m: float | None = None    # how big the place really is (half the diagonal of its map box)

    def history_radius(self) -> int:
        """How far from the center the traveler's own stops and notes still count as "there"."""
        if self.wide:
            return int(min(max(self.extent_m or 0.0, 50_000.0), 2_000_000.0))
        if self.scope == "city":
            return max(self.radius_m, 25_000)
        return max(self.radius_m, 5_000)

    @property
    def wide(self) -> bool:
        return self.scope in WIDE_SCOPES


def scope_radius(scope: str, viewport_radius_m: float | None = None) -> int:
    """How far around the place's center to search: a spot 800 m; a neighborhood its own size (0.8-3 km);
    a city its own size (3-15 km); a region or country 50 km (the most Google's search takes)."""
    size = float(viewport_radius_m) if viewport_radius_m and viewport_radius_m > 0 else None
    if scope == "neighborhood":
        return int(min(3000, max(800, size))) if size else 1500
    if scope == "city":
        return int(min(15000, max(3000, size))) if size else 8000
    if scope in WIDE_SCOPES:
        return 50000
    return 800


def describe_distance(distance_m: float | None) -> str:
    """"0.8 mi away (~16 min walk)", "37 mi away", "5,060 mi away"; "" when the phone has no fix."""
    if distance_m is None:
        return ""
    miles = meters_to_miles(distance_m)
    if miles < 2.0:
        return f"{miles:.1f} mi away (~{estimate_walk_minutes(distance_m)} min walk)"
    if miles < 10:
        return f"{miles:.1f} mi away"
    return f"{miles:,.0f} mi away"


def phone_is_inside(focus: PlaceFocus) -> bool:
    """The traveler is already AT the spot or IN the neighborhood they ask about: the ordinary search
    around the phone answers that better (real walking distances)."""
    if focus.scope not in ("spot", "neighborhood") or focus.distance_m is None:
        return False
    return focus.distance_m <= max(400.0, 0.5 * focus.radius_m)


def distances_from_phone(focus: PlaceFocus) -> bool:
    """Close enough to the place that "x mi from you" means something (and not a whole region)."""
    return (not focus.wide) and focus.distance_m is not None and focus.distance_m <= PHONE_NEAR_M


def _label(detail: GeoDetail) -> str:
    place = detail.place
    name = (detail.name or "").strip()
    city = place.city if place.city and place.city != "Unknown City" else ""
    country = place.country if place.country and place.country != "Unknown Country" else ""
    if detail.scope == "country":
        return name or country or "that country"
    if detail.scope == "region":
        region = name or place.region
        return ", ".join(x for x in dict.fromkeys((region, country)) if x) or "that region"
    if detail.scope == "city":
        return ", ".join(x for x in (name or city, country) if x)
    # a neighborhood or a spot: "Wedding, Berlin" / "Hofbräuhaus München, Munich"
    parts = [name or place.neighborhood or city]
    if city and city.lower() not in parts[0].lower():
        parts.append(city)
    elif not city and country:
        parts.append(country)
    return ", ".join(x for x in parts if x) or (place.formatted_address or "that place")


class PlaceResolver:
    """Finds a named place once and remembers it for a day (each lookup is a billed map request).

    `location_service` is the service itself or a function that returns it (the agent's service can be
    swapped after the resolver was made). A lookup made near the phone is remembered apart from one made
    without it, so a place picked BECAUSE of where the traveler is never answers a lookup that must not
    know that (the shared #break_room channel)."""

    def __init__(self, location_service: Any) -> None:
        self._source = location_service
        self._cache: dict[tuple[str, tuple[float, float] | None], tuple[float, PlaceFocus]] = {}

    @property
    def location_service(self) -> Any:
        source = self._source
        if callable(source) and not hasattr(source, "geocode_detail"):
            try:
                return source()
            except Exception:
                return None
        return source

    async def resolve(self, query: str, near: tuple[float, float] | None = None) -> PlaceFocus | None:
        """The place called `query`, or None when the map does not know it. `near` is where the phone is
        (None or (0, 0) without a fix): it breaks ties between places of the same name and gives the
        distance. Never raises."""
        query = " ".join((query or "").split())[:200]
        service = self.location_service
        if not query or service is None:
            return None
        if near is not None and near[0] == 0 and near[1] == 0:
            near = None
        key = (query.lower(), (round(near[0], 1), round(near[1], 1)) if near else None)
        hit = self._cache.get(key)
        now = time.time()
        if hit and now - hit[0] < CACHE_SECONDS:
            return self._with_distance(hit[1], near)
        try:
            detail = await service.geocode_detail(query, near=near)
        except Exception as exc:
            logger.warning("Place lookup failed (%s)", type(exc).__name__)
            return None
        if detail is None:
            return None
        place = detail.place
        scope = detail.scope if detail.scope in SCOPES else "spot"
        focus = PlaceFocus(
            query=query, label=_label(detail), lat=float(place.latitude), lon=float(place.longitude),
            scope=scope, radius_m=scope_radius(scope, detail.viewport_radius_m),
            neighborhood=place.neighborhood or "", city=place.city or "", region=place.region or "",
            country=place.country or "", country_code=(place.country_code or "").upper(),
            formatted_address=place.formatted_address or "", partial=bool(detail.partial), resolved_at=now,
            extent_m=detail.viewport_radius_m,
        )
        if len(self._cache) >= CACHE_MAX:
            for old in sorted(self._cache, key=lambda k: self._cache[k][0])[: CACHE_MAX // 4]:
                self._cache.pop(old, None)
        self._cache[key] = (now, focus)
        return self._with_distance(focus, near)

    @staticmethod
    def _with_distance(focus: PlaceFocus, near: tuple[float, float] | None) -> PlaceFocus:
        distance = haversine_meters(near[0], near[1], focus.lat, focus.lon) if near else None
        return replace(focus, distance_m=distance)


# ----------------------------------------------------------------------------------------------------
# Searching there
# ----------------------------------------------------------------------------------------------------
async def search_places(
    location_service: Any,
    focus: PlaceFocus,
    categories: list[str],
    limit: int,
    filters: SearchFilters | None = None,
    phone: tuple[float, float] | None = None,
) -> list[NearbyPlace]:
    """Verified places at the focus: around its center for a spot, neighborhood or city; by name
    ("restaurants in Iceland") for a region or country. Distances are from the phone when it is close
    enough to matter (see distances_from_phone), else from the center of the place. One failed search
    never fails the others. No duplicates."""
    import asyncio

    categories = [c for c in categories if c] or list(DEFAULT_CATEGORIES)
    per_cat = limit if len(categories) <= 1 else max(3, limit - 2)

    def one(category: str) -> Any:
        if focus.wide:
            cat = match_category(category)
            text = f"{cat.google if cat else category} in {focus.label}"
            return location_service.find_nearby_places(
                focus.lat, focus.lon, category=text, radius_m=focus.radius_m, limit=per_cat,
                filters=_copy_filters(filters), raw_query=True, cutoff=False)
        return location_service.find_nearby_places(
            focus.lat, focus.lon, category=category, radius_m=focus.radius_m, limit=per_cat,
            filters=_copy_filters(filters))

    results = await asyncio.gather(*(one(c) for c in categories), return_exceptions=True)
    found: list[NearbyPlace] = []
    seen: set[str] = set()
    for res in results:
        if isinstance(res, BaseException):
            logger.warning("Place search at a named place failed (%s)", type(res).__name__)
            continue
        for p in res:
            if p.name.lower() not in seen:
                seen.add(p.name.lower())
                found.append(p)
    if phone and distances_from_phone(focus):
        moved: list[NearbyPlace] = []
        for p in found:
            if p.latitude == 0.0 and p.longitude == 0.0:
                moved.append(p)
                continue
            meters = haversine_meters(phone[0], phone[1], p.latitude, p.longitude)
            moved.append(replace(p, distance_meters=meters, distance_miles=meters_to_miles(meters),
                                 walk_minutes=estimate_walk_minutes(meters)))
        found = moved
    return found


def _copy_filters(filters: SearchFilters | None) -> SearchFilters | None:
    # find_nearby_places fills cuisine/diets into the object it is given; each search gets its own.
    return replace(filters) if filters is not None else None


# ----------------------------------------------------------------------------------------------------
# The context blocks
# ----------------------------------------------------------------------------------------------------
def place_line(idx: int, p: NearbyPlace, show_distance: bool = True) -> str:
    """One verified place, in the same "P1/D1: ..." form as the nearby list of ordinary chat."""
    rating = ""
    if p.rating:
        rating = f" | Rating: {p.rating}⭐" + (f" ({p.user_ratings_total} reviews)" if p.user_ratings_total else "")
    open_str = " | Open Now" if p.open_now is True else (" | Closed" if p.open_now is False else "")
    extras = ""
    if p.price_level:
        extras += f" | Price: {p.price_level}"
    if p.wheelchair is True:
        extras += " | Wheelchair-accessible entrance"
    elif p.wheelchair is False:
        extras += " | NOT wheelchair accessible"
    if p.dogs_allowed is True:
        extras += " | Dogs allowed"
    if p.hours:
        extras += f" | Hours: {p.hours}"
    distance = ""
    if show_distance:
        distance = f", {p.distance_miles:.2f} mi"
        if p.distance_miles <= 3:
            distance += f" (~{p.walk_minutes} min walk)"
    return f"P{idx}/D{idx}: {p.name} ({p.category}){distance}{rating}{open_str}{extras} | {p.address}"


def places_block(focus: PlaceFocus, places: list[NearbyPlace], filters: SearchFilters | None = None) -> str:
    """The verified places at the focus ("" when none were found)."""
    if not places:
        return ""
    if focus.wide:
        measured = f"These were searched by name across {focus.label}; no distances are given."
    elif distances_from_phone(focus):
        measured = "Distances are measured from the traveler's phone."
    else:
        measured = (f"Distances are measured from the center of {focus.label}, NOT from the traveler "
                    "(who is somewhere else).")
    lines = [f"\n=== VERIFIED PLACES IN / NEAR {focus.label.upper()} (Google Maps) ===", measured]
    if filters is not None and filters.any():
        lines.append(f"(Searched with the user's filters: {filters.describe()}. If a place's details "
                     "don't confirm a filter, say so rather than promising it.)")
    lines += [place_line(i, p, show_distance=not focus.wide) for i, p in enumerate(places, 1)]
    return "\n".join(lines)


def focus_block(
    focus: PlaceFocus,
    weather: Any = None,
    country_ctx: Any = None,
    forecast: list[dict[str, Any]] | None = None,
    phone_country_code: str = "",
) -> str:
    """What the model should know about the place itself: what it is, how far from the traveler, the
    time and weather there, the next days, and the money facts when it is in another country."""
    lines = ["=== THE PLACE THE TRAVELER IS ASKING ABOUT (they are NOT there right now) ===",
             f"- Place: {focus.label} ({KIND_WORDS.get(focus.scope, 'a place')})"]
    if focus.partial:
        lines.append(f"- Note: the map had no exact match for \"{focus.query}\"; this is the closest one. "
                     "Say so in one short clause.")
    if focus.formatted_address and focus.formatted_address.lower() != focus.label.lower():
        lines.append(f"- On the map: {focus.formatted_address}")
    away = describe_distance(focus.distance_m)
    lines.append(f"- From the traveler's phone: {away}" if away
                 else "- From the traveler's phone: unknown (no GPS fix)")
    tz = getattr(weather, "timezone", None)
    if tz:
        try:
            lines.append(f"- Local time there: {datetime.now(ZoneInfo(tz)).strftime('%I:%M %p (%A)')}")
        except Exception:
            pass
    if weather is not None:
        try:
            lines.append(
                f"- Weather there now: {weather.temp_f}°F ({weather.temp_c}°C), {weather.condition}, "
                f"rain chance {weather.precip_probability}%")
        except AttributeError:
            pass
    for f in (forecast or [])[:3]:
        try:
            lines.append(f"- Forecast {f['date']}: {f['condition']}, {f['high_f']}°F/{f['high_c']}°C high, "
                         f"{f['low_f']}°F/{f['low_c']}°C low, rain {f['rain_pct']}%")
        except (KeyError, TypeError):
            continue
    abroad = bool(focus.country_code) and focus.country_code.upper() != (phone_country_code or "").upper()
    if country_ctx is not None and abroad:
        rate = getattr(country_ctx, "usd_to_local_rate", None)
        code = getattr(country_ctx, "currency_code", "")
        if code:
            lines.append(f"- Currency there: {code}" + (f", live rate $1.00 USD = {rate:,.2f} {code}" if rate else ""))
        for label, attr in (("Tipping", "tipping_norm"), ("Payment / cash", "payment_norm"),
                            ("Tap water", "tap_water"), ("Plugs", "plug_types"),
                            ("Emergency number", "emergency_number")):
            value = getattr(country_ctx, attr, "")
            if value:
                lines.append(f"- {label} there: {value}")
    return "\n".join(lines)


def history_block(
    focus: PlaceFocus,
    visits: list[dict[str, Any]],
    stops: list[Any],
    entries: list[Any],
    tz_name: str | None = None,
) -> str:
    """The traveler's OWN record at the place: when they were there (GPS log), where they stopped, and
    what they wrote in the journal. Says so plainly when nothing is on record."""
    try:
        zone = ZoneInfo(tz_name) if tz_name else None
    except Exception:
        zone = None

    def when(ts: float, with_time: bool = True) -> str:
        moment = datetime.fromtimestamp(ts, zone) if zone else datetime.fromtimestamp(ts)
        text = moment.strftime("%a %b %d %Y, %I %p" if with_time else "%a %b %d %Y")
        return text.replace(" 0", " ")

    head = f"=== THE TRAVELER'S OWN HISTORY IN / NEAR {focus.label.upper()} (their GPS log and journal) ==="
    if not visits and not stops and not entries:
        return (head + f"\nNothing is on record for {focus.label}: no GPS points, stops or journal notes "
                "there. (GPS points older than a few months are cleared; journal notes are kept.) Say so "
                "plainly instead of guessing what they did.")
    lines = [head, "Times are local to that place." if zone else "Times are in the PC's time zone."]
    for v in visits[:6]:
        same_day = when(v["first_ts"], False) == when(v["last_ts"], False)
        span = when(v["first_ts"]) if same_day else f"{when(v['first_ts'])} to {when(v['last_ts'])}"
        lines.append(f"- There: {span}")
    if stops:
        lines.append("Stops (where they stayed put a while), newest first:")
        for s in stops[:MAX_HISTORY_STOPS]:
            where = s.neighborhood or s.city or "unknown area"
            if s.city and s.neighborhood and s.city != s.neighborhood:
                where += f", {s.city}"
            street = f" ({s.formatted_address.split(',')[0]})" if getattr(s, "formatted_address", "") else ""
            lines.append(f"- {where}{street}: arrived {when(s.arrived_at)}, stayed "
                         f"{int(round(s.duration_minutes))} min")
        if len(stops) > MAX_HISTORY_STOPS:
            lines.append(f"- ... and {len(stops) - MAX_HISTORY_STOPS} earlier stops")
    if entries:
        lines.append("Journal notes written there, newest first:")
        for e in entries[:MAX_HISTORY_NOTES]:
            body = " ".join((e.body or "").split())[:200]
            lines.append(f"- {when(e.created_at)} @ {e.title}: {body}"
                         + (f" (rated {e.rating}/5)" if e.rating else "")
                         + (" [photo]" if e.media_url else ""))
    return "\n".join(lines)


def public_block(focus: PlaceFocus, places: list[NearbyPlace]) -> str:
    """Map facts about a place for the shared #break_room channel: only what anyone could look up.
    Nothing about where the traveler is, their trips, journal or chats may ever go in here."""
    lines = [f"=== PUBLIC MAP DATA NineS LOOKED UP FOR {focus.label.upper()} ==="]
    if focus.formatted_address:
        lines.append(f"On the map: {focus.formatted_address}")
    for p in places[:5]:
        rating = f" ★{p.rating}" if p.rating else ""
        price = f" {p.price_level}" if p.price_level else ""
        lines.append(f"- {p.name} ({p.category}){rating}{price} | {p.address} | <{p.maps_url}>")
    if len(lines) == 1 + bool(focus.formatted_address):
        lines.append("(No verified places came back from the map search.)")
    return "\n".join(lines)


def offline_block(focus: PlaceFocus, places: list[NearbyPlace]) -> str:
    """What NineS can say about the place without a model: the verified spots, with map links."""
    lines = [f"🛰️ About **{focus.label}** (not where you are now):"]
    away = describe_distance(focus.distance_m)
    if away:
        lines.append(f"📍 {away} from your phone.")
    for p in places[:5]:
        rating = f" · {p.rating}⭐" if p.rating else ""
        lines.append(f"- **[{p.name}](<{p.maps_url}>)** ({p.category}){rating} · {p.address}")
    if not places:
        lines.append("I have no verified spots for it right now.")
    return "\n".join(lines)
