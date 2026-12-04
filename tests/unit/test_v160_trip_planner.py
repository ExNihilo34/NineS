"""NineS 1.6.0: the trip planner's brain (services/trip.py): which messages get a second look, what the
router makes of them, how a request finds its saved trip, and the no-model texts (card, overview, heads-up).

The owner's own sentences that 1.5.0 answered wrongly are rows of the gate table:
"Any good spots in wedding?", "Do a fresh scan of wedding, top spots", "Can you rebuild my journal digest for
the day using the photos and previous munich location data?"."""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from services import trip as trips
from services.location import GeoPlace, NearbyPlace
from services.trip import RouteDecision, Trip, TripPlanner, place_signal, trip_card, trip_heads_up, heads_up_due

UID = 4242
TODAY = date.today()


def run(coro):
    return asyncio.run(coro)


def day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    path = tmp_path / "data" / "trips.json"
    monkeypatch.setattr(trips, "TRIPS_FILE", path)
    monkeypatch.setattr(trips, "get_setting", lambda key, default=None: default)
    return path


def make(city="Berlin", country="Germany", cc="DE", start=None, end=None, lat=52.52, lon=13.405, **more) -> Trip:
    return Trip(destination=f"{city}, {country}", city=city, country=country, country_code=cc, lat=lat, lon=lon,
                start=start.isoformat() if start else None, end=end.isoformat() if end else None, **more)


GEO = {
    "tokyo, japan": GeoPlace(35.6764, 139.65, "", "Tokyo", "Tokyo", "Japan", "JP", "Tokyo, Japan"),
    "tokyo": GeoPlace(35.6764, 139.65, "", "Tokyo", "Tokyo", "Japan", "JP", "Tokyo, Japan"),
    "rome, italy": GeoPlace(41.9, 12.49, "", "Rome", "Lazio", "Italy", "IT", "Rome, Italy"),
    "florence, italy": GeoPlace(43.77, 11.25, "", "Florence", "Tuscany", "Italy", "IT", "Florence, Italy"),
    "berlin, germany": GeoPlace(52.52, 13.405, "", "Berlin", "Berlin", "Germany", "DE", "Berlin, Germany"),
}


class FakeModel:
    name = "Fake"

    def __init__(self, answers=None, itinerary="**Day plan**\nMorning: [Senso-ji](P1) · [🧭](D1)"):
        self.answers = list(answers or [])       # JSON replies for the router, in order
        self.itinerary = itinerary
        self.calls: list[dict] = []

    async def generate(self, prompt, **kw):
        self.calls.append({"prompt": prompt, **kw})
        if kw.get("json_mode"):
            answer = self.answers.pop(0) if self.answers else {"intent": "other"}
            if isinstance(answer, Exception):
                raise answer
            return answer if isinstance(answer, str) else json.dumps(answer)
        return self.itinerary


class FakeMap:
    def __init__(self):
        self.geocoded: list[str] = []
        self.searches: list[str] = []

    async def geocode(self, query):
        self.geocoded.append(query)
        return GEO.get(query.lower())

    async def find_nearby_places(self, lat, lon, category="", radius_m=0, limit=5, raw_query=False, **_kw):
        self.searches.append(category)
        return [NearbyPlace(name=f"Spot for {category}", category="Sight", distance_meters=10.0, distance_miles=0.01,
                            walk_minutes=1, address="1 Main St", rating=4.6, user_ratings_total=10, open_now=None,
                            maps_url="https://maps.example/spot", latitude=lat, longitude=lon)]


class FakeWeather:
    def __init__(self):
        self.forecast_calls = 0

    async def get_country_context(self, cc):
        return SimpleNamespace(currency_code={"JP": "JPY", "IT": "EUR", "DE": "EUR"}.get(cc, "USD"),
                               usd_to_local_rate=151.2 if cc == "JP" else 0.92, tipping_norm="Not expected",
                               payment_norm="Cash is common", plug_types="Type A/B, 100 V", emergency_number="110 / 119")

    async def get_daily_forecast(self, lat, lon, start, end):
        self.forecast_calls += 1
        if start > TODAY + timedelta(days=15):
            return None
        return [{"date": start.isoformat(), "condition": "Showers", "high_f": 52, "high_c": 11, "low_f": 44,
                 "low_c": 7, "rain_pct": 60}]


def planner(answers=None, state=None, **model_kw) -> TripPlanner:
    async def get_user_state(_uid):
        return state

    async def get_strategy_profile(_uid):
        return SimpleNamespace(learned_preferences=[])

    agent = SimpleNamespace(
        _client=FakeModel(answers, **model_kw), location_service=FakeMap(), weather_currency=FakeWeather(),
        storage=SimpleNamespace(get_user_state=get_user_state, get_strategy_profile=get_strategy_profile),
        system_prompt=lambda: "system")
    return TripPlanner(agent)


# ----------------------------------------------------------------------------------------------------
# The gate
# ----------------------------------------------------------------------------------------------------
GATE_TRUE = [
    # the owner's own sentences (2026-11), standalone
    "Any good spots in wedding?",
    "Do a fresh scan of wedding, top spots",
    "Can you rebuild my journal digest for the day using the photos and previous munich location data?",
    # trips in plain words
    "what trips do I have coming up?", "show my trips", "any upcoming trips?",
    "I'm going to Tokyo March 3-10", "plan a trip to Lisbon", "I'll be in Berlin 11/13-11/19, what should I do?",
    "add to my Tokyo trip: book teamLab", "what's my itinerary for Rome",
    # a place away from the phone
    "coffee in Ballard", "is there good ramen near Shinjuku station?", "What's Shibuya like?",
    "Is Kreuzberg safe at night?", "tell me about Reykjavik", "best tacos around Capitol Hill",
    "how's the weather in lisbon", "anything fun around kreuzberg", "what did I do in Munich?",
    "what was that bar in cologne", "when I was in Munich where did I eat", "back in iceland what did we see",
    "my time in Vienna", "last time in Paris where did we stay", "brief me on munich",
    "full report on Kreuzberg", "give me a rundown of the Marais", "journal recap for prague",
    "how far is it to Potsdam", "is the food good in japan", "WHERE TO EAT IN BERLIN",
]
GATE_FALSE = [
    # must stay as before 1.6.0 (existing tests count model calls on these)
    "what's the plan for tomorrow?", "where's dinner tomorrow night", "what are we doing tomorrow morning?",
    "Where should I eat?", "hello", "how late does the U-Bahn run tonight?",
    # here and now
    "coffee near me", "anything open nearby?", "what's good around here", "closest pharmacy",
    "is there a bathroom in this area", "good ramen in the area?", "where can I get cash",
    # small talk and non-places
    "brief me", "show my journal", "top spots for dinner", "report on this neighborhood",
    "how do I say thank you in german", "what's that in dollars", "I'll be there in 10 minutes",
    "see you in the morning", "will it rain in an hour", "what is the tipping rule",
    "in general, is tap water safe?", "thanks!", "can you translate this menu", "how much is 20 euros",
    "what time is it", "in case it rains, what should I do", "I'm in the mood for sushi",
    "remind me about the hotel", "something near the station", "what's around the corner",
]


@pytest.mark.parametrize("message", GATE_TRUE)
def test_the_gate_opens_for_trips_and_for_places_away_from_the_phone(message):
    assert planner().should_check(UID, message) is True


@pytest.mark.parametrize("message", GATE_FALSE)
def test_the_gate_stays_shut_for_ordinary_chat(message):
    assert planner().should_check(UID, message) is False


def test_the_gate_table_is_big_enough():
    assert len(GATE_TRUE) >= 25 and len(GATE_FALSE) >= 25


def test_a_place_the_traveler_has_been_to_is_noticed_without_a_capital_letter():
    p = planner()
    assert p.should_check(UID, "that munich beer hall, what was it called") is False
    p.known_places[UID] = {"munich", "altstadt"}
    assert p.should_check(UID, "that munich beer hall, what was it called") is True
    assert p.should_check(UID, "communicheck this") is False              # whole words only
    trips.save_trip(UID, make("Tokyo", "Japan", "JP", day(40), day(47)))
    assert planner().should_check(UID, "is tokyo expensive") is True       # the city of a saved trip


def test_a_short_follow_up_after_an_answer_about_a_place_is_checked(monkeypatch):
    p = planner()
    assert p.should_check(UID, "what about coffee?") is False
    p.note_place(UID, "Wedding, Berlin, Germany")
    assert p.fresh_place(UID) == "Wedding, Berlin, Germany"
    assert p.should_check(UID, "what about coffee?") is True
    assert p.should_check(UID, "coffee near me") is False                 # here and now: not a follow-up
    assert p.should_check(UID, "and what would you say is the single best thing to order there as a newcomer") is False
    clock = trips.time.time() + trips.STICKY_SECONDS + 5
    monkeypatch.setattr(trips.time, "time", lambda: clock)
    assert p.fresh_place(UID) is None and p.should_check(UID, "what about coffee?") is False
    p.note_place(UID, "Munich, Germany")
    p.forget_place(UID)
    assert p.fresh_place(UID) is None


def test_the_setting_turns_place_lookup_off_but_not_trips(monkeypatch):
    monkeypatch.setattr(trips, "get_setting", lambda key, default=None: False if key == "place_lookup" else default)
    p = planner()
    assert p.should_check(UID, "Any good spots in wedding?") is False
    assert p.should_check(UID, "plan a trip to Lisbon") is True


def test_a_broken_place_check_never_breaks_chat(monkeypatch):
    def boom(*_a, **_kw):
        raise RuntimeError("regex gone wrong")

    monkeypatch.setattr(trips, "place_signal", boom)
    assert planner().should_check(UID, "Any good spots in wedding?") is False


def test_place_signal_is_a_plain_function():
    assert place_signal("any good ramen in Shinjuku?") and not place_signal("any good ramen?")
    assert place_signal("is it nice in bavaria") and not place_signal("")


# ----------------------------------------------------------------------------------------------------
# The router
# ----------------------------------------------------------------------------------------------------
def test_the_router_is_told_where_the_phone_is_and_which_trips_exist():
    trips.save_trip(UID, make("Tokyo", "Japan", "JP", day(40), day(47)))
    trips.save_trip(UID, make("Rome", "Italy", "IT", day(90), day(95)))
    state = SimpleNamespace(latitude=52.52, longitude=13.4, neighborhood="Mitte", city="Berlin", country="Germany")
    p = planner([{"intent": "other"}], state=state)
    p.note_place(UID, "Wedding, Berlin, Germany")
    decision = run(p.route(UID, "what about coffee?", "Here are three spots in Wedding"))
    assert decision.intent == "other"
    prompt = p.agent._client.calls[0]["prompt"]
    assert "phone is in: Mitte, Berlin, Germany" in prompt
    assert "rome-" in prompt and "tokyo-" in prompt and "(the one last talked about)" in prompt
    assert "previous answer was about this place (not where the phone is): Wedding, Berlin, Germany" in prompt
    assert "'what about coffee?'" in prompt and "Here are three spots in Wedding" in prompt
    assert p.agent._client.calls[0]["json_mode"] is True


def test_a_place_question_comes_back_with_the_place():
    p = planner([{"intent": "place_question", "place": "Wedding, Berlin, Germany", "past_visit": False}])
    decision = run(p.route(UID, "Any good spots in wedding?"))
    assert (decision.intent, decision.place, decision.past_visit, decision.wants_digest) == (
        "place_question", "Wedding, Berlin, Germany", False, False)
    assert "unknown (no GPS fix)" in p.agent._client.calls[0]["prompt"] and "No saved trips." in p.agent._client.calls[0]["prompt"]
    past = planner([{"intent": "place_question", "place": "Munich, Germany", "past_visit": True, "wants_digest": True}])
    decision = run(past.route(UID, "rebuild my journal digest using previous munich data"))
    assert decision.past_visit is True and decision.wants_digest is True


def test_a_place_question_without_a_place_or_with_the_setting_off_is_ordinary_chat(monkeypatch):
    assert run(planner([{"intent": "place_question", "place": None}]).route(UID, "spots in wedding?")).intent == "other"
    monkeypatch.setattr(trips, "get_setting", lambda key, default=None: False if key == "place_lookup" else default)
    decision = run(planner([{"intent": "place_question", "place": "Wedding, Berlin"}]).route(UID, "spots in wedding?"))
    assert decision.intent == "other" and decision.place is None


def test_a_new_trip_with_dates_in_the_message_and_whether_a_plan_is_wanted():
    p = planner([{"intent": "plan_trip", "destination": "Tokyo, Japan", "start_date": "2031-01-01",
                  "end_date": "2031-01-02", "interests": "ramen, arcades", "wants_itinerary": False}])
    decision = run(p.route(UID, "I'm going to Tokyo Mar 3-10"))
    assert (decision.intent, decision.destination, decision.interests) == ("plan_trip", "Tokyo, Japan", "ramen, arcades")
    assert (decision.start.month, decision.start.day, decision.end.day) == (3, 3, 10)      # the message wins
    assert decision.wants_itinerary is False
    asked = run(planner([{"intent": "plan_trip", "destination": "Tokyo, Japan"}]).route(
        UID, "what should I do in Tokyo next spring?"))
    assert asked.wants_itinerary is True                                   # the model said nothing: the words decide
    mentioned = run(planner([{"intent": "plan_trip", "destination": "Tokyo, Japan"}]).route(UID, "off to Tokyo soon"))
    assert mentioned.wants_itinerary is False


def test_a_trip_is_named_by_a_real_id_only():
    saved = trips.save_trip(UID, make("Tokyo", "Japan", "JP", day(40), day(47)))
    good = run(planner([{"intent": "trip_note", "trip": saved.id, "note": "book teamLab"}]).route(UID, "note for tokyo"))
    assert (good.intent, good.trip_id, good.note) == ("trip_note", saved.id, "book teamLab")
    by_name = run(planner([{"intent": "trip_question", "trip": "Tokyo"}]).route(UID, "how long until tokyo"))
    assert by_name.trip_id == saved.id
    invented = run(planner([{"intent": "trip_question", "trip": "paris-may-2030"}]).route(UID, "how long until paris"))
    assert invented.intent == "trip_question" and invented.trip_id is None


def test_trip_talk_without_any_saved_trip_becomes_a_new_trip_or_ordinary_chat():
    assert run(planner([{"intent": "revise_itinerary"}]).route(UID, "swap day 2")).intent == "other"
    assert run(planner([{"intent": "trip_note", "note": "x"}]).route(UID, "note it")).intent == "other"
    new = run(planner([{"intent": "trip_question", "destination": "Rome, Italy"}]).route(UID, "my Rome trip?"))
    assert (new.intent, new.destination) == ("plan_trip", "Rome, Italy")


def test_two_stops_are_legs_and_one_is_not():
    two = {"intent": "plan_trip", "destination": "Rome, Italy", "legs": [
        {"destination": "Rome, Italy", "start_date": "2027-03-03", "end_date": "2027-03-06"},
        {"destination": "Florence, Italy", "start_date": "2027-03-06", "end_date": "2027-03-09"},
        {"nonsense": True}, "junk"]}
    decision = run(planner([two]).route(UID, "Rome then Florence"))
    assert [leg["destination"] for leg in decision.legs] == ["Rome, Italy", "Florence, Italy"]
    assert decision.legs[1]["start"] == date(2027, 3, 6) and decision.legs[1]["end"] == date(2027, 3, 9)
    one = {"intent": "plan_trip", "destination": "Rome, Italy", "legs": [{"destination": "Rome, Italy"}]}
    assert run(planner([one]).route(UID, "Rome")).legs == []


@pytest.mark.parametrize("answer", ["not json at all", "[1, 2]", "", RuntimeError("model down"),
                                    {"intent": "launch_rocket"}, {"intent": None, "place": {"a": 1}}])
def test_a_confused_router_means_ordinary_chat(answer):
    decision = run(planner([answer]).route(UID, "Any good spots in wedding?"))
    assert decision.intent == "other" and decision.place is None and decision.legs == []


def test_no_model_no_routing():
    p = planner()
    p.agent._client = None
    assert run(p.route(UID, "plan a trip to Tokyo")).intent == "other"
    assert RouteDecision(intent="trip_question").wants_itinerary is True     # the old one-argument form still works


def test_overlong_dates_are_capped():
    p = planner([{"intent": "plan_trip", "destination": "Tokyo, Japan", "start_date": "2027-03-01", "end_date": "2027-06-30"}])
    decision = run(p.route(UID, "a long stay in Tokyo"))
    assert (decision.end - decision.start).days == trips.MAX_TRIP_DAYS - 1


# ----------------------------------------------------------------------------------------------------
# plan(): which trip a request is about, saving without building, building
# ----------------------------------------------------------------------------------------------------
def test_mentioning_a_trip_saves_it_and_answers_with_a_card_without_a_model_call():
    p = planner()
    text = run(p.plan(UID, "Tokyo, Japan", day(40), day(47), "ramen", "I'm going to Tokyo", build=False))
    assert text.startswith("✈️ **Saved: Tokyo, Japan**") and "in 40 days" in text
    assert "Interests: ramen" in text and "$1 = 151.20 JPY" in text and "No day-by-day plan yet" in text
    assert "about two weeks before you go" in text                         # too far out for a forecast
    assert p.agent._client.calls == [] and p.agent.location_service.searches == []
    (saved,) = trips.list_trips(UID)
    assert saved.city == "Tokyo" and saved.itinerary == "" and trips.get_trip(UID).id == saved.id
    assert len(text) < 900


def test_a_second_trip_does_not_replace_the_first_and_the_same_trip_is_updated():
    p = planner()
    run(p.plan(UID, "Tokyo, Japan", day(40), day(47), None, "tokyo", build=False))
    run(p.plan(UID, "Rome, Italy", day(90), day(95), None, "rome", build=False))
    assert {t.city for t in trips.list_trips(UID)} == {"Tokyo", "Rome"}
    run(p.plan(UID, "tokyo", None, None, "arcades", "more on tokyo", build=False))      # no dates: the saved Tokyo trip
    assert len(trips.list_trips(UID)) == 2 and trips.find_trip(UID, "tokyo").interests == "arcades"
    run(p.plan(UID, "Tokyo, Japan", day(200), day(204), None, "tokyo again", build=False))   # other dates: a new trip
    assert sorted(t.id for t in trips.list_trips(UID) if t.city == "Tokyo") == sorted(
        {t.id for t in trips.list_trips(UID) if t.city == "Tokyo"}) and len(trips.list_trips(UID)) == 3
    assert p.agent.location_service.geocoded == ["Tokyo, Japan", "Rome, Italy", "Tokyo, Japan"]   # the update needed no map


def test_a_trip_that_is_over_is_not_rewritten_by_a_new_plan_for_the_same_city():
    trips.save_trip(UID, make("Berlin", "Germany", "DE", day(-20), day(-14), itinerary="old plan"))
    p = planner()
    run(p.plan(UID, "Berlin, Germany", None, None, None, "berlin again", build=False))
    both = trips.list_trips(UID)
    assert len(both) == 2 and sorted(t.itinerary for t in both) == ["", "old plan"]


def test_building_writes_the_itinerary_keeps_the_previous_one_and_counts_the_build():
    p = planner()
    first = run(p.plan(UID, "Tokyo, Japan", day(10), day(12), "ramen", "plan tokyo"))
    assert first.startswith("✈️ **Tokyo itinerary · ") and "(<https://maps.example/spot>)" in first
    assert trips.builds_today() == 1 and len(p.agent.location_service.searches) == 3    # sights, restaurants, ramen
    call = p.agent._client.calls[0]
    assert call["web_search"] is True and call["long_form"] is True
    assert call["search_location"] == {"city": "Tokyo", "country": "JP"}
    saved = trips.get_trip(UID)
    trips.add_note(UID, saved.id, "book teamLab")
    p.agent._client.itinerary = "**Changed** plan"
    second = run(p.plan(UID, None, None, None, "more arcades", "swap day 2 for arcades", revise=True))
    assert "**Changed** plan" in second
    prompt = p.agent._client.calls[1]["prompt"]
    assert "CURRENT ITINERARY (revise this)" in prompt and "This is a REVISION" in prompt
    assert "Traveler's notes for this trip" in prompt and "book teamLab" in prompt
    after = trips.get_trip(UID)
    assert after.previous_itinerary == first and after.notes == ["book teamLab"]          # the note survived the build
    assert after.interests == "ramen, more arcades" and trips.builds_today() == 2
    assert trips.restore_itinerary(UID, after.id).itinerary == first                      # one step of undo


def test_a_trip_named_by_id_is_the_one_that_gets_planned_even_when_another_is_in_focus():
    p = planner()
    run(p.plan(UID, "Tokyo, Japan", day(40), day(47), None, "tokyo", build=False))
    run(p.plan(UID, "Rome, Italy", day(90), day(95), None, "rome", build=False))
    tokyo = trips.find_trip(UID, "tokyo")
    assert trips.get_trip(UID).city == "Rome"
    text = run(p.plan(UID, None, None, None, None, "plan it", trip_id=tokyo.id))
    assert text.startswith("✈️ **Tokyo itinerary")
    assert trips.find_trip(UID, "tokyo").itinerary and not trips.find_trip(UID, "rome").itinerary
    assert trips.get_trip(UID).id == tokyo.id                              # and it is the focus trip now
    assert "CURRENT ITINERARY" not in p.agent._client.calls[0]["prompt"]


def test_a_plan_without_dates_is_a_flexible_one():
    p = planner()
    run(p.plan(UID, "Tokyo, Japan", None, None, None, "ideas for tokyo"))
    prompt = p.agent._client.calls[0]["prompt"]
    assert "Dates: dates not set" in prompt and "'**Day 1**'" in prompt and "One section per day: '**Fri Nov 13**'" not in prompt


def test_the_daily_build_limit_saves_the_trip_and_says_so(monkeypatch):
    monkeypatch.setattr(trips, "MAX_BUILDS_PER_DAY", 1)
    p = planner()
    run(p.plan(UID, "Tokyo, Japan", day(10), day(12), None, "plan tokyo"))
    text = run(p.plan(UID, "Rome, Italy", day(90), day(95), None, "plan rome"))
    assert "daily limit" in text and "**Rome, Italy** is saved" in text
    assert len(p.agent._client.calls) == 1 and trips.find_trip(UID, "rome") is not None


def test_plain_answers_for_no_destination_an_unknown_place_a_silent_model_and_a_full_list(monkeypatch):
    p = planner()
    assert "Where are you headed" in run(p.plan(UID, None, None, None, None, "plan a trip"))
    assert "couldn't find **Atlantis**" in run(p.plan(UID, "Atlantis", None, None, None, "atlantis"))
    assert trips.list_trips(UID) == []
    p.agent._client.itinerary = ""
    text = run(p.plan(UID, "Tokyo, Japan", day(10), day(12), None, "plan tokyo"))
    assert "couldn't put the itinerary together" in text and "trip is saved" in text
    assert trips.find_trip(UID, "tokyo") is not None and trips.builds_today() == 0
    monkeypatch.setattr(trips, "MAX_TRIPS", 1)
    full = run(p.plan(UID, "Rome, Italy", day(90), day(95), None, "plan rome"))
    assert full.startswith("⚠️ You already have 1 trips saved") and len(p.agent._client.calls) == 1


def test_an_end_before_the_start_is_dropped_not_saved():
    p = planner()
    run(p.plan(UID, "Tokyo, Japan", day(12), day(10), None, "tokyo", build=False))
    saved = trips.get_trip(UID)
    assert saved.start == day(12).isoformat() and saved.end is None


# ----------------------------------------------------------------------------------------------------
# Store helpers added with the planner
# ----------------------------------------------------------------------------------------------------
def test_update_trip_changes_only_what_it_is_given():
    saved = trips.save_trip(UID, make("Tokyo", "Japan", "JP", day(40), day(47)))
    trips.add_note(UID, saved.id, "book teamLab")
    after = trips.update_trip(UID, saved.id, interests="ramen", id="hacked", bogus=1)
    assert (after.id, after.interests, after.notes) == (saved.id, "ramen", ["book teamLab"])
    assert trips.update_trip(UID, "no-such-trip", interests="x") is None
    moved = trips.update_trip(UID, saved.id, start=day(5).isoformat(), end=day(9).isoformat(), select=True)
    assert moved.reminded == [14, 7]                                       # the first day moved: counted afresh
    assert trips.get_trip(UID).id == saved.id


def test_heads_ups_are_due_once_per_milestone():
    saved = trips.save_trip(UID, make("Tokyo", "Japan", "JP", day(20), day(27)))
    assert heads_up_due(saved, TODAY) == [] and heads_up_due(saved, day(6)) == [14]
    assert heads_up_due(saved, day(13)) == [14, 7] and heads_up_due(saved, day(19)) == [14, 7, 1]
    assert trips.mark_reminded(UID, saved.id, [14, 7]) is True
    fresh = trips.find_trip(UID, saved.id)
    assert fresh.reminded == [14, 7] and heads_up_due(fresh, day(13)) == [] and heads_up_due(fresh, day(19)) == [1]
    assert heads_up_due(fresh, day(21)) == []                              # it has started
    assert heads_up_due(make("Rome", "Italy", "IT"), TODAY) == []          # no dates, no countdown
    assert trips.mark_reminded(UID, "no-such-trip", [1]) is False
    soon = trips.save_trip(UID, make("Rome", "Italy", "IT", day(5), day(8)))
    assert heads_up_due(soon, TODAY) == [] and heads_up_due(soon, day(4)) == [1]     # saved late: only what is ahead


def test_migrating_at_start_up_moves_an_old_file_over(store):
    store.parent.mkdir(parents=True)
    old = make("Berlin", "Germany", "DE", day(3), day(9), itinerary="plan")
    store.write_text(json.dumps({str(UID): trips.asdict(old), "saved_threads": {str(UID): [{"name": "x"}]}}), encoding="utf-8")
    assert trips.migrate_store() is True
    data = json.loads(store.read_text(encoding="utf-8"))
    assert data["version"] == 2 and str(UID) not in data and len(data["trips"][str(UID)]) == 1
    assert store.with_name("trips.v1.bak.json").exists()
    assert trips.get_trip(UID).itinerary == "plan" and trips.list_saved_threads(UID) == [{"name": "x"}]


def test_migrating_with_no_file_writes_nothing(store):
    assert trips.migrate_store() is True and not store.exists()


def test_no_store_function_can_hang_the_bot():
    """Every function takes the (non-reentrant) settings lock once; a nested call would freeze NineS for good."""
    saved = trips.save_trip(UID, make("Tokyo", "Japan", "JP", day(20), day(27), itinerary="a"))
    calls = [
        lambda: trips.list_trips(UID), lambda: trips.get_trip(UID), lambda: trips.find_trip(UID, "tokyo"),
        lambda: trips.update_trip(UID, saved.id, interests="x"), lambda: trips.mark_reminded(UID, saved.id, [14]),
        lambda: trips.add_note(UID, saved.id, "n"), lambda: trips.select_trip(UID, saved.id),
        lambda: trips.builds_today(), lambda: trips.note_build(), lambda: trips.migrate_store(),
        lambda: trips.trips_overview(UID), lambda: trips.active_trip_here(UID, 35.67, 139.65),
        lambda: planner().should_check(UID, "any spots in wedding?"),
        lambda: trips.restore_itinerary(UID, saved.id), lambda: trips.clear_trip(UID), lambda: trips.restore_trip(UID),
        lambda: trips.remove_trip(UID, saved.id), lambda: trips.list_saved_threads(UID),
    ]
    for call in calls:
        worker = threading.Thread(target=call, daemon=True)
        worker.start()
        worker.join(5)
        assert not worker.is_alive(), "a trips function did not come back: it is waiting for a lock it already holds"


# ----------------------------------------------------------------------------------------------------
# Texts without a model
# ----------------------------------------------------------------------------------------------------
def test_the_card_shows_forecast_money_notes_and_the_next_step():
    trip = make("Tokyo", "Japan", "JP", day(3), day(6), interests="ramen", notes=["book teamLab", "buy a Suica card"])
    ctx = SimpleNamespace(currency_code="JPY", usd_to_local_rate=151.2, tipping_norm="Not expected",
                          plug_types="Type A/B", emergency_number="110")
    forecast = [{"date": day(3).isoformat(), "condition": "Showers", "high_f": 52, "high_c": 11, "low_f": 44, "low_c": 7,
                 "rain_pct": 60}, {"broken": True}]
    card = trip_card(trip, ctx, forecast)
    assert card.splitlines()[0].startswith("✈️ **Tokyo, Japan** · ") and card.splitlines()[0].endswith("in 3 days")
    assert "52°F/11°C showers" in card and "$1 = 151.20 JPY · Tipping: Not expected · Plugs: Type A/B · Emergency: 110" in card
    assert "📝 Notes: book teamLab; buy a Suica card" in card and "say **plan my Tokyo trip**" in card
    ready = trip_card(make("Tokyo", "Japan", "JP", day(3), day(6), itinerary="plan"), saved=True)
    assert "Saved: Tokyo" in ready and "Day-by-day plan ready: `/trip show`" in ready and "💱" not in ready
    undated = trip_card(make("Tokyo", "Japan", "JP"))
    assert "dates not set" in undated and "No dates yet" in undated and "in " not in undated.splitlines()[0].split("·")[-1]
    usa = trip_card(make("Austin", "United States", "US", day(3), day(6)), SimpleNamespace(
        currency_code="USD", usd_to_local_rate=1.0, tipping_norm="18-20%", plug_types="", emergency_number="911"))
    assert "$1 =" not in usa and "Tipping: 18-20%" in usa


def test_the_card_survives_services_that_fail():
    p = planner()

    async def boom(*_a, **_kw):
        raise RuntimeError("weather down")

    p.agent.weather_currency.get_country_context = boom
    p.agent.weather_currency.get_daily_forecast = boom
    card = run(p.card(UID, make("Tokyo", "Japan", "JP", day(3), day(6))))
    assert card.startswith("✈️ **Tokyo, Japan**") and "💱" not in card
    p.agent.weather_currency = None
    assert run(p.card(UID, make("Tokyo", "Japan", "JP", day(3), day(6)))).startswith("✈️ **Tokyo, Japan**")


def test_the_overview_groups_trips_and_is_friendly_when_empty():
    assert "No trips saved yet" in trips.trips_overview(UID)
    trips.save_trip(UID, make("Tokyo", "Japan", "JP", day(40), day(47), itinerary="plan", notes=["a", "b"]))
    trips.save_trip(UID, make("Berlin", "Germany", "DE", day(-2), day(3)))
    trips.save_trip(UID, make("Lisbon", "Portugal", "PT"))
    trips.save_trip(UID, make("Oslo", "Norway", "NO", day(-40), day(-35)))
    text = trips.trips_overview(UID)
    order = [text.index(x) for x in ("Happening now", "Berlin", "Coming up", "Tokyo", "No dates yet", "Lisbon", "Past", "Oslo")]
    assert order == sorted(order)
    assert "plan ready · 2 notes" in text and "in 40 days" in text and "day 3 of 6" in text and "ended 35 days ago" in text
    assert text.count("⭐") == 2 and "`lisbon`" in text                    # the focus trip, and the legend
    assert len(text) < 1900


def test_heads_up_texts():
    trip = make("Tokyo", "Japan", "JP", day(7), day(14), notes=["book teamLab"])
    ctx = SimpleNamespace(currency_code="JPY", usd_to_local_rate=151.2, tipping_norm="", plug_types="Type A/B", emergency_number="110")
    week = trip_heads_up(trip, 7, ctx, [{"date": day(7).isoformat(), "condition": "Clear", "high_f": 55, "high_c": 13,
                                         "low_f": 40, "low_c": 4, "rain_pct": 0}])
    assert week.startswith("🧳 **7 days to Tokyo** · ") and "First days:" in week and "55°F/13°C clear" in week
    assert "$1 = 151.20 JPY · Plugs: Type A/B · Emergency: 110" in week and "Your notes: book teamLab" in week
    assert "say **plan my Tokyo trip**" in week and "`/settings set trip_reminders off`" in week
    assert trip_heads_up(trip, 1).startswith("🧳 **Tomorrow: Tokyo**")
    assert trip_heads_up(trip, 0).startswith("🧳 **Today's the day: Tokyo!**")
    assert "plan ready: `/trip show`" in trip_heads_up(make("Tokyo", "Japan", "JP", day(7), day(14), itinerary="x"), 13)


def test_the_trip_block_for_chat_tells_the_countdown_and_the_notes():
    trip = make("Tokyo", "Japan", "JP", day(40), day(47), notes=["book teamLab"])
    block = trips.trip_context(trip, today=TODAY)
    assert block.splitlines()[1].endswith("(in 40 days)") and "own notes for this trip: book teamLab" in block
    on_it = trips.trip_context(make("Tokyo", "Japan", "JP", day(-1), day(5)), today=TODAY)
    assert "ON this trip now: today is Day 2" in on_it and "(in" not in on_it and on_it.count("\n") == 2
