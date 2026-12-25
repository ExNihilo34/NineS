"""5.6.0: how a trip went: cut by the clock there, counted from what is saved, and the booklet made of it."""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from services import story, trip as trips
from services.desk import DeskError
from services.trip import Trip
from tests.support_v2 import UID, run
from tests.unit.test_v530_phone import at_place, world  # noqa: F401

LISBON = ZoneInfo("Europe/Lisbon")


def there(day: int, hour: int, minute: int = 0) -> float:
    return datetime(2027, 3, day, hour, minute, tzinfo=LISBON).timestamp()


class Row:
    def __init__(self, **more):
        self.__dict__.update(more)


def points(day: int, n: int = 5, hour: int = 10) -> list[dict]:
    return [{"latitude": 38.71 + i * 0.004, "longitude": -9.14, "recorded_at": there(day, hour, i * 10), "accuracy_m": 10.0} for i in range(n)]


def lisbon(**more) -> Trip:
    return Trip.from_dict({"id": "lis", "destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 38.71, "lon": -9.14,
                           "start": "2027-03-10", "end": "2027-03-12", **more})


PLAN = [{"date": "2027-03-10", "title": "Hills", "parts": [{"kind": "morning", "when": "Morning", "text": "", "stops": [1]}], "places": [{"n": 1, "name": "Castle", "lat": 38.714, "lon": -9.133, "part": 0, "when": "Morning"}]}]


def told(t: Trip, history=(), stops=(), entries=(), today=date(2027, 3, 20), plan=()):
    return story.tell(t, "Europe/Lisbon", list(plan), list(history), list(stops), list(entries), today)


def test_each_day_has_its_own_way_by_the_clock_there():
    """Half past midnight in Lisbon is still the day before in Seattle, and belongs to the new day there."""
    night = [{"latitude": 38.75 + i * 0.004, "longitude": -9.14, "recorded_at": there(11, 0, 5 + i * 10), "accuracy_m": 10.0} for i in range(4)]
    got = told(lisbon(), points(10) + night)
    assert [d["date"] for d in got["days"]] == ["2027-03-10", "2027-03-11", "2027-03-12"]
    first, second, third = got["days"]
    assert 0.9 < first["miles"] < 1.3 and 0.6 < second["miles"] < 1.0 and third["miles"] == 0 and got["miles"] == round(first["miles"] + second["miles"], 1)
    assert got["tracked"] == 2 and got["over"] is True


def test_days_that_have_not_come_are_not_told():
    got = told(lisbon(), points(10), today=date(2027, 3, 11))
    assert [d["date"] for d in got["days"]] == ["2027-03-10", "2027-03-11"] and got["over"] is False


def test_money_of_the_days_and_of_the_whole_trip():
    spent = [{"id": "a", "what": "Flight", "amount": 200, "currency": "USD", "usd": 200.0, "date": "2027-02-01", "kind": "moving"},
             {"id": "b", "what": "Lunch", "amount": 10, "currency": "EUR", "usd": 11.5, "date": "2027-03-10", "kind": "food"}]
    got = told(lisbon(spent=spent, budget=900.0))
    assert got["days"][0]["usd"] == 11.5 and got["usd"] == 211.5 and got["budget"] == 900.0
    assert told(lisbon())["usd"] is None


def test_only_ticked_places_were_seen():
    t = lisbon(been={"2027-03-10|Castle": True})
    assert [p["name"] for p in told(t, plan=PLAN)["days"][0]["seen"]] == ["Castle"]
    assert told(lisbon(), plan=PLAN)["days"][0]["seen"] == []


@pytest.fixture
def desk(world):                                                               # noqa: F811
    today = date.today()
    trips.save_trip(UID, lisbon(id="now", start=(today - timedelta(days=1)).isoformat(), end=(today + timedelta(days=2)).isoformat(),
                                bookings=[{"id": "b", "kind": "stay", "title": "Casa", "date": today.isoformat(), "code": "SECRET-7", "notes": "door 4417"}]))
    trips.save_trip(UID, lisbon(id="later", start=(today + timedelta(days=30)).isoformat(), end=(today + timedelta(days=33)).isoformat()))
    return world


def test_the_window_asks_for_a_trip_that_has_begun(desk):
    run(at_place(desk, 38.71, -9.13, "Alfama", time.time() - 3600))
    run(desk.desk.journal_add({"note": "Quiet up here", "rating": 5}))
    got = run(desk.desk.trip_story({"id": "now"}))
    assert got["title"].startswith("Lisbon") and got["notes"] == 1 and got["best"][0]["body"] == "Quiet up here" and not got["over"]
    assert "SECRET-7" not in str(got) and "4417" not in str(got)
    with pytest.raises(DeskError, match="started"):
        run(desk.desk.trip_story({"id": "later"}))
