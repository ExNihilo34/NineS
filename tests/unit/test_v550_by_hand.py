"""5.5.0: a trip's plan changed by hand: a place put in, moved, taken out, and the way back."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from services import plan_edit, trip as trips
from services.desk import DeskError
from services.shapes import plan_parts
from tests.support_v2 import UID, make_world, run
from tests.unit.test_v300_desk import _desk

TODAY = date(2027, 3, 1)


def pin(name: str, lat: float = 38.71, lon: float = -9.13) -> str:
    return plan_edit.pin(name, lat, lon)


PLAN = f"""✈️ **Lisbon itinerary · Mar 10 – 12**

**Wed Mar 10 — By the river**
**Morning:** {pin('Monastery')} before the buses. Buy the ticket online.
**Afternoon:** Along the water to {pin('Tower')}, then tram 15 back.

**Fri Mar 12 — Hills**
**Morning**
- Tram 28 up to {pin('Viewpoint')}
- {pin('Tile Museum')}. Keep an hour for it.
**Evening:** {pin('Fado House')} and {pin('Small Bar')} next door.

**Before you go**
- Bring shoes for cobblestones"""


def trip(plan: str = PLAN, **more) -> trips.Trip:
    return trips.Trip.from_dict({"id": "a", "destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 38.7, "lon": -9.1,
                                 "start": "2027-03-10", "end": "2027-03-12", "itinerary": plan, **more})


def day(plan: str, d: int) -> dict:
    found = dict(trips.itinerary_days(trip(plan), TODAY))
    return plan_parts(found[date(2027, 3, d)]) if date(2027, 3, d) in found else {"parts": [], "places": []}


def names(plan: str, d: int) -> list[tuple[str, str]]:
    got = day(plan, d)
    return [(part["kind"], got["places"][n - 1]["name"]) for part in got["parts"] for n in part["stops"]]


def test_a_place_goes_on_its_day_and_nothing_else_changes():
    text = plan_edit.put(trip(), PLAN, date(2027, 3, 10), "afternoon", pin("Castle"), TODAY)
    assert names(text, 10) == [("morning", "Monastery"), ("afternoon", "Tower"), ("afternoon", "Castle")]
    assert [line for line in text.splitlines() if "Castle" not in line] == PLAN.splitlines()


def test_a_time_of_day_that_was_not_there_comes_in_its_order():
    text = plan_edit.put(trip(), PLAN, date(2027, 3, 12), "afternoon", pin("Castle"), TODAY)
    assert [p["kind"] for p in day(text, 12)["parts"]] == ["morning", "afternoon", "evening"]


def test_a_day_without_a_plan_gets_its_heading_between_the_others():
    text = plan_edit.put(trip(), PLAN, date(2027, 3, 11), "morning", pin("Castle"), TODAY)
    assert [d.day for d, _ in trips.itinerary_days(trip(text), TODAY)] == [10, 11, 12]
    assert names(text, 11) == [("morning", "Castle")]
    assert "\n\n**Thu Mar 11**\n**Morning:** " in text and text.endswith("cobblestones")


def test_a_trip_without_a_plan_can_be_started_by_hand():
    text = plan_edit.put(trip(""), "", date(2027, 3, 12), "evening", pin("Castle"), TODAY)
    text = plan_edit.put(trip(text), text, date(2027, 3, 10), "morning", pin("Tower"), TODAY)
    assert [d.day for d, _ in trips.itinerary_days(trip(text), TODAY)] == [10, 12]


def test_a_day_outside_the_trip_is_refused():
    with pytest.raises(plan_edit.PlanError):
        plan_edit.put(trip(), PLAN, date(2027, 3, 13), "morning", pin("Castle"), TODAY)
    with pytest.raises(plan_edit.PlanError):
        plan_edit.put(trip(), PLAN, date(2027, 3, 12), "midnight", pin("Castle"), TODAY)


def test_what_was_written_about_a_place_goes_with_it():
    text, said = plan_edit.cut(trip(), PLAN, date(2027, 3, 12), "Tile Museum", TODAY)
    assert said.endswith("Keep an hour for it.") and names(text, 12) == [("morning", "Viewpoint"), ("evening", "Fado House"), ("evening", "Small Bar")]
    text, said = plan_edit.cut(trip(), PLAN, date(2027, 3, 10), "Tower", TODAY)
    assert "tram 15" in said and [p["kind"] for p in day(text, 10)["parts"]] == ["morning"]


def test_words_about_two_places_stay_and_only_the_pin_goes():
    text, said = plan_edit.cut(trip(), PLAN, date(2027, 3, 12), "Small Bar", TODAY)
    assert names(text, 12)[-1] == ("evening", "Fado House") and "and Small Bar next door." in text and said == pin("Small Bar")


def test_the_same_place_on_another_day_is_left_alone():
    twice = plan_edit.put(trip(), PLAN, date(2027, 3, 12), "evening", pin("Tower"), TODAY)
    text, _ = plan_edit.cut(trip(twice), twice, date(2027, 3, 10), "Tower", TODAY)
    assert ("evening", "Tower") in names(text, 12) and not any(n == "Tower" for _, n in names(text, 10))


def test_a_place_with_its_directions_link_is_found_too():
    way = "**Statue** (square) · [🧭](<https://www.google.com/maps/dir/?api=1&destination=38.7075%2C-9.1365>)"
    plan = f"**Wed Mar 10**\n**Morning:** {way}\n**Evening:** {pin('Tower')}"
    text, said = plan_edit.cut(trip(plan), plan, date(2027, 3, 10), "Statue", TODAY)
    assert "Statue" not in text and said == way


def test_an_unlucky_name_cannot_break_the_link():
    text = plan_edit.put(trip(), PLAN, date(2027, 3, 10), "morning", plan_edit.pin("Bar [new]\n*top*", 38.7, -9.1), TODAY)
    assert ("morning", "Bar  new   top") in names(text, 10) or any(n.startswith("Bar") for _, n in names(text, 10))
    assert day(text, 10)["places"][1]["lat"] == 38.7


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "data" / "trips.json")
    world = make_world(tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    d = _desk(world, tmp_path / "data")
    first = date.today() + timedelta(days=20)
    t = trips.Trip.from_dict({"id": "a", "destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 38.71, "lon": -9.13,
                              "start": first.isoformat(), "end": (first + timedelta(days=2)).isoformat()})
    saved = trips.save_trip(UID, t)
    d.test_trip, d.test_first = getattr(saved, "id", "a"), first
    return d


CASTLE = {"name": "Castle", "lat": 38.7139, "lon": -9.1335, "category": "castle", "address": "Hill 1"}


def test_from_a_search_into_the_plan_and_back(desk):
    async def go():
        first = desk.test_first
        got = await desk.trip_days({"lat": 38.72, "lon": -9.14})
        assert got["id"] == desk.test_trip and len(got["days"]) == 3 and not any(d["places"] for d in got["days"])
        put = await desk.trip_put({"id": got["id"], "date": first.isoformat(), "when": "morning", "place": CASTLE})
        assert "Castle is on" in put["said"]
        with pytest.raises(DeskError, match="already"):
            await desk.trip_put({"id": got["id"], "date": first.isoformat(), "when": "evening", "place": CASTLE})
        await desk.trip_been({"id": got["id"], "date": first.isoformat(), "name": "Castle"})
        later = first + timedelta(days=1)
        await desk.trip_move({"id": got["id"], "date": first.isoformat(), "name": "Castle", "to": later.isoformat(), "when": "evening"})
        t = trips.find_trip(UID, got["id"])
        assert t.been == {f"{later.isoformat()}|Castle": True} and t.places[0]["name"] == "Castle"      # a later rewrite knows it
        assert [d.isoformat() for d, text in trips.itinerary_days(t) if "Castle" in text] == [later.isoformat()]
        await desk.trip_hand_undo({"id": got["id"]})
        t = trips.find_trip(UID, got["id"])
        assert [d for d, text in trips.itinerary_days(t) if "Castle" in text] == [first] and list(t.been) == [f"{first.isoformat()}|Castle"]
        with pytest.raises(DeskError, match="changed since"):
            await desk.trip_hand_undo({"id": got["id"]})
        await desk.trip_out({"id": got["id"], "date": first.isoformat(), "name": "Castle"})
        assert "Castle" not in trips.find_trip(UID, got["id"]).itinerary
    run(go())


def test_undo_never_overwrites_a_newer_plan(desk):
    async def go():
        await desk.trip_put({"id": desk.test_trip, "date": desk.test_first.isoformat(), "when": "morning", "place": CASTLE})
        trips.update_trip(UID, desk.test_trip, itinerary="**Day 1**\nsomething new")
        with pytest.raises(DeskError, match="changed since"):
            await desk.trip_hand_undo({"id": desk.test_trip})
        assert "something new" in trips.find_trip(UID, desk.test_trip).itinerary
    run(go())


def test_what_cannot_be_placed_is_said_plainly(desk):
    async def go():
        with pytest.raises(DeskError, match="No coming trip"):
            await desk.trip_days({"lat": 35.0, "lon": 135.7})
        for wrong in ({"name": "X"}, {"name": "X", "lat": 0, "lon": 0}, {"name": "X", "lat": "nan", "lon": 5}, {"lat": 1, "lon": 1}):
            with pytest.raises(DeskError):
                await desk.trip_put({"id": desk.test_trip, "date": desk.test_first.isoformat(), "when": "morning", "place": wrong})
        with pytest.raises(DeskError):
            await desk.trip_move({"id": desk.test_trip, "date": desk.test_first.isoformat(), "name": "Nowhere", "to": desk.test_first.isoformat(), "when": "morning"})
        assert trips.find_trip(UID, desk.test_trip).itinerary == ""
    run(go())
