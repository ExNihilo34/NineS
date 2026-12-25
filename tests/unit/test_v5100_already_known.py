"""5.10.0: the tools take what the trips already say. A taxi card for a booked hotel leads to the door in the booking."""
import asyncio
from types import SimpleNamespace

import pytest

from services import bookings, trip as trips
from services.desk import DeskError
from tests.support_v2 import UID
from tests.unit.test_v300_desk import desk  # noqa: F401
from tests.unit.test_v350_taxi import PLACE, _agent
from services.location import GeoDetail


def _booked(place):
    t = trips.save_trip(UID, trips.Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": PLACE.latitude, "lon": PLACE.longitude,
                                                   "start": "2099-04-01", "end": "2099-04-05"}))
    rows, stay = bookings.save([], {"kind": "stay", "title": "Casa Azul", "date": "2099-04-01", "place": place})
    trips.update_trip(UID, t.id, bookings=rows)
    return {"id": t.id, "booking": stay["id"]}


def _asks(desk, answers):
    asked = []

    async def make(uid, query, name="", near=None, km=80.0):
        asked.append((query, name, near, km))
        return answers.get(query)
    desk.agent = SimpleNamespace(make_hotel_card=make)
    return asked


def test_the_address_in_the_booking_decides_and_the_hotel_stands_on_top(desk):  # noqa: F811
    desk = desk.desk
    asked = _asks(desk, {"Praça X 31, Lisbon": {"name": "Praça X", "address": "1100-148 Lisboa", "please": "p", "english": ""},
                         "Casa Azul, Lisbon": {"name": "Casa azul", "address": "another town"}})
    card = asyncio.run(desk.hotel(_booked("Praça X 31")))
    assert (card["name"], card["address"], card["booked"]) == ("Casa Azul", "Praça X, 1100-148 Lisboa", "Praça X 31")
    assert asked == [("Praça X 31, Lisbon", "Casa Azul", (PLACE.latitude, PLACE.longitude), 80.0)]


def test_a_name_alone_is_only_looked_up_close_to_the_trip(desk):  # noqa: F811
    desk = desk.desk
    asked = _asks(desk, {})
    with pytest.raises(DeskError, match="Type it here"):
        asyncio.run(desk.hotel(_booked("")))
    assert [(q, km) for q, _, _, km in asked] == [("Casa Azul, Lisbon", 12.0)]


def test_an_address_that_is_not_found_never_falls_back_to_the_name(desk):  # noqa: F811
    desk = desk.desk
    asked = _asks(desk, {"Casa Azul, Lisbon": {"name": "Casa azul", "address": "another town"}})
    with pytest.raises(DeskError):
        asyncio.run(desk.hotel(_booked("Rua Nova 5, Lisbon")))
    assert [q for q, *_ in asked] == ["Rua Nova 5, Lisbon", "Rua Nova 5, Lisbon, Lisbon"]
    with pytest.raises(DeskError, match="isn't in the trip"):
        asyncio.run(desk.hotel({**_booked(""), "booking": "gone"}))


def test_a_hotel_of_the_same_name_too_far_away_is_not_saved():
    saved = {}
    agent = _agent(GeoDetail(PLACE, "Casa azul", "spot"), saved=saved)
    assert asyncio.run(agent.make_hotel_card(1, "Casa Azul, Lisbon", "Casa Azul", (PLACE.latitude + 0.3, PLACE.longitude), 12.0)) is None and not saved
    card = asyncio.run(agent.make_hotel_card(1, "Casa Azul, Lisbon", "Casa Azul", (PLACE.latitude + 0.05, PLACE.longitude), 12.0))
    assert card["name"] == saved["hotel_name"] == "Casa Azul"


def test_a_plan_that_comes_out_the_same_is_said_in_one_line(desk):  # noqa: F811
    desk = desk.desk
    t = trips.save_trip(UID, trips.Trip.from_dict({"destination": "Porto", "city": "Porto", "country": "Portugal", "country_code": "PT", "lat": 41.1, "lon": -8.6, "itinerary": "**Day 1**\n- A walk"}))

    async def plan(*a, **k):
        return "✈️ Porto\n\n**Day 1**\n- A walk"
    desk.agent = SimpleNamespace(trips=SimpleNamespace(plan=plan))
    got = asyncio.run(desk.trip_plan({"id": t.id}))
    assert got["changed"] is False and got["message"].startswith("The new plan came out the same")
