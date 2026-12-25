"""NineS 4.6.0: bookings of a trip. What a model read is held against the text, and nothing is kept unseen."""
import json
from datetime import date, datetime, timezone

import pytest

from services import bookings, today
from services import trip as trips
from tests.unit.test_v300_desk import _desk, ask, make_world, run

FLIGHT = {"kind": "flight", "title": "Flight to Lisbon", "date": "2027-01-14", "time": "7:05 am", "end_time": "10.40", "place": "Terminal 1", "code": "QX7RTL"}
STAY = {"kind": "stay", "title": "Casa do Largo", "date": "2027-01-14", "end_date": "2027-01-17", "time": "15:00", "end_time": "11:00", "code": "4417"}


def kept(*rows):
    out = []
    for row in rows:
        out, _ = bookings.save(out, row)
    return out


@pytest.mark.parametrize("text,want", [("2:20 PM", "14:20"), ("14.20", "14:20"), ("14h20", "14:20"), ("12 am", "00:00"), ("12:05 p.m.", "12:05"), ("9:30", "09:30"),
                                       ("25:00", ""), ("13 pm", ""), ("7", ""), ("soon", ""), (None, "")])
def test_times_as_people_write_them(text, want):
    assert bookings.clock(text) == want


def test_kept_in_the_order_of_the_trip_and_changed_in_place():
    rows = kept(STAY, {"title": "Museum pass"}, FLIGHT)
    assert [r["title"] for r in rows] == ["Flight to Lisbon", "Casa do Largo", "Museum pass"]
    assert rows[0]["time"] == "07:05" and rows[0]["end_time"] == "10:40"
    again, row = bookings.save(rows, {**rows[0], "time": "8:15"})
    assert len(again) == 3 and row["id"] == rows[0]["id"] and again[0]["time"] == "08:15"
    assert [r["title"] for r in bookings.drop(again, row["id"])] == ["Casa do Largo", "Museum pass"]
    with pytest.raises(bookings.BookingError):
        bookings.drop(rows, "nothing")


@pytest.mark.parametrize("bad,word", [({"title": " "}, "name"), ({**FLIGHT, "time": "half past"}, "half past"), ({**STAY, "end_date": "2027-01-10"}, "ends before"),
                                      ({**FLIGHT, "date": "tomorrow"}, "day")])
def test_what_cannot_be_read_is_said_and_not_dropped(bad, word):
    with pytest.raises(bookings.BookingError, match=word):
        bookings.save([], bad)


def test_a_day_shows_what_matters_then():
    rows = kept(STAY, FLIGHT)
    assert [(r["title"], r["now"]) for r in bookings.on(rows, "2027-01-14")] == [("Flight to Lisbon", "begin"), ("Casa do Largo", "begin")]
    assert [r["now"] for r in bookings.on(rows, "2027-01-15")] == ["stay"] and [r["now"] for r in bookings.on(rows, "2027-01-17")] == ["leave"]
    assert bookings.on(rows, "2027-01-18") == []


def test_only_what_stands_in_the_text_is_believed():
    text = "Booking KL99 QP. Dep 09:30, arr 12:44. Check in opens at 8 am."
    raw = json.dumps({"bookings": [{"kind": "train", "title": "Out", "date": "2027-01-15", "time": "09:30", "end_time": "12:44", "code": "KL99QP"},
                                   {"kind": "spaceship", "title": "Back", "time": "21:30", "end_time": "08:00", "code": "MADEUP", "id": "x"}, {"title": ""}, "?"]})
    out, back = bookings.read(f"```json\n{raw}\n```", text)
    assert (out["time"], out["end_time"], out["code"]) == ("09:30", "12:44", "KL99QP")
    assert (back["kind"], back["time"], back["end_time"], back["code"], back["id"]) == ("other", "", "08:00", "", "")
    for bad in ("", "Sorry", "[]", '{"bookings": 4}'):
        assert bookings.read(bad, text) == []


def test_card_numbers_and_codes_stay_out_of_prompts():
    text = "Paid with 4111 1111 1111 1111, ticket 2201234567890, phone +351 210 000 000"
    prompt = bookings.order(text, "Lisbon", "2027-01-14", "")
    assert "4111" not in prompt and "[card number]" in prompt and "2201234567890" in prompt and "210 000 000" in prompt
    trip = trips.Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 1, "lon": 1, "start": "2027-01-14", "bookings": kept(FLIGHT, STAY)})
    said = bookings.for_prompt(trip.bookings)
    assert "Flight to Lisbon, 2027-01-14 7:05 AM until 10:40 AM, Terminal 1" in said and "QX7RTL" not in said and "4417" not in said


def test_the_calendar_has_the_real_times():
    trip = trips.Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 1, "lon": 1, "id": "l", "start": "2027-01-14",
                                 "end": "2027-01-17", "bookings": kept(FLIGHT, STAY, {"kind": "table", "title": "Dinner", "date": "2027-01-15", "time": "20:30"}, {"title": "Someday"})})
    text = today.calendar_file(trip, "Lisbon", [], datetime(2027, 1, 1, tzinfo=timezone.utc)).replace("\r\n ", "")
    assert text.count("BEGIN:VEVENT") == text.count("END:VEVENT") == 4
    assert "DTSTART:20270114T070500\r\nDTEND:20270114T104000\r\nSUMMARY:Flight to Lisbon\r\nDESCRIPTION:Booking code: QX7RTL" in text
    assert "DTSTART;VALUE=DATE:20270114\r\nDTEND;VALUE=DATE:20270117\r\nSUMMARY:Casa do Largo" in text
    assert "DTSTART:20270115T203000\r\nDTEND:20270115T213000" in text


def test_a_day_with_only_a_booking_is_a_day_too():
    plan = today.plan_of(date(2027, 1, 14), [], {}, [], bookings.shown(kept(FLIGHT)))
    assert plan["parts"] == [] and plan["next"] == 0 and plan["booked"][0]["at"] == "7:05 AM"


def test_the_window_reads_shows_and_only_then_keeps(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "trips.json")
    data = tmp_path / "data"
    data.mkdir()
    world = make_world(tmp_path)
    desk = _desk(world, data)
    trip = trips.save_trip(desk.uid, trips.Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 1, "lon": 1, "start": "2027-01-14"}))

    async def read(text, t):
        return bookings.read(json.dumps({"bookings": [FLIGHT]}), text)
    monkeypatch.setattr(world.agent, "read_booking", read)
    found = ask(desk, "booking_read", id=trip.id, text="QX7RTL leaves 7:05, lands 10:40")["data"]["bookings"]
    assert found[0]["at"] == "7:05 AM" and trips.get_trip(desk.uid).bookings == []
    saved = ask(desk, "booking_save", id=trip.id, booking=found[0])["data"]
    assert trips.get_trip(desk.uid).bookings[0]["code"] == "QX7RTL"
    assert "name" in ask(desk, "booking_save", id=trip.id, booking={})["error"]
    assert ask(desk, "booking_remove", id=trip.id, booking=saved["id"])["data"]["bookings"] == []
    assert not run(desk.handle("booking_read", {"id": trip.id, "text": "hi"}))["ok"]
