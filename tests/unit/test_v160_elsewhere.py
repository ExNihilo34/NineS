"""NineS 1.6.0: chat about places the traveler is not in, and about their trips, end to end through ask().

Offline: a stand-in model (it reports token use like the real one, so the chat budget can be checked), a
stand-in map and weather, a real database in a temp folder. The first test is the owner's own question that
1.5.0 answered with places around the hotel: "Any good spots in wedding?" asked from Mitte."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from services import agent as agent_module
from services import llm
from services import trip as trips
from services.agent import TravelCompanionAgent
from services.fleet_budget import FleetBudget
from services.fleet_gate import FLEET_CAP_NOTE, ChatBudget
from services.location import GeoDetail, GeoPlace, NearbyPlace
from services.storage import CompanionStorage
from services.trip import Trip

UID = 4242
MITTE = (52.5200, 13.4050)
WEDDING = (52.5496, 13.3551)
MUNICH = (48.1351, 11.5820)
NOON = datetime(2026, 11, 26, 12, 0, 0)
TODAY = date.today()


def run(coro):
    async def settled():
        result = await coro
        await asyncio.sleep(0.05)       # let background database work finish before the loop closes
        return result
    return asyncio.run(settled())


class Model:
    """Stands in for Claude. generate(json_mode=True) plays the router; chat() the answer."""

    name = "FakeLLM"
    model = "claude-haiku-5-5"

    def __init__(self, routes=None, answer="Try **[Vagabund](P1)**\n🧭 [Directions](D1)"):
        self.routes = list(routes or [])
        self.answer = answer
        self.generate_calls: list[dict] = []
        self.chat_calls: list[dict] = []

    async def generate(self, prompt, **kw):
        self.generate_calls.append({"prompt": prompt, **kw})
        llm._note_usage(self.model, 600, 60)
        if kw.get("json_mode"):
            return json.dumps(self.routes.pop(0) if self.routes else {"intent": "other"})
        return "**Itinerary** body"

    async def chat(self, messages, **kw):
        self.chat_calls.append({"messages": messages, **kw})
        llm._note_usage(self.model, 2000, 300)
        return self.answer

    def prompt(self, index=-1) -> str:
        content = self.chat_calls[index]["messages"][-1]["content"]
        return content if isinstance(content, str) else content[-1]["text"]


def detail(name, scope, lat, lon, neighborhood="", city="", country="Germany", cc="DE", radius=None):
    return GeoDetail(place=GeoPlace(lat, lon, neighborhood, city, "", country, cc, f"{name}, {country}"),
                     name=name, scope=scope, viewport_radius_m=radius)


PLACES = {
    "wedding, berlin, germany": detail("Wedding", "neighborhood", *WEDDING, neighborhood="Wedding", city="Berlin", radius=2400),
    "wedding": detail("Wedding", "neighborhood", *WEDDING, neighborhood="Wedding", city="Berlin", radius=2400),
    "mitte, berlin, germany": detail("Mitte", "neighborhood", 52.5205, 13.4049, neighborhood="Mitte", city="Berlin", radius=2500),
    "munich, germany": detail("Munich", "city", *MUNICH, city="Munich", radius=14000),
    "tokyo, japan": detail("Tokyo", "region", 35.6764, 139.65, country="Japan", cc="JP", radius=60000),
    "shinjuku, tokyo, japan": detail("Shinjuku", "neighborhood", 35.6938, 139.7034, neighborhood="Shinjuku",
                                     city="Tokyo", country="Japan", cc="JP", radius=2500),
}
GEO = {
    "tokyo, japan": GeoPlace(35.6764, 139.65, "", "Tokyo", "Tokyo", "Japan", "JP", "Tokyo, Japan"),
    "rome, italy": GeoPlace(41.9, 12.49, "", "Rome", "Lazio", "Italy", "IT", "Rome, Italy"),
    "florence, italy": GeoPlace(43.77, 11.25, "", "Florence", "Tuscany", "Italy", "IT", "Florence, Italy"),
}


class Map:
    def __init__(self):
        self.lookups: list[tuple[str, tuple | None]] = []
        self.searches: list[dict] = []

    async def geocode_detail(self, query, near=None):
        self.lookups.append((query, near))
        return PLACES.get(query.lower())

    async def geocode(self, query):
        return GEO.get(query.lower())

    async def find_nearby_places(self, lat, lon, category="restaurant", radius_m=1200, limit=6, filters=None,
                                 raw_query=False, cutoff=True):
        self.searches.append({"at": (lat, lon), "category": category, "radius_m": radius_m, "filters": filters})
        name = {"cafe": "Kaffeebar", "attraction": "Old Tower"}.get(category, "Vagabund")
        return [NearbyPlace(name=name, category=category.title(), distance_meters=300.0, distance_miles=0.19,
                            walk_minutes=4, address=f"{name} Str. 1", rating=4.6, user_ratings_total=200,
                            open_now=True, maps_url=f"https://maps.example/{name}", latitude=lat + 0.002,
                            longitude=lon + 0.002, place_id=f"pid-{name}")]


class Weather:
    async def get_local_weather(self, lat, lon):
        zone = "Asia/Tokyo" if lon > 100 else "Europe/Berlin"
        return SimpleNamespace(timezone=zone, temp_f=41, temp_c=5, condition="Overcast", precip_probability=20)

    async def get_country_context(self, cc):
        return SimpleNamespace(currency_code="JPY" if cc == "JP" else "EUR", usd_to_local_rate=151.2 if cc == "JP" else 0.92,
                               tipping_norm="Not expected", payment_norm="Cash is common", tap_water="Safe",
                               plug_types="Type A/B", voltage_info="100 V", emergency_number="110")

    async def get_daily_forecast(self, lat, lon, start, end):
        return [{"date": start.isoformat(), "condition": "Rain", "high_f": 44, "high_c": 7, "low_f": 37, "low_c": 3, "rain_pct": 70}]


@pytest.fixture
def world(tmp_path, monkeypatch):
    """An agent whose phone is in Mitte, Berlin."""
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "data" / "trips.json")
    monkeypatch.setattr(trips, "get_setting", lambda key, default=None: default)
    monkeypatch.setattr(agent_module, "get_setting", lambda key, default=None: default)

    async def build():
        storage = CompanionStorage(tmp_path / "nines.db")
        await storage.init_db()
        return storage

    storage = asyncio.run(build())
    agent = TravelCompanionAgent("", "", storage, location_service=None, weather_currency=None)
    agent._client = Model()
    agent.location_service = Map()                       # swapped in after construction, as the old tests do
    agent.weather_currency = Weather()
    agent.chat_budget = ChatBudget(FleetBudget("NineS", tmp_path / "fleet", now=lambda: NOON))
    state = SimpleNamespace(latitude=MITTE[0], longitude=MITTE[1], neighborhood="Mitte", city="Berlin",
                            region="Berlin", country="Germany", country_code="DE", active_destination="")
    holder = SimpleNamespace(agent=agent, state=state, storage=storage, tmp=tmp_path)

    async def get_user_state(_uid):
        return holder.state

    async def live_context(_uid):
        weather = SimpleNamespace(timezone="Europe/Berlin", temp_f=41, temp_c=5, condition="Overcast",
                                  feels_like_f=38, precip_probability=20) if holder.state else None
        return "=== LIVE CONTEXT ===", holder.state, weather, None

    monkeypatch.setattr(storage, "get_user_state", get_user_state)
    monkeypatch.setattr(agent, "build_live_context_block", live_context)
    monkeypatch.setattr(agent, "_maybe_schedule_auto_evolve", lambda _uid: None)
    monkeypatch.setattr(agent.memory, "_maybe_summarize", lambda _uid: None)
    return holder


def spent(world) -> float:
    return float(world.agent.chat_budget.snapshot().get("spent_usd", world.agent.chat_budget.snapshot().get("spent", 0.0)) or 0.0)


def ask(world, text, routes=None, **kw):
    world.agent._client.routes = list(routes or [])
    return run(world.agent.ask(UID, text, **kw))


# ----------------------------------------------------------------------------------------------------
# A place that is not where the phone is
# ----------------------------------------------------------------------------------------------------
def test_spots_in_wedding_asked_from_mitte_are_searched_in_wedding(world):
    answer = ask(world, "Any good spots in wedding?", [{"intent": "place_question", "place": "Wedding, Berlin, Germany"}])
    model, world_map = world.agent._client, world.agent.location_service
    assert world_map.lookups == [("Wedding, Berlin, Germany", MITTE)]
    assert [s["category"] for s in world_map.searches] == ["restaurant", "attraction"]
    assert all(s["at"] == WEDDING and s["radius_m"] == 2400 for s in world_map.searches)
    prompt = model.prompt()
    assert "THE PLACE THE TRAVELER IS ASKING ABOUT (they are NOT there right now)" in prompt
    assert "Place: Wedding, Berlin (a neighborhood / district)" in prompt and "Weather there now: 41°F" in prompt
    assert "VERIFIED PLACES IN / NEAR WEDDING, BERLIN" in prompt and "measured from the traveler's phone" in prompt
    assert "AROUND USER'S PHONE" not in prompt and "Currency there" not in prompt        # same country as the phone
    assert "asking about Wedding, Berlin, which is NOT where they are now" in prompt
    assert prompt.index("=== LIVE CONTEXT ===") < prompt.index("THE PLACE THE TRAVELER") < prompt.index("VERIFIED PLACES") \
        < prompt.index("=== USER REQUEST ===\nAny good spots in wedding?")
    assert model.chat_calls[0]["search_location"] == {"city": "Berlin", "region": "", "country": "DE"}
    assert "(<https://maps.example/Vagabund>)" in answer and "travelmode=transit" in answer
    assert len(model.generate_calls) == 1 and len(model.chat_calls) == 1
    assert world.agent.trips.fresh_place(UID) == "Wedding, Berlin, Germany"
    assert run(world.agent.memory.last_exchange(UID))[0] == "Any good spots in wedding?"
    assert world.agent.storage is world.storage


def test_the_router_and_the_answer_are_both_counted_in_the_chat_budget(world):
    ask(world, "hello")                                              # the gate stays shut: one model call
    assert world.agent._client.generate_calls == []
    assert world.agent.chat_budget.snapshot()["by_agent"]["NineS"]["calls"] == 1
    ask(world, "Any good spots in wedding?", [{"intent": "place_question", "place": "Wedding, Berlin, Germany"}])
    counted = world.agent.chat_budget.snapshot()
    assert counted["by_agent"]["NineS"]["calls"] == 3                 # + the router and the answer
    assert 0 < counted["spent_usd"] < 0.02


def test_a_short_follow_up_stays_on_the_place_and_an_ordinary_question_lets_go(world):
    ask(world, "Any good spots in wedding?", [{"intent": "place_question", "place": "Wedding, Berlin, Germany"}])
    ask(world, "what about coffee?", [{"intent": "place_question", "place": "Wedding, Berlin, Germany"}])
    world_map = world.agent.location_service
    assert world_map.searches[-1]["category"] == "cafe" and world_map.searches[-1]["at"] == WEDDING
    assert len(world_map.lookups) == 1                                  # remembered: no second billed lookup
    assert "previous answer was about this place" in world.agent._client.generate_calls[-1]["prompt"]
    ask(world, "where is the closest pharmacy")                         # about here: ordinary chat
    assert world_map.searches[-1]["at"] == MITTE and world.agent.trips.fresh_place(UID) is None
    assert "AROUND USER'S PHONE" in world.agent._client.prompt()


def test_what_did_i_do_in_munich_is_answered_from_the_travelers_own_record(world):
    t0 = 1_795_000_000.0
    with sqlite3.connect(world.storage.db_path) as db:
        db.execute("INSERT INTO trip_stops (user_id, latitude, longitude, neighborhood, city, country, country_code, "
                   "formatted_address, arrived_at, last_seen_at, duration_minutes) VALUES (?, ?, ?, 'Altstadt', 'Munich', "
                   "'Germany', 'DE', 'Platzl 9, Munich', ?, ?, 95)", (UID, 48.1376, 11.5799, t0, t0 + 5700))
    run(world.storage.add_journal_entry(UID, "note", "Hofbräuhaus", "Great pretzels", latitude=48.1376, longitude=11.5799,
                                        city="Munich", rating=5, created_at=t0 + 600))
    ask(world, "what did I do in Munich?", [{"intent": "place_question", "place": "Munich, Germany", "past_visit": True}])
    prompt = world.agent._client.prompt()
    assert "THE TRAVELER'S OWN HISTORY IN / NEAR MUNICH, GERMANY" in prompt
    assert "Altstadt, Munich (Platzl 9): arrived" in prompt and "@ Hofbräuhaus: Great pretzels (rated 5/5)" in prompt
    assert "Times are local to that place." in prompt and "their OWN earlier time there" in prompt
    assert "from the center of Munich, Germany, NOT from the traveler" in prompt
    ask(world, "what did I do in Tokyo?", [{"intent": "place_question", "place": "Tokyo, Japan", "past_visit": True}])
    prompt = world.agent._client.prompt()
    assert "Nothing is on record for Tokyo, Japan" in prompt and "Currency there: JPY" in prompt     # another country


def test_known_places_let_a_lowercase_city_through_the_gate(world):
    with sqlite3.connect(world.storage.db_path) as db:
        db.execute("INSERT INTO trip_stops (user_id, latitude, longitude, neighborhood, city, country, country_code, "
                   "formatted_address, arrived_at, last_seen_at, duration_minutes) VALUES (?, 48.13, 11.58, 'Altstadt', "
                   "'Munich', 'Germany', 'DE', '', 1, 2, 30)", (UID,))
    ask(world, "that munich beer hall, what was it called", [{"intent": "place_question", "place": "Munich, Germany", "past_visit": True}])
    assert len(world.agent._client.generate_calls) == 1 and "munich" in world.agent.trips.known_places[UID]
    assert run(world.storage.get_known_place_names(UID)) == ["munich", "altstadt"]


def test_a_place_the_map_does_not_know_is_answered_from_general_knowledge_and_says_so(world):
    ask(world, "what's it like in Zzyzx Quarter?", [{"intent": "place_question", "place": "Zzyzx Quarter, Nowhere"}])
    model = world.agent._client
    assert world.agent.location_service.searches == []                 # nothing searched around the phone either
    assert "'Zzyzx Quarter, Nowhere', which could not be found on the map" in model.prompt()
    assert model.chat_calls[0]["web_search"] is True and model.chat_calls[0]["search_location"] is None


def test_asking_about_the_neighborhood_you_are_standing_in_is_ordinary_chat(world):
    ask(world, "any good restaurants in Mitte?", [{"intent": "place_question", "place": "Mitte, Berlin, Germany"}])
    prompt = world.agent._client.prompt()
    assert "AROUND USER'S PHONE" in prompt and "THE PLACE THE TRAVELER IS ASKING ABOUT" not in prompt
    assert world.agent.location_service.searches[-1]["at"] == MITTE


def test_a_scan_of_another_place_is_the_full_place_report(world):
    """"Do a fresh scan of wedding, top spots" (the owner's words): a report about Wedding, not about the hotel."""
    text = ask(world, "Do a fresh scan of wedding, top spots", [{"intent": "place_question", "place": "Wedding, Berlin, Germany"}])
    model, world_map = world.agent._client, world.agent.location_service
    assert text.startswith("Try **[Vagabund]")
    assert [s["category"] for s in world_map.searches] == ["restaurant", "cafe", "attraction"]
    assert all(s["at"] == WEDDING for s in world_map.searches)
    assert "Write a **Place Report** for Wedding, Berlin" in model.prompt() and model.chat_calls[0]["web_search"] is True
    assert "HOW TO ANSWER" not in model.prompt()
    assert run(world.agent.memory.last_exchange(UID))[0] == "Do a fresh scan of wedding, top spots"


def test_a_journal_digest_for_a_past_place_goes_to_the_digest_builder(world):
    asked = []

    async def digest(uid, focus):
        asked.append((uid, focus.label))
        return "📔 **Munich digest**"

    world.agent.on_place_digest = digest
    text = ask(world, "Can you rebuild my journal digest for the day using the photos and previous munich location data?",
               [{"intent": "place_question", "place": "Munich, Germany", "past_visit": True, "wants_digest": True}])
    assert text == "📔 **Munich digest**" and asked == [(UID, "Munich, Germany")]
    assert world.agent._client.chat_calls == []
    world.agent.on_place_digest = None                                  # no builder wired: answer from the history block
    ask(world, "rebuild my journal digest from the munich data", [{"intent": "place_question", "place": "Munich, Germany", "wants_digest": True}])
    assert "OWN HISTORY IN / NEAR MUNICH" in world.agent._client.prompt()


def test_a_place_can_be_given_outright_and_needs_no_gps_fix(world):
    world.state = SimpleNamespace(latitude=0.0, longitude=0.0, neighborhood="", city="", region="", country="", country_code="")
    text = run(world.agent.ask(UID, "🔎 ramen", include_nearby_category="ramen", place="Shinjuku, Tokyo, Japan"))
    model, world_map = world.agent._client, world.agent.location_service
    assert world_map.lookups == [("Shinjuku, Tokyo, Japan", None)] and model.generate_calls == []
    assert world_map.searches[0]["category"] == "ramen" and world_map.searches[0]["at"] == (35.6938, 139.7034)
    assert "From the traveler's phone: unknown (no GPS fix)" in model.prompt() and "Local time there:" in model.prompt()
    assert "from the center of Shinjuku, Tokyo" in model.prompt() and text
    missing = run(world.agent.ask(UID, "🔎 ramen", include_nearby_category="ramen", place="Atlantis"))
    assert missing.startswith("❌ I couldn't find **Atlantis** on the map") and len(model.chat_calls) == 1


def test_without_a_model_a_place_still_gets_its_verified_spots(world):
    world.agent._client = None
    text = run(world.agent.ask(UID, "🔎 food", include_nearby_category="restaurant", place="Wedding"))
    assert text.startswith("🛰️ About **Wedding, Berlin** (not where you are now):") and "[Vagabund](<https://maps.example/Vagabund>)" in text


def test_a_spent_budget_means_no_router_call_and_a_plain_note(world, monkeypatch):
    monkeypatch.setattr(world.agent.chat_budget, "allow", lambda kind="owner": False)
    text = ask(world, "Any good spots in wedding?", [{"intent": "place_question", "place": "Wedding, Berlin, Germany"}])
    assert world.agent._client.generate_calls == [] and world.agent._client.chat_calls == []
    assert text.startswith(FLEET_CAP_NOTE) and "`/trip list`" in text
    plain = ask(world, "hello")
    assert plain.startswith(FLEET_CAP_NOTE) and "/trip list" not in plain          # unchanged for ordinary chat


def test_a_router_that_blows_up_is_ordinary_chat(world, monkeypatch):
    async def boom(*_a, **_kw):
        raise RuntimeError("router down")

    monkeypatch.setattr(world.agent.trips, "route", boom)
    assert ask(world, "Any good spots in wedding?")
    assert len(world.agent._client.chat_calls) == 1 and "AROUND USER'S PHONE" not in world.agent._client.prompt()


# ----------------------------------------------------------------------------------------------------
# Trips in plain chat
# ----------------------------------------------------------------------------------------------------
def test_mentioning_a_trip_saves_it_with_a_card_and_no_long_model_call(world):
    text = ask(world, "I'm going to Tokyo March 3-10", [{"intent": "plan_trip", "destination": "Tokyo, Japan", "wants_itinerary": False}])
    assert text.startswith("✈️ **Saved: Tokyo, Japan**") and "No day-by-day plan yet" in text
    model = world.agent._client
    assert len(model.generate_calls) == 1 and model.chat_calls == []
    (saved,) = trips.list_trips(UID)
    assert (saved.start_date.month, saved.start_date.day, saved.end_date.day) == (3, 3, 10)
    assert run(world.agent.memory.last_exchange(UID)) == ("I'm going to Tokyo March 3-10", text)
    built = ask(world, "plan it", [{"intent": "revise_itinerary", "trip": saved.id}])
    assert built.startswith("✈️ **Tokyo itinerary") and trips.get_trip(UID).itinerary == built


def test_asking_for_ideas_builds_the_itinerary_right_away(world):
    text = ask(world, "I'll be in Tokyo Mar 3-6, what should I do?", [{"intent": "plan_trip", "destination": "Tokyo, Japan", "wants_itinerary": True}])
    assert text.startswith("✈️ **Tokyo itinerary") and trips.builds_today() == 1


def test_trips_are_listed_and_noted_without_the_chat_model(world):
    saved = trips.save_trip(UID, Trip("Tokyo, Japan", "Tokyo", "Japan", "JP", 35.67, 139.65,
                                      start=(TODAY + timedelta(days=40)).isoformat(), end=(TODAY + timedelta(days=47)).isoformat()))
    listing = ask(world, "what trips do I have coming up?", [{"intent": "list_trips"}])
    assert listing.startswith("🧳 **Your trips**") and "Tokyo, Japan" in listing and "in 40 days" in listing
    note = ask(world, "add to my Tokyo trip: book teamLab", [{"intent": "trip_note", "trip": saved.id, "note": "book teamLab"}])
    assert note == "📝 Added to **Tokyo, Japan**: book teamLab" and trips.get_trip(UID).notes == ["book teamLab"]
    assert world.agent._client.chat_calls == []
    ask(world, "add a note to my trip", [{"intent": "trip_note", "note": None}])      # nothing to note: ordinary chat
    assert len(world.agent._client.chat_calls) == 1


def test_a_question_about_a_named_trip_gets_that_trips_plan(world):
    trips.save_trip(UID, Trip("Tokyo, Japan", "Tokyo", "Japan", "JP", 35.67, 139.65, itinerary="tokyo-marker plan",
                              start=(TODAY + timedelta(days=40)).isoformat(), end=(TODAY + timedelta(days=47)).isoformat()))
    trips.save_trip(UID, Trip("Rome, Italy", "Rome", "Italy", "IT", 41.9, 12.49, itinerary="rome-marker plan",
                              start=(TODAY + timedelta(days=90)).isoformat(), end=(TODAY + timedelta(days=95)).isoformat()))
    tokyo = trips.find_trip(UID, "tokyo")
    ask(world, "what's on my Tokyo itinerary?", [{"intent": "trip_question", "trip": tokyo.id}])
    prompt = world.agent._client.prompt()
    assert "tokyo-marker" in prompt and "rome-marker" not in prompt and "(in 40 days)" in prompt
    assert world.agent.location_service.searches == []


def test_two_stops_become_two_trips(world):
    legs = [{"destination": "Rome, Italy", "start_date": "2027-03-03", "end_date": "2027-03-06"},
            {"destination": "Florence, Italy", "start_date": "2027-03-06", "end_date": "2027-03-09"},
            {"destination": "Atlantis", "start_date": None, "end_date": None}]
    text = ask(world, "Rome Mar 3-6 then Florence Mar 6-9 then Atlantis", [{"intent": "plan_trip", "destination": "Rome, Italy", "legs": legs}])
    assert text.startswith("🧳 Saved 2 stops:") and "Rome, Italy" in text and "Florence, Italy" in text
    assert "couldn't save: Atlantis" in text and "/trip list" in text
    assert {t.city for t in trips.list_trips(UID)} == {"Rome", "Florence"} and world.agent._client.chat_calls == []


def test_a_saved_trip_to_the_place_being_asked_about_is_mentioned(world):
    trips.save_trip(UID, Trip("Tokyo, Japan", "Tokyo", "Japan", "JP", 35.6764, 139.65, notes=["book teamLab"],
                              start=(TODAY + timedelta(days=40)).isoformat(), end=(TODAY + timedelta(days=47)).isoformat()))
    ask(world, "best ramen in Shinjuku?", [{"intent": "place_question", "place": "Shinjuku, Tokyo, Japan"}])
    prompt = world.agent._client.prompt()
    assert "(The traveler has a saved trip to this place.)" in prompt and "book teamLab" in prompt
    search = world.agent.location_service.searches[0]
    assert search["at"] == (35.6938, 139.7034) and "ramen" in (search["category"], search["filters"].cuisine)


def test_the_trip_being_travelled_is_found_even_when_another_trip_is_in_focus(world):
    trips.save_trip(UID, Trip("Berlin, Germany", "Berlin", "Germany", "DE", 52.52, 13.405, itinerary="berlin-marker",
                              start=(TODAY - timedelta(days=1)).isoformat(), end=(TODAY + timedelta(days=3)).isoformat()))
    trips.save_trip(UID, Trip("Tokyo, Japan", "Tokyo", "Japan", "JP", 35.67, 139.65, itinerary="tokyo-marker",
                              start=(TODAY + timedelta(days=40)).isoformat(), end=(TODAY + timedelta(days=47)).isoformat()))
    assert trips.get_trip(UID).city == "Tokyo"                          # the one last saved is the focus
    ask(world, "hello")
    prompt = world.agent._client.prompt()
    assert "=== SAVED TRIP ===" in prompt and "Berlin, Germany" in prompt and "ON this trip now" in prompt
    assert "tokyo-marker" not in prompt


def test_a_trip_months_away_does_not_count_as_being_on_it(world):
    trips.save_trip(UID, Trip("Berlin, Germany", "Berlin", "Germany", "DE", 52.52, 13.405, itinerary="berlin-marker",
                              start=(TODAY + timedelta(days=90)).isoformat(), end=(TODAY + timedelta(days=95)).isoformat()))
    ask(world, "hello")
    assert "=== SAVED TRIP ===" not in world.agent._client.prompt()


# ----------------------------------------------------------------------------------------------------
# Prompts NineS writes itself are never read as trip talk
# ----------------------------------------------------------------------------------------------------
def test_prep_and_phrase_prompts_do_not_go_through_the_router(world, monkeypatch):
    async def no_audio(*_a, **_kw):
        return None

    monkeypatch.setattr(agent_module, "synthesize_pronunciation_mp3", no_audio)
    world.agent._client.answer = "PRIMARY_LOCAL_PHRASE: Danke\nThe card"
    reply, _audio, _lang = run(world.agent.generate_phrase_with_audio(UID, "ordering on my trip to Tokyo"))
    assert reply == "The card"
    run(world.agent.generate_pre_trip_briefing(UID, "Tokyo, Japan", "2027-03-03", None))
    model = world.agent._client
    assert model.generate_calls == [] and len(model.chat_calls) == 2 and trips.list_trips(UID) == []


# ----------------------------------------------------------------------------------------------------
# The shared #break_room channel: map facts only
# ----------------------------------------------------------------------------------------------------
def test_the_public_lookup_knows_nothing_about_the_traveler(world):
    trips.save_trip(UID, Trip("Tokyo, Japan", "Tokyo", "Japan", "JP", 35.67, 139.65, notes=["secret-note"]))
    ask(world, "Any good spots in wedding?", [{"intent": "place_question", "place": "Wedding, Berlin, Germany"}])
    world.agent._client.routes = [{"place": "Wedding", "category": "bar"}]
    block = run(world.agent.public_place_context("NineS, any good bars in Wedding?"))
    model, world_map = world.agent._client, world.agent.location_service
    assert block.startswith("=== PUBLIC MAP DATA NineS LOOKED UP FOR WEDDING, BERLIN ===") and "Vagabund" in block
    asked = model.generate_calls[-1]["prompt"]
    for private in ("Mitte", "52.52", "secret-note", "Tokyo", "spots in wedding"):
        assert private not in asked and private not in block
    assert world_map.lookups[-1] == ("Wedding", None)                   # never biased by where the phone is
    assert world_map.searches[-1]["category"] == "bar"
    for leak in (" mi", "walk", "away", "phone"):
        assert leak not in block


def test_the_public_lookup_is_silent_when_there_is_no_place_or_anything_fails(world, monkeypatch):
    calls = len(world.agent._client.generate_calls)
    assert run(world.agent.public_place_context("NineS, how are you today?")) == ""
    assert len(world.agent._client.generate_calls) == calls              # no model call for a message without a place
    world.agent._client.routes = [{"place": None}]
    assert run(world.agent.public_place_context("anything fun in Wedding?")) == ""
    world.agent._client.routes = [{"place": "Atlantis"}]
    assert run(world.agent.public_place_context("anything fun in Atlantis?")) == ""

    async def boom(*_a, **_kw):
        raise RuntimeError("model down")

    monkeypatch.setattr(world.agent._client, "generate", boom)
    assert run(world.agent.public_place_context("anything fun in Wedding?")) == ""
    monkeypatch.setattr(world.agent.chat_budget, "allow", lambda kind="owner": False)
    assert run(world.agent.public_place_context("anything fun in Wedding?")) == ""
