from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import quote_plus, unquote
import httpx

from services.taxi import without_name
from services.categories import BY_KEY, CUISINES, SearchFilters, match_category, parse_filters

OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
PRICE_SYMBOLS = {
    "PRICE_LEVEL_FREE": "Free",
    "PRICE_LEVEL_INEXPENSIVE": "$",
    "PRICE_LEVEL_MODERATE": "$$",
    "PRICE_LEVEL_EXPENSIVE": "$$$",
    "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$",
}
# Price filters only make sense for places that sell food or drink.
FOOD_DRINK_KEYS = {
    "restaurant", "cafe", "bar", "breakfast", "bakery", "dessert", "late_food", "food_market",
    "sports_bar", "nightclub",
}
OVERPASS_SERVER_TIMEOUT = 8.0      # seconds to wait on one server before trying the next
PHOTON_REVERSE_URL = "https://photon.komoot.io/reverse"
OVERPASS_HEAD_START = 2.5         # seconds before a slow server gets company
OVERPASS_SERVER_COOLDOWN = 5 * 60  # skip a server for 5 minutes after it fails
NEARBY_CACHE_SECONDS = 10 * 60     # reuse nearby results for the same spot and category
logger = logging.getLogger("nines.location")
USER_AGENT = "NineS-TravelCompanion/1.0 (Discord Travel Assistant)"

COORD_REGEX = re.compile(
    r"(?P<lat>[-+]?\d{1,2}\.\d{3,})\s*,\s*(?P<lon>[-+]?\d{1,3}\.\d{3,})"
)
GMAPS_AT_REGEX = re.compile(
    r"@(?P<lat>[-+]?\d{1,2}\.\d{3,}),(?P<lon>[-+]?\d{1,3}\.\d{3,})"
)
APPLE_MAPS_REGEX = re.compile(
    r"(?:ll|q)=(?P<lat>[-+]?\d{1,2}\.\d{3,})\s*,\s*(?P<lon>[-+]?\d{1,3}\.\d{3,})"
)
# A Google Maps, Apple Maps or geo: link in a chat message, up to the next space.
MAP_LINK_REGEX = re.compile(
    r"(?:https?://)?(?:(?:www\.)?google\.[a-z]{2,3}(?:\.[a-z]{2})?/maps|maps\.google\.[a-z]{2,3}(?:\.[a-z]{2})?"
    r"|maps\.apple\.com)\S*|\bgeo:\S+",
    re.IGNORECASE,
)


@dataclass
class GeoPlace:
    latitude: float
    longitude: float
    neighborhood: str
    city: str
    region: str
    country: str
    country_code: str
    formatted_address: str


@dataclass
class GeoDetail:
    """One place found by name, with what KIND of place it is (1.6.0: questions about places away from
    the phone). `place` holds the hit's own coordinates and names: neighborhood and city are empty when
    the hit is bigger than that (a region, a country)."""
    place: GeoPlace
    name: str                               # "Wedding", "Munich", "Hofbräuhaus München"
    scope: str                              # "spot" | "neighborhood" | "city" | "region" | "country"
    viewport_radius_m: float | None = None  # half the diagonal of the box the map would show for it
    types: list[str] = field(default_factory=list)
    partial: bool = False                   # the map matched only part of what was asked (closest match)


@dataclass
class NearbyPlace:
    name: str
    category: str
    distance_meters: float
    distance_miles: float
    walk_minutes: int
    address: str
    rating: float | None
    user_ratings_total: int | None
    open_now: bool | None
    maps_url: str
    latitude: float = 0.0
    longitude: float = 0.0
    place_id: str | None = None
    price_level: str | None = None      # "$" .. "$$$$"
    wheelchair: bool | None = None      # wheelchair-accessible entrance
    dogs_allowed: bool | None = None
    hours: str | None = None            # raw opening hours text (OpenStreetMap)
    emergency_room: bool | None = None  # a hospital that takes emergencies (OpenStreetMap)

    @property
    def directions_url(self) -> str:
        """Google Maps walking directions from wherever the phone is to this place."""
        return build_directions_url(self.name, self.latitude, self.longitude, self.place_id)


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in meters between two WGS84 coordinates."""
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def meters_to_miles(meters: float) -> float:
    return meters * 0.000621371


def estimate_walk_minutes(meters: float) -> int:
    # Average urban walking speed ~75 meters/minute
    return max(1, round(meters / 75.0))


def build_directions_url(
    name: str, lat: float, lon: float, place_id: str | None = None, mode: str = "walking"
) -> str:
    # Opens Google Maps navigation (app on phones) from your current position.
    dest = quote_plus(f"{lat:.6f},{lon:.6f}")
    url = f"https://www.google.com/maps/dir/?api=1&destination={dest}&travelmode={mode}"
    if place_id:
        url += f"&destination_place_id={place_id}"
    return url


def build_google_maps_url(name: str, lat: float, lon: float, place_id: str | None = None) -> str:
    query = quote_plus(f"{name} {lat:.6f},{lon:.6f}")
    if place_id:
        return f"https://www.google.com/maps/search/?api=1&query={query}&query_place_id={place_id}"
    return f"https://www.google.com/maps/search/?api=1&query={query}"


def extract_coordinates_from_text(text: str) -> tuple[float, float] | None:
    """Extract (lat, lon) from Google Maps URLs, Apple Maps URLs, or raw text."""
    return _coordinates_in(text, (GMAPS_AT_REGEX, APPLE_MAPS_REGEX, COORD_REGEX))


def extract_shared_location(text: str) -> tuple[float, float] | None:
    """(lat, lon) from a chat message: a Google Maps, Apple Maps or geo: link anywhere in it, or a message
    that is nothing but a "lat, lon" pair. Number pairs inside ordinary chat (prices such as "45.000, 12.500"
    in many countries) are left alone, so they never move the stored location."""
    found = _coordinates_in(text, (GMAPS_AT_REGEX, APPLE_MAPS_REGEX))
    if found is None:
        # Any pair inside a map link counts (".../maps/search/?api=1&query=lat,lon", "geo:lat,lon", "%2C").
        for link in MAP_LINK_REGEX.finditer(text):
            found = _coordinates_in(unquote(link.group(0)), (GMAPS_AT_REGEX, APPLE_MAPS_REGEX, COORD_REGEX))
            if found is not None:
                break
    if found is None:
        bare = text.strip().rstrip(".").strip().strip("()").strip()
        if COORD_REGEX.fullmatch(bare):
            found = _coordinates_in(bare, (COORD_REGEX,))
    return found


def _coordinates_in(text: str, patterns: tuple[re.Pattern[str], ...]) -> tuple[float, float] | None:
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            try:
                lat = float(match.group("lat"))
                lon = float(match.group("lon"))
                if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                    return lat, lon
            except ValueError:
                continue
    return None


def _check_google_http(resp: httpx.Response) -> None:
    """Raise with Google's own explanation, never the request URL (it holds the key)."""
    if resp.status_code < 400:
        return
    try:
        msg = resp.json().get("error", {}).get("message") or resp.json().get("error_message")
    except Exception:
        msg = None
    raise RuntimeError(f"HTTP {resp.status_code}: {(msg or resp.reason_phrase)[:200]}")


def _raise_google_status(data: dict[str, Any]) -> None:
    """The Geocoding API answers HTTP 200 even for a bad key; the problem is in `status`."""
    status = data.get("status")
    if status and status not in ("OK", "ZERO_RESULTS"):
        raise RuntimeError(f"{status}: {data.get('error_message', 'no details')}")


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


_CITY_TYPES = {"locality", "postal_town", "administrative_area_level_2", "administrative_area_level_3",
               "colloquial_area"}
_AREA_TYPES = {"neighborhood", "postal_code", "administrative_area_level_4", "administrative_area_level_5"}
_NOMINATIM_SCOPES = {
    "country": "country",
    "state": "region", "region": "region", "province": "region", "state_district": "region",
    "city": "city", "town": "city", "village": "city", "municipality": "city", "county": "city",
    "hamlet": "city",
    "suburb": "neighborhood", "neighbourhood": "neighborhood", "quarter": "neighborhood",
    "city_district": "neighborhood", "borough": "neighborhood", "district": "neighborhood",
    "postcode": "neighborhood",
}


def google_scope(types: list[str]) -> str:
    """What kind of place a Google result is, from its `types`."""
    t = set(types or [])
    if t & {"country", "continent"}:
        return "country"
    if "administrative_area_level_1" in t or "archipelago" in t:
        return "region"
    if t & _CITY_TYPES:
        return "city"
    if t & _AREA_TYPES or any(x.startswith("sublocality") for x in t):
        return "neighborhood"
    return "spot"


def _box_radius_m(south: float, west: float, north: float, east: float) -> float | None:
    """Half the diagonal of a map box, in meters (None for a box that is not one)."""
    try:
        size = haversine_meters(float(south), float(west), float(north), float(east)) / 2.0
    except (TypeError, ValueError):
        return None
    return size if size > 0 else None


def _typed_name(query: str) -> str:
    """The name the traveler typed, before the first comma: "hofbräuhaus, munich" -> "Hofbräuhaus"."""
    name = " ".join(query.split(",")[0].split())
    return name.title() if name == name.lower() else name


class LocationService:
    """Handles geocoding, reverse geocoding, and nearby POI search with Google Maps + OSM fallback."""

    # Nominatim's usage policy allows at most 1 request per second.
    NOMINATIM_MIN_INTERVAL = 1.1

    def __init__(self, google_maps_api_key: str | None = None) -> None:
        self.google_maps_api_key = google_maps_api_key
        self._client = httpx.AsyncClient(timeout=12.0, headers={"User-Agent": USER_AGENT})
        self._overpass_down_until: dict[str, float] = {}
        self._google_warned_at: dict[str, float] = {}
        self._nearby_cache: dict[tuple[Any, ...], tuple[float, list[NearbyPlace]]] = {}
        self._nominatim_lock = asyncio.Lock()
        self._nominatim_last = 0.0

    async def close(self) -> None:
        await self._client.aclose()

    async def _nominatim_get(self, url: str, params: dict[str, str]) -> Any:
        async with self._nominatim_lock:
            wait = self.NOMINATIM_MIN_INTERVAL - (time.monotonic() - self._nominatim_last)
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                resp = await self._client.get(url, params=params)
            finally:
                self._nominatim_last = time.monotonic()
        resp.raise_for_status()
        return resp.json()

    def _google_failed(self, what: str, exc: Exception) -> None:
        """Log Google problems (bad key, API not enabled) instead of hiding them,
        at most once every 10 minutes per feature so the log doesn't flood."""
        now = time.time()
        if now - self._google_warned_at.get(what, 0) > 600:
            self._google_warned_at[what] = now
            logger.warning(
                "Google %s failed, using free OpenStreetMap instead: %s", what, exc
            )

    async def reverse_geocode(self, lat: float, lon: float) -> GeoPlace:
        if self.google_maps_api_key:
            try:
                return await self._google_reverse_geocode(lat, lon)
            except Exception as exc:
                self._google_failed("address lookup (Geocoding API)", exc)
        return await self._nominatim_reverse_geocode(lat, lon)

    async def geocode(self, query: str) -> GeoPlace | None:
        coords = extract_coordinates_from_text(query)
        if coords:
            return await self.reverse_geocode(coords[0], coords[1])

        if self.google_maps_api_key:
            try:
                res = await self._google_geocode(query)
                if res:
                    return res
            except Exception as exc:
                self._google_failed("place search (Geocoding API)", exc)
        return await self._nominatim_geocode(query)

    # --- 1.6.0: a place by name, with its kind and size ---------------------------------------------
    async def geocode_detail(self, query: str, near: tuple[float, float] | None = None) -> GeoDetail | None:
        """Find a place by name ("Wedding, Berlin", "Munich", "Iceland", "Hofbräuhaus Munich") and say
        what kind of place it is and how big, so a search there can use a fitting radius. `near` (where
        the phone is) only breaks ties between places with the same name. None when the map knows no
        such place. Google first (a full match; else a named-place search; else the closest match), then
        OpenStreetMap, like geocode(); never raises for a place that is simply not found."""
        query = " ".join((query or "").split())
        if not query:
            return None
        coords = extract_coordinates_from_text(query)
        if coords:
            here = await self.reverse_geocode(coords[0], coords[1])
            return GeoDetail(place=here, name=here.neighborhood or here.city, scope="spot")
        closest: GeoDetail | None = None
        if self.google_maps_api_key:
            try:
                found = await self._google_geocode_detail(query, near)
                if found and not found.partial:
                    return found
                closest = found
            except Exception as exc:
                self._google_failed("place search (Geocoding API)", exc)
            try:
                # A business or a sight ("Hofbräuhaus Munich") is not an address: ask the places search.
                named = await self._google_place_lookup(query, near)
                if named:
                    return named
            except Exception as exc:
                self._google_failed("named place search (Places API (New))", exc)
            if closest:
                return closest
        try:
            return await self._nominatim_geocode_detail(query)
        except Exception as exc:
            logger.warning("OpenStreetMap place search failed for a named place: %s", type(exc).__name__)
            return None

    @staticmethod
    def _detail_from_components(
        comps: list[dict[str, Any]], long_key: str, short_key: str
    ) -> tuple[str, str, str, str, str]:
        """(neighborhood, city, region, country, country_code) from Google address components."""
        neighborhood = city = region = country = country_code = ""
        for comp in comps or []:
            types = comp.get("types", [])
            if not neighborhood and any(
                t in types for t in ("neighborhood", "sublocality", "sublocality_level_1",
                                     "sublocality_level_2", "ward")
            ):
                neighborhood = comp.get(long_key, "")
            if not city and any(t in types for t in ("locality", "postal_town")):
                city = comp.get(long_key, "")
            if not region and "administrative_area_level_1" in types:
                region = comp.get(long_key, "")
            if not country and "country" in types:
                country = comp.get(long_key, "")
                country_code = (comp.get(short_key, "") or "").upper()
        if not city:
            for comp in comps or []:
                if any(t in comp.get("types", []) for t in ("administrative_area_level_3",
                                                            "administrative_area_level_2")):
                    city = comp.get(long_key, "")
                    break
        return neighborhood, city, region, country, country_code

    async def _google_geocode_detail(self, query: str, near: tuple[float, float] | None) -> GeoDetail | None:
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {"address": query, "key": self.google_maps_api_key, "language": "en"}
        if near and (near[0] or near[1]):
            # A soft preference for results around the phone, not a limit.
            params["bounds"] = (f"{near[0] - 0.5:.4f},{near[1] - 0.5:.4f}|"
                                f"{near[0] + 0.5:.4f},{near[1] + 0.5:.4f}")
        resp = await self._client.get(url, params=params)
        _check_google_http(resp)
        data = resp.json()
        _raise_google_status(data)
        results = data.get("results", [])
        if not results:
            return None
        first = results[0]
        geometry = first.get("geometry", {})
        loc = geometry.get("location", {})
        if "lat" not in loc or "lng" not in loc:
            return None
        types = list(first.get("types", []))
        scope = google_scope(types)
        comps = first.get("address_components", [])
        neighborhood, city, region, country, cc = self._detail_from_components(comps, "long_name", "short_name")
        if scope in ("region", "country"):
            neighborhood = city = ""
        elif scope == "city":
            neighborhood = ""
        box = geometry.get("viewport") or geometry.get("bounds") or {}
        sw, ne = box.get("southwest", {}), box.get("northeast", {})
        radius = _box_radius_m(sw.get("lat"), sw.get("lng"), ne.get("lat"), ne.get("lng")) if sw and ne else None
        head = comps[0] if comps else {}
        if scope == "spot" or set(head.get("types", [])) & {"street_number", "route", "postal_code"}:
            name = _typed_name(query)
        else:
            name = head.get("long_name") or _typed_name(query)
        formatted = first.get("formatted_address", "")
        return GeoDetail(
            place=GeoPlace(
                latitude=float(loc["lat"]), longitude=float(loc["lng"]), neighborhood=neighborhood, city=city,
                region=region, country=country, country_code=cc, formatted_address=formatted,
            ),
            name=name, scope=scope, viewport_radius_m=radius, types=types,
            partial=bool(first.get("partial_match")),
        )

    async def _google_place_lookup(self, query: str, near: tuple[float, float] | None) -> GeoDetail | None:
        """One named place (a bar, a museum, a station) from the Places search."""
        url = "https://places.googleapis.com/v1/places:searchText"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.google_maps_api_key or "",
            "X-Goog-FieldMask": ("places.id,places.displayName,places.formattedAddress,places.location,"
                                 "places.viewport,places.types,places.addressComponents"),
        }
        payload: dict[str, Any] = {"textQuery": query, "maxResultCount": 1, "languageCode": "en"}
        if near and (near[0] or near[1]):
            payload["locationBias"] = {"circle": {"center": {"latitude": near[0], "longitude": near[1]},
                                                  "radius": 50000.0}}
        resp = await self._client.post(url, headers=headers, json=payload)
        _check_google_http(resp)
        items = resp.json().get("places", [])
        if not items:
            return None
        item = items[0]
        loc = item.get("location", {})
        if "latitude" not in loc or "longitude" not in loc:
            return None
        types = list(item.get("types", []))
        scope = google_scope(types)
        neighborhood, city, region, country, cc = self._detail_from_components(
            item.get("addressComponents", []), "longText", "shortText")
        if scope in ("region", "country"):
            neighborhood = city = ""
        elif scope == "city":
            neighborhood = ""
        box = item.get("viewport") or {}
        low, high = box.get("low", {}), box.get("high", {})
        radius = (_box_radius_m(low.get("latitude"), low.get("longitude"), high.get("latitude"),
                                high.get("longitude")) if low and high else None)
        return GeoDetail(
            place=GeoPlace(
                latitude=float(loc["latitude"]), longitude=float(loc["longitude"]), neighborhood=neighborhood,
                city=city, region=region, country=country, country_code=cc,
                formatted_address=item.get("formattedAddress", ""),
            ),
            name=item.get("displayName", {}).get("text") or _typed_name(query),
            scope=scope, viewport_radius_m=radius, types=types,
        )

    async def _nominatim_geocode_detail(self, query: str) -> GeoDetail | None:
        url = "https://nominatim.openstreetmap.org/search"
        params = {"q": query, "format": "jsonv2", "limit": "1", "addressdetails": "1", "accept-language": "en"}
        results = await self._nominatim_get(url, params)
        if not results:
            return None
        first = results[0]
        kind = str(first.get("addresstype") or first.get("type") or "")
        scope = _NOMINATIM_SCOPES.get(kind, "spot")
        addr = first.get("address", {})
        neighborhood = (addr.get("neighbourhood") or addr.get("suburb") or addr.get("quarter")
                        or addr.get("city_district") or addr.get("borough") or "")
        city = (addr.get("city") or addr.get("town") or addr.get("village") or addr.get("municipality")
                or addr.get("county") or "")
        if scope in ("region", "country"):
            neighborhood = city = ""
        elif scope == "city":
            neighborhood = ""
        box = first.get("boundingbox") or []
        radius = _box_radius_m(box[0], box[2], box[1], box[3]) if len(box) == 4 else None
        return GeoDetail(
            place=GeoPlace(
                latitude=float(first["lat"]), longitude=float(first["lon"]), neighborhood=neighborhood,
                city=city, region=addr.get("state") or addr.get("region") or "",
                country=addr.get("country") or "", country_code=(addr.get("country_code") or "").upper(),
                formatted_address=first.get("display_name", ""),
            ),
            name=first.get("name") or _typed_name(query), scope=scope, viewport_radius_m=radius,
            types=[kind] if kind else [],
        )

    async def find_nearby_places(
        self,
        lat: float,
        lon: float,
        category: str = "restaurant",
        radius_m: int = 1200,
        limit: int = 6,
        filters: SearchFilters | None = None,
        raw_query: bool = False,
        cutoff: bool = True,
    ) -> list[NearbyPlace]:
        """`category` is a category key ("restroom", "cafe"...) or free text ("ramen").
        raw_query=True sends the text to Google exactly as written ("Cold War sites in Berlin").
        cutoff=False (1.6.0, for a whole region or country: "restaurants in Iceland") keeps results
        however far they are from lat/lon; such a search has no OpenStreetMap fallback."""
        filters = filters or SearchFilters()
        # Free text like "vegan ramen" (from /nearby) carries its own dish and diet.
        from_text = parse_filters(category)
        filters.cuisine = filters.cuisine or from_text.cuisine
        filters.diets = filters.diets or from_text.diets
        if self.google_maps_api_key:
            # Each Google search is billed: reuse results for the same spot (~100 m),
            # search and filters for 10 minutes (briefings and follow-ups repeat a lot).
            gkey = ("g", round(lat, 3), round(lon, 3), category.lower(), radius_m, limit,
                    filters.key(), raw_query, cutoff)
            hit = self._nearby_cache.get(gkey)
            if hit and time.time() - hit[0] < NEARBY_CACHE_SECONDS:
                return hit[1]
            try:
                places = await self._google_nearby_search(
                    lat, lon, category, radius_m, limit, filters, raw_query, cutoff
                )
                if places:
                    if len(self._nearby_cache) > 300:
                        self._nearby_cache.clear()
                    self._nearby_cache[gkey] = (time.time(), places)
                    return places
            except Exception as exc:
                self._google_failed("nearby search (Places API (New))", exc)
        if not cutoff:
            return []          # "restaurants in Iceland" is a text search; OpenStreetMap has no such thing
        return await self._overpass_nearby_search(lat, lon, category, radius_m, limit, filters)

    async def _google_reverse_geocode(self, lat: float, lon: float) -> GeoPlace:
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {"latlng": f"{lat},{lon}", "key": self.google_maps_api_key, "language": "en"}
        resp = await self._client.get(url, params=params)
        _check_google_http(resp)
        data = resp.json()
        _raise_google_status(data)

        results = data.get("results", [])
        if not results:
            raise ValueError("No Google reverse geocode results")

        first = results[0]
        comps = first.get("address_components", [])
        neighborhood = ""
        city = ""
        region = ""
        country = ""
        country_code = ""

        for comp in comps:
            types = comp.get("types", [])
            if not neighborhood and any(
                t in types for t in ("neighborhood", "sublocality", "sublocality_level_1", "ward")
            ):
                neighborhood = comp.get("long_name", "")
            if not city and any(t in types for t in ("locality", "postal_town", "administrative_area_level_2")):
                city = comp.get("long_name", "")
            if not region and "administrative_area_level_1" in types:
                region = comp.get("long_name", "")
            if not country and "country" in types:
                country = comp.get("long_name", "")
                country_code = comp.get("short_name", "").upper()

        return GeoPlace(
            latitude=lat,
            longitude=lon,
            neighborhood=neighborhood or city or "Local Area",
            city=city or region or "Unknown City",
            region=region,
            country=country or "Unknown Country",
            country_code=country_code,
            formatted_address=first.get("formatted_address", f"{lat:.5f}, {lon:.5f}"),
        )

    async def _nominatim_reverse_geocode(self, lat: float, lon: float) -> GeoPlace:
        url = "https://nominatim.openstreetmap.org/reverse"
        params = {
            "lat": str(lat),
            "lon": str(lon),
            "format": "jsonv2",
            "accept-language": "en",
            "zoom": "18",
        }
        data = await self._nominatim_get(url, params)

        addr = data.get("address", {})
        neighborhood = (
            addr.get("neighbourhood")
            or addr.get("suburb")
            or addr.get("quarter")
            or addr.get("city_district")
            or addr.get("borough")
            or ""
        )
        city = (
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("municipality")
            or addr.get("county")
            or ""
        )
        region = addr.get("state") or addr.get("region") or ""
        country = addr.get("country") or ""
        country_code = (addr.get("country_code") or "").upper()

        return GeoPlace(
            latitude=lat,
            longitude=lon,
            neighborhood=neighborhood or city or "Local Area",
            city=city or region or "Unknown City",
            region=region,
            country=country or "Unknown Country",
            country_code=country_code,
            formatted_address=data.get("display_name", f"{lat:.5f}, {lon:.5f}"),
        )

    async def _google_geocode(self, query: str) -> GeoPlace | None:
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {"address": query, "key": self.google_maps_api_key, "language": "en"}
        resp = await self._client.get(url, params=params)
        _check_google_http(resp)
        data = resp.json()
        _raise_google_status(data)

        results = data.get("results", [])
        if not results:
            return None
        loc = results[0]["geometry"]["location"]
        return await self._google_reverse_geocode(loc["lat"], loc["lng"])

    async def _nominatim_geocode(self, query: str) -> GeoPlace | None:
        url = "https://nominatim.openstreetmap.org/search"
        params = {
            "q": query,
            "format": "jsonv2",
            "limit": "1",
            "addressdetails": "1",
            "accept-language": "en",
        }
        results = await self._nominatim_get(url, params)

        if not results:
            return None
        first = results[0]
        lat = float(first["lat"])
        lon = float(first["lon"])
        around = await self._nominatim_reverse_geocode(lat, lon)
        # The address of the place itself, not of whatever stands nearest to the middle of it (3.5.0).
        return replace(around, formatted_address=first.get("display_name") or around.formatted_address)

    async def local_entry(self, query: str, lat: float, lon: float) -> dict[str, str] | None:
        """The same place in the language and script spoken there: {"name", "address"}. None when the free map has
        no entry within 200 m of (lat, lon): a wrong address is worse than an English one."""
        try:
            found = await self._nominatim_get("https://nominatim.openstreetmap.org/search",
                                              {"q": query, "format": "jsonv2", "limit": "3", "addressdetails": "0"})
        except Exception as exc:
            logger.info("No local-language address: %s", type(exc).__name__)
            return None
        for hit in found or []:
            if haversine_meters(lat, lon, float(hit["lat"]), float(hit["lon"])) <= 200 and hit.get("display_name"):
                name = hit.get("name") or ""
                return {"name": name, "address": without_name(hit["display_name"], name)}
        return None

    async def _google_nearby_search(
        self,
        lat: float,
        lon: float,
        category: str,
        radius_m: int,
        limit: int,
        filters: SearchFilters | None = None,
        raw_query: bool = False,
        cutoff: bool = True,
    ) -> list[NearbyPlace]:
        filters = filters or SearchFilters()
        cat = None if raw_query else match_category(category)
        base = cat.google if cat else category  # free text like "ramen" goes straight to Google
        # Words Google understands well go in the query; price/open-now are real API filters.
        is_food = cat is None or cat.key in FOOD_DRINK_KEYS
        extra = (
            [filters.cuisine]
            if is_food and filters.cuisine and filters.cuisine not in base
            else []
        )
        extra += filters.diets if is_food else []
        if filters.late_night:
            extra.append("open late")
        if filters.dog_friendly:
            extra.append("dog friendly")
        if filters.wheelchair:
            extra.append("wheelchair accessible")
        query = " ".join(extra + [base])
        url = "https://places.googleapis.com/v1/places:searchText"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.google_maps_api_key or "",
            "X-Goog-FieldMask": (
                "places.id,places.displayName,places.formattedAddress,"
                "places.location,places.rating,places.userRatingCount,"
                "places.currentOpeningHours.openNow,places.primaryTypeDisplayName,"
                "places.priceLevel,places.accessibilityOptions.wheelchairAccessibleEntrance"
                + (",places.allowsDogs" if filters.dog_friendly else "")
            ),
        }
        payload = {
            "textQuery": query,
            "maxResultCount": limit,
            "locationBias": {
                "circle": {
                    "center": {"latitude": lat, "longitude": lon},
                    "radius": float(radius_m),
                }
            },
            "languageCode": "en",
        }
        if filters.open_now:
            payload["openNow"] = True
        if filters.price and (cat is None or cat.key in FOOD_DRINK_KEYS):
            payload["priceLevels"] = (
                ["PRICE_LEVEL_INEXPENSIVE", "PRICE_LEVEL_MODERATE"]
                if filters.price == "cheap"
                else ["PRICE_LEVEL_EXPENSIVE", "PRICE_LEVEL_VERY_EXPENSIVE"]
            )
        resp = await self._client.post(url, headers=headers, json=payload)
        _check_google_http(resp)
        data = resp.json()

        places: list[NearbyPlace] = []
        for item in data.get("places", []):
            loc = item.get("location", {})
            p_lat = loc.get("latitude", lat)
            p_lon = loc.get("longitude", lon)
            dist_m = haversine_meters(lat, lon, p_lat, p_lon)
            name = item.get("displayName", {}).get("text", "Unnamed Place")
            place_id = item.get("id")
            cat_name = item.get("primaryTypeDisplayName", {}).get("text", category.title())
            open_now = item.get("currentOpeningHours", {}).get("openNow")
            price = PRICE_SYMBOLS.get(item.get("priceLevel", ""))
            wheelchair = item.get("accessibilityOptions", {}).get("wheelchairAccessibleEntrance")

            places.append(
                NearbyPlace(
                    name=name,
                    category=cat_name,
                    distance_meters=dist_m,
                    distance_miles=meters_to_miles(dist_m),
                    walk_minutes=estimate_walk_minutes(dist_m),
                    address=item.get("formattedAddress", ""),
                    rating=item.get("rating"),
                    user_ratings_total=item.get("userRatingCount"),
                    open_now=open_now,
                    maps_url=build_google_maps_url(name, p_lat, p_lon, place_id),
                    place_id=place_id,
                    price_level=price,
                    wheelchair=wheelchair,
                    dogs_allowed=item.get("allowsDogs"),
                    latitude=p_lat,
                    longitude=p_lon,
                )
            )
        if not cutoff:
            return places[:limit]      # a whole region: keep Google's own order (its best first)
        # Google only *prefers* the area; drop results well outside walking range.
        places = [p for p in places if p.distance_meters <= radius_m * 2]
        places.sort(key=lambda p: p.distance_meters)
        return places[:limit]

    async def _overpass_nearby_search(
        self,
        lat: float,
        lon: float,
        category: str,
        radius_m: int,
        limit: int,
        filters: SearchFilters | None = None,
    ) -> list[NearbyPlace]:
        filters = filters or SearchFilters()
        cat_lower = category.lower().strip()
        cat = match_category(cat_lower) or BY_KEY["restaurant"]
        # ~100 m grid: the same nearby list is fine while you're standing in one spot.
        cache_key = (round(lat, 3), round(lon, 3), cat.key, radius_m, limit, filters.key())
        cached = self._nearby_cache.get(cache_key)
        if cached and time.time() - cached[0] < NEARBY_CACHE_SECONDS:
            return cached[1]
        # Extra tag conditions for the filters OpenStreetMap can express.
        conds = "" if cat.unnamed_ok else '["name"]'
        if filters.wheelchair:
            conds += '["wheelchair"~"^(yes|limited)$"]'
        if filters.dog_friendly:
            conds += '["dog"~"^(yes|leashed)$"]'
        for diet in filters.diets:
            conds += f'["diet:{diet.replace("-", "_")}"~"^(yes|only)$"]'
        if filters.cuisine and cat.key == "restaurant":
            conds += f'["cuisine"~"{CUISINES.get(filters.cuisine, filters.cuisine)}",i]'
        union_parts = []
        for key, values in cat.osm.items():
            regex_val = "|".join(values)
            union_parts.append(
                f'nwr(around:{radius_m},{lat},{lon})["{key}"~"^({regex_val})$"]{conds};'
            )
        if not cat.osm:
            # Custom keyword: find places whose name contains the word.
            word = re.sub(r'[^a-z0-9 ]', "", cat.google.lower())[:40]
            union_parts.append(f'nwr(around:{radius_m},{lat},{lon})["name"~"{word}",i]{conds};')
        union_body = "\n  ".join(union_parts)
        overpass_query = f"""
        [out:json][timeout:10];
        (
          {union_body}
        );
        out center 400;
        """
        # The server lists places in the order they were added to the map, not by distance. With a short list (30
        # until 3.6.0) the nearest ones could be missing in a busy street.
        # Several public Overpass servers: if one is down, busy, or refuses the
        # connection (e.g. old SSL on macOS's built-in Python), try the next.
        # Public servers are often overloaded (502/504): wait at most a few seconds on
        # each, remember which ones just failed, and try healthy ones first.
        data: Any = None
        errors: list[str] = []
        now = time.time()
        healthy = [u for u in OVERPASS_URLS if self._overpass_down_until.get(u, 0) <= now]
        resting = [u for u in OVERPASS_URLS if u not in healthy]

        async def ask(url: str) -> Any:
            try:
                resp = await self._client.post(
                    url, data={"data": overpass_query}, timeout=OVERPASS_SERVER_TIMEOUT
                )
                resp.raise_for_status()
                got = resp.json()
                self._overpass_down_until.pop(url, None)
                return got
            except Exception as exc:
                self._overpass_down_until[url] = time.time() + OVERPASS_SERVER_COOLDOWN
                host = url.split("/")[2]
                errors.append(f"{host}: {type(exc).__name__}{(' ' + str(exc)[:60]) if str(exc) else ''}")
                return None

        # A server that hangs must not hold up the answer: after OVERPASS_HEAD_START seconds the next one is
        # asked as well, and the first good answer wins.
        waiting = healthy + resting
        running: set[asyncio.Task] = set()
        try:
            while data is None and (waiting or running):
                if waiting:
                    running.add(asyncio.create_task(ask(waiting.pop(0))))
                done, running = await asyncio.wait(
                    running, timeout=OVERPASS_HEAD_START if waiting else None, return_when=asyncio.FIRST_COMPLETED
                )
                for task in done:
                    data = task.result() if data is None else data
        finally:
            for task in running:
                task.cancel()
        if data is None:
            logger.warning("All OpenStreetMap place servers failed (%s); asking Photon", "; ".join(errors))
            data = await self._photon_nearby(lat, lon, cat, radius_m, filters)
            if data is None:
                raise RuntimeError("All OpenStreetMap place servers failed (" + "; ".join(errors) + ")")

        places: list[NearbyPlace] = []
        seen_names: set[str] = set()
        for el in data.get("elements", []):
            tags: dict[str, Any] = el.get("tags", {})
            if "lat" in el and "lon" in el:
                p_lat, p_lon = float(el["lat"]), float(el["lon"])
            elif "center" in el:
                p_lat, p_lon = float(el["center"]["lat"]), float(el["center"]["lon"])
            else:
                continue
            # Restrooms, parking, bike docks... are often unnamed: label them by type.
            real_name = tags.get("name:en") or tags.get("name")
            name = real_name or tags.get("operator") or cat.label
            dedupe = real_name.lower() if real_name else f"{name.lower()}|{p_lat:.4f},{p_lon:.4f}"
            if dedupe in seen_names:
                continue
            seen_names.add(dedupe)

            dist_m = haversine_meters(lat, lon, p_lat, p_lon)
            street = tags.get("addr:street", "")
            housenumber = tags.get("addr:housenumber", "")
            address = f"{housenumber} {street}".strip() or tags.get("addr:full", "Nearby")
            subcat = (
                tags.get("cuisine")
                or tags.get("amenity")
                or tags.get("tourism")
                or tags.get("shop")
                or category
            )

            places.append(
                NearbyPlace(
                    name=name,
                    category=str(subcat).replace("_", " ").title(),
                    distance_meters=dist_m,
                    distance_miles=meters_to_miles(dist_m),
                    walk_minutes=estimate_walk_minutes(dist_m),
                    address=address,
                    rating=None,
                    user_ratings_total=None,
                    open_now=None,
                    maps_url=build_google_maps_url(name, p_lat, p_lon),
                    latitude=p_lat,
                    longitude=p_lon,
                    wheelchair=(
                        True if tags.get("wheelchair") in ("yes", "limited")
                        else False if tags.get("wheelchair") == "no" else None
                    ),
                    hours=tags.get("opening_hours"),
                    emergency_room={"yes": True, "no": False}.get(tags.get("emergency", "")),
                )
            )

        places.sort(key=lambda p: p.distance_meters)
        result = places[:limit]
        if len(self._nearby_cache) > 300:
            self._nearby_cache.clear()
        self._nearby_cache[cache_key] = (time.time(), result)
        return result

    async def _photon_nearby(self, lat: float, lon: float, cat: Any, radius_m: int,
                             filters: SearchFilters) -> Any:
        """The same OpenStreetMap places from another free service, in Overpass's shape. It knows names, kinds and
        addresses but no hours, diets or wheelchair tags, so a filtered search is not answered from here."""
        if not cat.osm or filters.wheelchair or filters.dog_friendly or filters.diets or filters.cuisine or filters.open_now:
            return None
        params: list[tuple[str, Any]] = [("lat", lat), ("lon", lon), ("limit", 30), ("radius", max(0.2, radius_m / 1000))]
        params += [("osm_tag", f"{key}:{value}") for key, values in cat.osm.items() for value in values]
        try:
            resp = await self._client.get(PHOTON_REVERSE_URL, params=params, timeout=OVERPASS_SERVER_TIMEOUT)
            resp.raise_for_status()
            elements = []
            for spot in resp.json().get("features", []):
                p = spot["properties"]
                if not p.get("name") and not cat.unnamed_ok:
                    continue
                elements.append({"lon": spot["geometry"]["coordinates"][0], "lat": spot["geometry"]["coordinates"][1],
                                 "tags": {k: v for k, v in {
                                     "name": p.get("name"), p.get("osm_key") or "kind": p.get("osm_value"),
                                     "addr:housenumber": p.get("housenumber"), "addr:street": p.get("street")}.items() if v}})
            return {"elements": elements}
        except Exception as exc:
            logger.warning("Photon place search failed too (%s)", type(exc).__name__)
            return None

    @staticmethod
    def _map_category_to_osm_tags(cat: str) -> dict[str, list[str]]:
        """OpenStreetMap tags for a category (kept for older callers)."""
        c = match_category(cat) or BY_KEY["restaurant"]
        return {k: list(v) for k, v in c.osm.items()}
