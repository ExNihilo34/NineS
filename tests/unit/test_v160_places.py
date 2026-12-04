"""NineS 1.6.0: finding a place the traveler is NOT in, and what the model is told about it.

"Any good spots in Wedding?" from a hotel in Mitte; "what's Tokyo like?"; "what did I do in Munich?".
`LocationService.geocode_detail` finds the place and says what kind of place it is; `PlaceResolver`
turns that into a `PlaceFocus` with a fitting search radius; `search_places` and the *_block functions
build what `ask()` sends to the model. No network: the map is played by fakes."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from services import places as places_module
from services.categories import SearchFilters
from services.location import GeoDetail, GeoPlace, LocationService, NearbyPlace, google_scope
from services.places import (
    PlaceFocus,
    PlaceResolver,
    describe_distance,
    distances_from_phone,
    focus_block,
    history_block,
    phone_is_inside,
    places_block,
    public_block,
    scope_radius,
    search_places,
)

MITTE = (52.5200, 13.4050)            # where the phone is
WEDDING = (52.5496, 13.3551)          # about 4.7 km north-west of it
SEATTLE = (47.6062, -122.3321)


def run(coro):
    return asyncio.run(coro)


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.text = ""

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeHttp:
    """Plays httpx.AsyncClient: answers by URL, and remembers what was asked."""

    def __init__(self, geocode=None, places=None, nominatim=None):
        self.geocode, self.places, self.nominatim = geocode, places, nominatim
        self.calls: list[tuple[str, dict]] = []

    async def get(self, url, params=None, **_kw):
        self.calls.append((url, dict(params or {})))
        if "maps.googleapis.com/maps/api/geocode" in url:
            return FakeResponse(self.geocode if self.geocode is not None else {"status": "ZERO_RESULTS", "results": []})
        if "nominatim" in url:
            return FakeResponse(self.nominatim if self.nominatim is not None else [])
        raise AssertionError(f"unexpected GET {url}")

    async def post(self, url, headers=None, json=None, **_kw):
        self.calls.append((url, dict(json or {})))
        if "places:searchText" in url:
            return FakeResponse(self.places if self.places is not None else {"places": []})
        raise AssertionError(f"unexpected POST {url}")

    async def aclose(self):
        pass


def service(http: FakeHttp, key: str | None = "test-key-not-real") -> LocationService:
    made = LocationService(key)
    run(made._client.aclose())
    made._client = http
    made.NOMINATIM_MIN_INTERVAL = 0.0
    return made


def comp(name, short, *types):
    return {"long_name": name, "short_name": short, "types": list(types)}


def google_hit(lat, lon, types, comps, formatted, box=None, partial=False):
    geometry = {"location": {"lat": lat, "lng": lon}}
    if box:
        geometry["viewport"] = {"southwest": {"lat": box[0], "lng": box[1]}, "northeast": {"lat": box[2], "lng": box[3]}}
    hit = {"geometry": geometry, "types": list(types), "address_components": comps, "formatted_address": formatted}
    if partial:
        hit["partial_match"] = True
    return {"status": "OK", "results": [hit]}


WEDDING_HIT = google_hit(
    *WEDDING, ["political", "sublocality", "sublocality_level_1"],
    [comp("Wedding", "Wedding", "political", "sublocality", "sublocality_level_1"),
     comp("Berlin", "Berlin", "locality", "political"),
     comp("Berlin", "BE", "administrative_area_level_1", "political"),
     comp("Germany", "DE", "country", "political")],
    "Wedding, Berlin, Germany", box=(52.535, 13.32, 52.565, 13.39))
MUNICH_HIT = google_hit(
    48.1351, 11.5820, ["locality", "political"],
    [comp("Munich", "Munich", "locality", "political"),
     comp("Bavaria", "BY", "administrative_area_level_1", "political"),
     comp("Germany", "DE", "country", "political")],
    "Munich, Germany", box=(48.06, 11.36, 48.25, 11.72))
TOKYO_HIT = google_hit(
    35.6764, 139.6500, ["administrative_area_level_1", "political"],
    [comp("Tokyo", "Tokyo", "administrative_area_level_1", "political"), comp("Japan", "JP", "country", "political")],
    "Tokyo, Japan", box=(35.5, 138.9, 35.9, 139.9))
ICELAND_HIT = google_hit(
    64.9631, -19.0208, ["country", "political"], [comp("Iceland", "IS", "country", "political")], "Iceland",
    box=(63.2, -24.6, 66.6, -13.4))


# ----------------------------------------------------------------------------------------------------
# What kind of place is it?
# ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("types, scope", [
    (["country", "political"], "country"),
    (["administrative_area_level_1", "political"], "region"),
    (["locality", "political"], "city"),
    (["postal_town"], "city"),
    (["sublocality", "sublocality_level_1", "political"], "neighborhood"),
    (["neighborhood", "political"], "neighborhood"),
    (["bar", "restaurant", "point_of_interest", "establishment"], "spot"),
    (["street_address"], "spot"),
    ([], "spot"),
])
def test_google_types_say_how_big_a_place_is(types, scope):
    assert google_scope(types) == scope


def test_a_neighborhood_is_found_with_its_city_and_size():
    http = FakeHttp(geocode=WEDDING_HIT)
    detail = run(service(http).geocode_detail("wedding", near=MITTE))
    assert (detail.name, detail.scope, detail.partial) == ("Wedding", "neighborhood", False)
    assert (detail.place.neighborhood, detail.place.city, detail.place.country_code) == ("Wedding", "Berlin", "DE")
    assert 1500 < detail.viewport_radius_m < 4000
    url, params = http.calls[0]
    assert "geocode" in url and params["address"] == "wedding"
    south, rest = params["bounds"].split("|")[0], params["bounds"].split("|")[1]
    assert south.startswith("52.02") and rest.startswith("53.02")          # a soft preference around the phone
    assert len(http.calls) == 1                                           # a full match needs no second lookup


def test_without_a_phone_fix_no_bounds_are_sent():
    http = FakeHttp(geocode=MUNICH_HIT)
    for near in (None, (0.0, 0.0)):
        detail = run(service(http).geocode_detail("Munich", near=near))
        assert detail.scope == "city" and detail.place.city == "Munich" and detail.place.neighborhood == ""
    assert all("bounds" not in params for _url, params in http.calls)


def test_a_region_and_a_country_carry_no_city():
    tokyo = run(service(FakeHttp(geocode=TOKYO_HIT)).geocode_detail("Tokyo"))
    assert (tokyo.scope, tokyo.name, tokyo.place.city, tokyo.place.region) == ("region", "Tokyo", "", "Tokyo")
    iceland = run(service(FakeHttp(geocode=ICELAND_HIT)).geocode_detail("iceland"))
    assert (iceland.scope, iceland.name, iceland.place.country_code, iceland.place.city) == ("country", "Iceland", "IS", "")


def test_a_bar_is_not_an_address_so_the_places_search_names_it():
    """Google's geocoder only matches part of "hofbräuhaus munich" (the city); the places search knows the bar."""
    partial_city = google_hit(48.1351, 11.5820, ["locality", "political"],
                              MUNICH_HIT["results"][0]["address_components"], "Munich, Germany", partial=True)
    bar = {"places": [{
        "id": "abc", "displayName": {"text": "Hofbräuhaus München"},
        "formattedAddress": "Platzl 9, 80331 München, Germany",
        "location": {"latitude": 48.1376, "longitude": 11.5799},
        "types": ["bar", "restaurant", "point_of_interest", "establishment"],
        "addressComponents": [
            {"longText": "Altstadt-Lehel", "shortText": "Altstadt-Lehel", "types": ["sublocality_level_1", "sublocality"]},
            {"longText": "Munich", "shortText": "Munich", "types": ["locality", "political"]},
            {"longText": "Germany", "shortText": "DE", "types": ["country", "political"]}],
    }]}
    http = FakeHttp(geocode=partial_city, places=bar)
    detail = run(service(http).geocode_detail("hofbräuhaus munich", near=SEATTLE))
    assert (detail.name, detail.scope) == ("Hofbräuhaus München", "spot")
    assert (detail.place.neighborhood, detail.place.city, detail.place.country_code) == ("Altstadt-Lehel", "Munich", "DE")
    _url, payload = http.calls[1]
    assert payload["textQuery"] == "hofbräuhaus munich" and payload["maxResultCount"] == 1
    assert payload["locationBias"]["circle"]["radius"] <= 50000.0


def test_the_closest_match_is_used_and_marked_when_nothing_else_is_found():
    partial_city = google_hit(48.1351, 11.5820, ["locality", "political"],
                              MUNICH_HIT["results"][0]["address_components"], "Munich, Germany", partial=True)
    detail = run(service(FakeHttp(geocode=partial_city)).geocode_detail("zzyzx quarter munich"))
    assert detail.partial is True and detail.scope == "city"


def test_coordinates_are_a_spot():
    made = service(FakeHttp(), key=None)

    async def reverse(lat, lon):
        return GeoPlace(lat, lon, "Altstadt", "Munich", "Bavaria", "Germany", "DE", "Marienplatz 1, Munich")

    made.reverse_geocode = reverse
    detail = run(made.geocode_detail("48.137, 11.575"))
    assert (detail.scope, detail.name, detail.place.latitude) == ("spot", "Altstadt", 48.137)


def test_without_google_openstreetmap_answers_with_the_same_shape():
    osm = [{"lat": "52.5496", "lon": "13.3551", "name": "Wedding", "addresstype": "suburb",
            "display_name": "Wedding, Mitte, Berlin, Germany", "boundingbox": ["52.535", "52.565", "13.32", "13.39"],
            "address": {"suburb": "Wedding", "city": "Berlin", "state": "Berlin", "country": "Germany", "country_code": "de"}}]
    detail = run(service(FakeHttp(nominatim=osm), key=None).geocode_detail("Wedding"))
    assert (detail.name, detail.scope, detail.place.city, detail.place.country_code) == ("Wedding", "neighborhood", "Berlin", "DE")
    assert 1500 < detail.viewport_radius_m < 4000
    country = [{"lat": "64.96", "lon": "-19.02", "name": "Iceland", "addresstype": "country", "display_name": "Iceland",
                "address": {"country": "Iceland", "country_code": "is"}}]
    assert run(service(FakeHttp(nominatim=country), key=None).geocode_detail("Iceland")).scope == "country"


def test_a_place_nobody_knows_is_none_and_never_raises():
    assert run(service(FakeHttp(), key=None).geocode_detail("qqqqzzzz")) is None
    assert run(service(FakeHttp()).geocode_detail("qqqqzzzz")) is None
    assert run(service(FakeHttp()).geocode_detail("   ")) is None

    class Broken(FakeHttp):
        async def get(self, url, params=None, **_kw):
            raise OSError("network down")

        async def post(self, url, headers=None, json=None, **_kw):
            raise OSError("network down")

    assert run(service(Broken()).geocode_detail("Munich")) is None


def test_a_far_search_keeps_googles_order_and_has_no_openstreetmap_fallback():
    """cutoff=False ("restaurants in Iceland"): results far from the center are kept, in Google's order."""
    found = {"places": [
        {"id": "far", "displayName": {"text": "Reykjavik Fish"}, "formattedAddress": "Reykjavik, Iceland",
         "location": {"latitude": 64.1466, "longitude": -21.9426}, "rating": 4.7, "userRatingCount": 900},
        {"id": "near", "displayName": {"text": "Highland Hut"}, "formattedAddress": "Highlands, Iceland",
         "location": {"latitude": 64.97, "longitude": -19.0}, "rating": 4.1, "userRatingCount": 80},
    ]}
    made = service(FakeHttp(places=found))
    kept = run(made.find_nearby_places(64.9631, -19.0208, category="restaurants in Iceland", radius_m=50000,
                                       limit=5, raw_query=True, cutoff=False))
    assert [p.name for p in kept] == ["Reykjavik Fish", "Highland Hut"]
    cut = run(made.find_nearby_places(64.9631, -19.0208, category="restaurants in Iceland", radius_m=50000,
                                      limit=5, raw_query=True))
    assert [p.name for p in cut] == ["Highland Hut"]                       # the ordinary search drops the far one
    nothing = service(FakeHttp(places={"places": []}))
    assert run(nothing.find_nearby_places(64.9, -19.0, category="restaurants in Iceland", radius_m=50000,
                                          limit=5, raw_query=True, cutoff=False)) == []
    assert all("overpass" not in url for url, _ in nothing._client.calls)


# ----------------------------------------------------------------------------------------------------
# PlaceResolver
# ----------------------------------------------------------------------------------------------------
def detail(name, scope, lat, lon, neighborhood="", city="", region="", country="Germany", cc="DE",
           radius=None, partial=False, formatted=""):
    return GeoDetail(place=GeoPlace(lat, lon, neighborhood, city, region, country, cc, formatted or name),
                     name=name, scope=scope, viewport_radius_m=radius, partial=partial)


class FakeMap:
    def __init__(self, answers):
        self.answers = answers            # query (lowercase) -> GeoDetail | None | Exception
        self.asked: list[tuple[str, tuple | None]] = []
        self.searches: list[dict] = []
        self.results: list[NearbyPlace] = []

    async def geocode_detail(self, query, near=None):
        self.asked.append((query, near))
        answer = self.answers.get(query.lower())
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            return answer(near)
        return answer

    async def find_nearby_places(self, lat, lon, category="restaurant", radius_m=1200, limit=6, filters=None,
                                 raw_query=False, cutoff=True):
        self.searches.append({"lat": lat, "lon": lon, "category": category, "radius_m": radius_m, "limit": limit,
                              "filters": filters, "raw_query": raw_query, "cutoff": cutoff})
        if category == "boom":
            raise RuntimeError("search failed")
        return list(self.results)


def nearby(name, lat, lon, meters=100.0, category="Restaurant", **extra):
    return NearbyPlace(name=name, category=category, distance_meters=meters, distance_miles=meters / 1609.34,
                       walk_minutes=max(1, int(meters / 80)), address=f"{name} street 1", rating=4.5,
                       user_ratings_total=120, open_now=True, maps_url=f"https://maps.example/{name}",
                       latitude=lat, longitude=lon, **extra)


@pytest.mark.parametrize("found, label", [
    (detail("Wedding", "neighborhood", *WEDDING, neighborhood="Wedding", city="Berlin"), "Wedding, Berlin"),
    (detail("Munich", "city", 48.13, 11.58, city="Munich"), "Munich, Germany"),
    (detail("Tokyo", "region", 35.67, 139.65, region="Tokyo", country="Japan", cc="JP"), "Tokyo, Japan"),
    (detail("Bavaria", "region", 48.9, 11.4, region="Bavaria"), "Bavaria, Germany"),
    (detail("Iceland", "country", 64.9, -19.0, country="Iceland", cc="IS"), "Iceland"),
    (detail("Hofbräuhaus München", "spot", 48.1376, 11.5799, neighborhood="Altstadt-Lehel", city="Munich"),
     "Hofbräuhaus München, Munich"),
    (detail("Berlin Zoo", "spot", 52.508, 13.337, city="Berlin"), "Berlin Zoo"),          # no "Berlin Zoo, Berlin"
    (detail("Þingvellir", "spot", 64.25, -21.13, country="Iceland", cc="IS"), "Þingvellir, Iceland"),
    (detail("", "city", 1.0, 1.0, city="Unknown City", country="Unknown Country", cc=""), ""),
])
def test_labels_read_the_way_a_person_would_say_them(found, label):
    assert places_module._label(found) == label or (label == "" and places_module._label(found) in ("", found.place.formatted_address, "that place"))


def test_the_search_radius_fits_the_kind_and_size_of_place():
    assert scope_radius("spot") == 800
    assert scope_radius("neighborhood") == 1500 and scope_radius("neighborhood", 300) == 800
    assert scope_radius("neighborhood", 2200.4) == 2200 and scope_radius("neighborhood", 9000) == 3000
    assert scope_radius("city") == 8000 and scope_radius("city", 1000) == 3000 and scope_radius("city", 40000) == 15000
    assert scope_radius("region", 300000) == 50000 and scope_radius("country") == 50000      # Google's upper limit


def test_resolving_gives_distance_from_the_phone_and_is_remembered_for_a_day(monkeypatch):
    world = FakeMap({"wedding": detail("Wedding", "neighborhood", *WEDDING, neighborhood="Wedding", city="Berlin", radius=2400)})
    resolver = PlaceResolver(world)
    focus = run(resolver.resolve("  Wedding ", near=MITTE))
    assert (focus.label, focus.scope, focus.radius_m, focus.country_code) == ("Wedding, Berlin", "neighborhood", 2400, "DE")
    assert 4000 < focus.distance_m < 5500 and focus.wide is False
    again = run(resolver.resolve("WEDDING", near=(52.5201, 13.4049)))      # same area: no second billed lookup
    assert len(world.asked) == 1 and again.label == "Wedding, Berlin"
    clock = [places_module.time.time() + 25 * 3600]
    monkeypatch.setattr(places_module.time, "time", lambda: clock[0])
    run(resolver.resolve("wedding", near=MITTE))
    assert len(world.asked) == 2                                            # a day later it is looked up again


def test_a_lookup_made_near_the_phone_never_answers_one_made_without_it():
    """#break_room must not learn where the traveler is through which "wedding" the map picked."""
    def pick(near):
        if near:
            return detail("Wedding", "neighborhood", *WEDDING, neighborhood="Wedding", city="Berlin")
        return detail("Wedding Chapel", "spot", 36.1, -115.1, city="Las Vegas", country="United States", cc="US")

    world = FakeMap({"wedding": pick})
    resolver = PlaceResolver(world)
    assert run(resolver.resolve("wedding", near=MITTE)).label == "Wedding, Berlin"
    public = run(resolver.resolve("wedding"))
    assert public.label == "Wedding Chapel, Las Vegas" and public.distance_m is None
    assert world.asked == [("wedding", MITTE), ("wedding", None)]


def test_the_resolver_never_raises_and_follows_a_swapped_service():
    holder = SimpleNamespace(service=None)
    resolver = PlaceResolver(lambda: holder.service)
    assert run(resolver.resolve("Munich")) is None                           # no map service yet
    holder.service = FakeMap({"munich": detail("Munich", "city", 48.13, 11.58, city="Munich"),
                              "boom": RuntimeError("map down"), "nowhere": None})
    assert run(resolver.resolve("Munich")).label == "Munich, Germany"
    assert run(resolver.resolve("boom")) is None and run(resolver.resolve("nowhere")) is None
    assert run(resolver.resolve("")) is None
    assert run(resolver.resolve("Munich", near=(0.0, 0.0))).distance_m is None


def focus_of(scope="neighborhood", distance=4700.0, radius=1500, label="Wedding, Berlin", lat=WEDDING[0],
             lon=WEDDING[1], cc="DE", **extra) -> PlaceFocus:
    return PlaceFocus(query=label, label=label, lat=lat, lon=lon, scope=scope, radius_m=radius, city="Berlin",
                      country="Germany", country_code=cc, distance_m=distance, **extra)


def test_inside_the_place_or_near_it_or_far_from_it():
    assert phone_is_inside(focus_of(distance=300)) and phone_is_inside(focus_of(distance=700))
    assert not phone_is_inside(focus_of(distance=4700)) and not phone_is_inside(focus_of(distance=None))
    assert not phone_is_inside(focus_of(scope="city", radius=8000, distance=100))     # a city is asked about as a whole
    assert distances_from_phone(focus_of(distance=4700)) and not distances_from_phone(focus_of(distance=80_000))
    assert not distances_from_phone(focus_of(scope="country", radius=50000, distance=10_000))
    assert not distances_from_phone(focus_of(distance=None))
    assert describe_distance(None) == "" and "min walk" in describe_distance(1200)
    assert describe_distance(12_000) == "7.5 mi away" and describe_distance(8_143_000) == "5,060 mi away"


# ----------------------------------------------------------------------------------------------------
# Searching there
# ----------------------------------------------------------------------------------------------------
def test_a_neighborhood_is_searched_around_its_center_with_distances_from_a_nearby_phone():
    world = FakeMap({})
    world.results = [nearby("Café Pförtner", 52.5510, 13.3700), nearby("Vagabund", 52.5530, 13.3560)]
    focus = focus_of(distance=4700.0, radius=2400)
    found = run(search_places(world, focus, ["restaurant", "attraction"], limit=6,
                              filters=SearchFilters(open_now=True), phone=MITTE))
    assert [p.name for p in found] == ["Café Pförtner", "Vagabund"]                    # no duplicates across searches
    assert [(s["category"], s["radius_m"], s["raw_query"], s["cutoff"]) for s in world.searches] == [
        ("restaurant", 2400, False, True), ("attraction", 2400, False, True)]
    assert all((s["lat"], s["lon"]) == WEDDING for s in world.searches)
    assert world.searches[0]["filters"] is not world.searches[1]["filters"]            # each search its own copy
    assert world.searches[0]["filters"].open_now is True
    assert all(3000 < p.distance_meters < 6000 for p in found)                         # measured from Mitte now
    assert world.results[0].distance_meters == 100.0                                   # the cached objects are untouched


def test_a_far_place_keeps_distances_from_its_own_center():
    world = FakeMap({})
    world.results = [nearby("Hofbräuhaus", 48.1376, 11.5799, meters=250.0)]
    munich = focus_of(scope="city", radius=8000, distance=8_400_000.0, label="Munich, Germany", lat=48.1351, lon=11.582)
    found = run(search_places(world, munich, ["beer hall"], limit=5, phone=SEATTLE))
    assert found[0].distance_meters == 250.0 and world.searches[0]["limit"] == 5


def test_a_country_is_searched_by_name_and_one_failed_search_does_not_fail_the_rest():
    world = FakeMap({})
    world.results = [nearby("Akureyri Fish", 65.68, -18.09)]
    iceland = focus_of(scope="country", radius=50000, distance=None, label="Iceland", lat=64.96, lon=-19.02, cc="IS")
    found = run(search_places(world, iceland, ["restaurant", "boom"], limit=6))
    assert [p.name for p in found] == ["Akureyri Fish"]
    first = world.searches[0]
    assert first["category"].endswith(" in Iceland") and first["raw_query"] is True and first["cutoff"] is False
    assert run(search_places(world, iceland, [], limit=6))                              # default categories are used


# ----------------------------------------------------------------------------------------------------
# What the model is told
# ----------------------------------------------------------------------------------------------------
def test_the_places_block_says_where_distances_are_measured_from():
    spots = [nearby("Vagabund", 52.553, 13.356, meters=400.0, price_level="$$", wheelchair=True)]
    near_phone = places_block(focus_of(distance=4700.0), spots, SearchFilters(open_now=True))
    assert "VERIFIED PLACES IN / NEAR WEDDING, BERLIN" in near_phone and "from the traveler's phone" in near_phone
    assert "P1/D1: Vagabund (Restaurant), 0.25 mi (~5 min walk) | Rating: 4.5⭐ (120 reviews) | Open Now | Price: $$" in near_phone
    assert "open now" in near_phone
    far = places_block(focus_of(distance=8_400_000.0), spots)
    assert "from the center of Wedding, Berlin, NOT from the traveler" in far
    wide = places_block(focus_of(scope="country", label="Iceland", distance=None), spots)
    assert "no distances are given" in wide and " mi" not in wide.split("\n", 2)[2]
    assert places_block(focus_of(), []) == ""


def test_the_focus_block_tells_time_weather_and_money_only_when_abroad():
    weather = SimpleNamespace(timezone="Europe/Berlin", temp_f=41, temp_c=5, condition="Overcast", precip_probability=20)
    money = SimpleNamespace(currency_code="EUR", usd_to_local_rate=0.92, tipping_norm="Round up 5-10%",
                            payment_norm="Cards widely taken", tap_water="Safe", plug_types="C, F", emergency_number="112")
    forecast = [{"date": "2026-11-27", "condition": "Rain", "high_f": 44, "high_c": 7, "low_f": 37, "low_c": 3, "rain_pct": 70}]
    abroad = focus_block(focus_of(distance=8_100_000.0, partial=True, formatted_address="Wedding, 13353 Berlin, Germany"),
                         weather, money, forecast, phone_country_code="US")
    assert "they are NOT there right now" in abroad and "Wedding, Berlin (a neighborhood / district)" in abroad
    assert "closest one" in abroad and "On the map: Wedding, 13353 Berlin, Germany" in abroad
    assert "5,033 mi away" in abroad and "Local time there:" in abroad
    assert "Weather there now: 41°F (5°C), Overcast, rain chance 20%" in abroad
    assert "Forecast 2026-11-27: Rain, 44°F/7°C high" in abroad
    assert "Currency there: EUR, live rate $1.00 USD = 0.92 EUR" in abroad and "Tipping there: Round up 5-10%" in abroad
    home = focus_block(focus_of(distance=4700.0), weather, money, None, phone_country_code="de")
    assert "Currency there" not in home and "Tipping" not in home                       # same country: nothing new
    bare = focus_block(focus_of(distance=None), None, None, [{"broken": 1}], "")
    assert "unknown (no GPS fix)" in bare and "Weather" not in bare and "Forecast" not in bare


def test_the_history_block_lists_visits_stops_and_notes_or_says_there_are_none():
    t0 = 1_795_000_000.0
    visits = [{"first_ts": t0, "last_ts": t0 + 30 * 3600, "points": 20, "stops": 2}]
    stops = [SimpleNamespace(neighborhood="Altstadt", city="Munich", formatted_address="Platzl 9, Munich",
                             arrived_at=t0 + 3600, duration_minutes=95.4)]
    entries = [SimpleNamespace(title="Hofbräuhaus", body="Great   pretzels\nand a band", created_at=t0 + 7200,
                               rating=5, media_url="https://cdn.example/p.jpg")]
    munich = focus_of(scope="city", label="Munich, Germany", distance=8_400_000.0)
    block = history_block(munich, visits, stops, entries, tz_name="Europe/Berlin")
    assert "OWN HISTORY IN / NEAR MUNICH, GERMANY" in block and "Times are local to that place." in block
    assert "- There: " in block and " to " in block
    assert "- Altstadt, Munich (Platzl 9): arrived " in block and "stayed 95 min" in block
    assert "@ Hofbräuhaus: Great pretzels and a band (rated 5/5) [photo]" in block
    empty = history_block(munich, [], [], [], tz_name="Not/AZone")
    assert "Nothing is on record for Munich, Germany" in empty and "instead of guessing" in empty
    many = history_block(munich, [], stops * 30, [])
    assert "... and 5 earlier stops" in many and "PC's time zone" in many


def test_the_public_block_holds_map_facts_only():
    """For #break_room: nothing about the traveler (distance from the phone, trips, journal) may be in it."""
    focus = focus_of(distance=4700.0, formatted_address="Wedding, Berlin, Germany")
    block = public_block(focus, [nearby("Vagabund", 52.553, 13.356, meters=4321.0, price_level="$$")])
    assert block.startswith("=== PUBLIC MAP DATA NineS LOOKED UP FOR WEDDING, BERLIN ===")
    assert "- Vagabund (Restaurant) ★4.5 $$ | Vagabund street 1 | <https://maps.example/Vagabund>" in block
    for leak in ("mi", "walk", "4321", "4700", "phone", "traveler", "journal", "trip"):
        assert leak not in block.replace("Vagabund", "").replace("maps.example", "")
    assert "No verified places" in public_block(focus, [])
