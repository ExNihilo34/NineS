"""NineS 4.5.0: today's part of the plan while you are on the trip, and the trip as a calendar file."""
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services import today
from services import trip as trips
from services.shapes import plan_parts
from tests.unit.test_v300_desk import _desk, ask, make_world, run

DAY = date(2027, 1, 14)
TEXT = ("**Thu Jan 14 — Belém and the river**\n**Morning:** **[Jerónimos Monastery](<https://www.google.com/maps/search/?api=1&query=38.6979%2C-9.2068>)**, early.\n"
        "**Afternoon:** **[Belém Tower](<https://www.google.com/maps/search/?api=1&query=38.6916%2C-9.2160>)**; then home, by tram.")


def days(**more):
    return [{"date": DAY.isoformat(), "label": "Thu Jan 14", "text": TEXT, **plan_parts(TEXT), **more}]


def stay(lat, lon):
    return SimpleNamespace(latitude=lat, longitude=lon)


def test_a_stay_ticks_a_place_and_the_hand_has_the_last_word():
    plan = today.plan_of(DAY, days(), {}, [])
    assert [(p["name"], p["when"], p["been"]) for p in plan["places"]] == [("Jerónimos Monastery", "Morning", False), ("Belém Tower", "Afternoon", False)]
    assert plan["next"] == 1 and plan["title"] == "Belém and the river"
    near = [stay(38.6980, -9.2070)]
    assert today.plan_of(DAY, days(), {}, near)["next"] == 2
    assert today.plan_of(DAY, days(), {today.key(DAY, "Jerónimos Monastery"): False}, near)["next"] == 1
    assert today.plan_of(DAY, days(), {today.key(DAY, "Belém Tower"): True}, near)["next"] == 0
    assert today.plan_of(DAY, days(), {}, [stay(38.7115, -9.13)])["next"] == 1, "a stay across town ticks nothing"


def test_only_the_day_itself_and_plans_read_without_the_engine():
    assert today.plan_of(DAY + timedelta(days=1), days(), {}, []) is None
    assert today.plan_of(DAY, days(date=""), {}, [])["label"] == "Thu Jan 14"
    assert today.plan_of(DAY, [], None, []) is None
    assert today.clean({"a": True, "b": "yes", 3: True}) == {"a": True} and today.clean(["x"]) == {}


def test_the_date_is_the_one_at_the_place():
    at = datetime(2027, 1, 14, 20, 0, tzinfo=timezone.utc).timestamp()
    assert today.local_date("Asia/Tokyo", at) == date(2027, 1, 15)
    assert today.local_date("America/Los_Angeles", at) == DAY
    assert isinstance(today.local_date("No/Where", at), date)


def test_the_calendar_file():
    trip = trips.Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 1, "lon": 1, "id": "lisbon-jan-2027",
                                 "start": "2027-01-14", "end": "2027-01-17", "notes": ["Passport; tickets, cash"]})
    text = today.calendar_file(trip, "Lisbon, Portugal", days(), datetime(2027, 1, 1, tzinfo=timezone.utc))
    rows = text.split("\r\n")
    assert rows[0] == "BEGIN:VCALENDAR" and rows[-2:] == ["END:VCALENDAR", ""] and "\n" not in text.replace("\r\n", "")
    assert all(len(r.encode("utf-8")) <= 75 for r in rows)
    whole = text.replace("\r\n ", "")
    assert whole.count("BEGIN:VEVENT") == whole.count("END:VEVENT") == 2
    assert "DTSTART;VALUE=DATE:20270114\r\nDTEND;VALUE=DATE:20270118" in whole, "the end of an all-day entry is the day after"
    assert "DESCRIPTION:Passport\\; tickets\\, cash" in whole
    assert "DESCRIPTION:Morning: Jerónimos Monastery\\, early.\\n\\nAfternoon: Belém Tower\\; then home\\, by tram." in whole
    assert "google.com" not in whole and whole.count("UID:lisbon-jan-2027") == 2


def test_the_window_gets_today_and_ticks_it(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "trips.json")
    data = tmp_path / "data"
    data.mkdir()
    world = make_world(tmp_path)
    desk = _desk(world, data)
    monkeypatch.setattr(today, "local_date", lambda zone="", now=None: DAY)
    row = {"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 38.7, "lon": -9.1, "itinerary": TEXT}
    trip = trips.save_trip(desk.uid, trips.Trip.from_dict({**row, "start": "2027-01-13", "end": "2027-01-17"}))
    got = ask(desk, "overview")["data"]["today"]
    assert got["trip"] == "Lisbon, Portugal" and got["next"] == 1
    assert run(desk.handle("trip_been", {"id": trip.id, "date": got["date"], "name": "Jerónimos Monastery"}))["ok"]
    assert ask(desk, "overview")["data"]["today"]["next"] == 2
    kept = json.loads((tmp_path / "trips.json").read_text(encoding="utf-8"))
    assert kept["trips"][str(desk.uid)][0]["been"] == {"2027-01-14|Jerónimos Monastery": True}
    run(desk.handle("trip_been", {"id": trip.id, "date": got["date"], "name": "Jerónimos Monastery", "been": False}))
    assert ask(desk, "overview")["data"]["today"]["next"] == 1
    assert ask(desk, "trip_calendar", id=trip.id)["data"]["name"] == f"{trip.id}.ics"
    trips.update_trip(desk.uid, trip.id, start=None, end=None)
    assert "dates" in ask(desk, "trip_calendar", id=trip.id)["error"]
    assert ask(desk, "overview")["data"]["today"] is None
