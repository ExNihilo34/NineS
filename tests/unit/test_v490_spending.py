"""NineS 4.9.0: what a trip costs. One typed line, honest sums."""
import csv
import io
from datetime import date

import pytest

from services import spending
from services import trip as trips
from tests.unit.test_v300_desk import _desk, ask, make_world


@pytest.mark.parametrize("text,want", [("12.50", 12.5), ("12,50", 12.5), ("1,200", 1200), ("1.200", 1200), ("1.200,50", 1200.5), ("1,200.50", 1200.5), ("1 200", 1200),
                                       ("1'200", 1200), ("0.125", 0.125), ("1,200,000", 1200000), ("1.2.3,4,5", None), ("0", None), ("", None), ("-4", None), ("1e9", None), (True, None),
                                       (7, 7.0), ("99999999999", None)])
def test_numbers_as_people_write_them(text, want):
    assert spending.number(text) == want


@pytest.mark.parametrize("line,local,want", [
    ("12.50 lunch", "EUR", (12.5, "EUR", "Lunch", "food")), ("taxi 18", "EUR", (18, "EUR", "Taxi", "moving")),
    ("$20 souvenirs", "EUR", (20, "USD", "Souvenirs", "shop")), ("$20 souvenirs", "CAD", (20, "CAD", "Souvenirs", "shop")),
    ("ramen ¥1,200", "EUR", (1200, "JPY", "Ramen", "food")), ("¥80 noodles", "CNY", (80, "CNY", "Noodles", "other")),
    ("20 usd tip", "EUR", (20, "USD", "Tip", "food")), ("CHF 9.50 fondue", "EUR", (9.5, "CHF", "Fondue", "other")),
    ("2 museum tickets 16€", "EUR", (16, "EUR", "2 museum tickets", "fun")), ("R$ 35 beer", "USD", (35, "BRL", "Beer", "food")),
    ("for all 12", "EUR", (12, "EUR", "For all", "other")), ("hotel 240", "", (240, "", "Hotel", "stay")), ("8", "EUR", (8, "EUR", "", "other"))])
def test_one_line_is_enough(line, local, want):
    got = spending.read(line, local)
    assert (got["amount"], got["currency"], got["what"], got["kind"]) == want


def test_no_amount_is_said():
    for line in ("", "lunch", "A4 paper"):
        with pytest.raises(spending.SpendError):
            spending.read(line, "EUR")


def add(rows, line, rate=1.0, day="2027-01-15", **more):
    return spending.save(rows, {**spending.read(line, "USD"), "date": day, **more}, rate, "2027-01-15")[0]


def test_the_price_of_a_day_stays():
    rows, row = spending.save([], spending.read("10 lunch", "EUR"), 0.8, "2027-01-15")
    assert row["usd"] == 12.5 and row["date"] == "2027-01-15"
    rows, row = spending.save(rows, {**row, "what": "late lunch"}, 0.5, "2027-01-20")
    assert row["usd"] == 12.5 and row["what"] == "late lunch" and row["date"] == "2027-01-15" and len(rows) == 1
    rows, row = spending.save(rows, {**row, "amount": "20"}, 0.5, "2027-01-20")
    assert row["usd"] == 40
    back, row = spending.save([], {**row, "back": True}, 0.1, "2027-01-20")
    assert row["usd"] == 40
    with pytest.raises(spending.SpendError):
        spending.drop(back, "nothing")
    for bad in ({"amount": "x", "currency": "EUR"}, {"amount": 3, "currency": "E1"}):
        with pytest.raises(spending.SpendError):
            spending.save([], bad, 1, "2027-01-15")


def test_the_sum_and_what_is_left():
    first, last = date(2027, 1, 14), date(2027, 1, 17)
    rows = add(add(add([], "200 flight", day="2026-12-01"), "50 dinner", day="2027-01-14"), "30 taxi", day="2027-01-15")
    s = spending.summary(rows, 580, first, last, date(2027, 1, 15))
    assert (s["total"], s["left"], s["today"], s["daily"], s["days_left"]) == (280, 300, 30, 40, 3)
    assert s["each"] == 110                                                # 330 were left this morning, for three days
    assert [k["kind"] for k in s["kinds"]] == ["moving", "food"]
    ahead = spending.summary(rows, 580, first, last, date(2026, 12, 20))
    assert ahead["daily"] is None and ahead["days_left"] == 4 and ahead["each"] == 75
    assert spending.summary(rows, 580, first, last, date(2027, 2, 1))["each"] is None
    assert spending.summary(rows, 100, first, last, date(2027, 1, 15))["left"] == -180


def test_a_cost_without_a_rate_is_not_hidden():
    rows = add([], "500 gift", rate=None)
    s = spending.summary(rows, 0, None, None, date(2027, 1, 15))
    assert s["total"] == 0 and s["unknown"] == 1 and rows[0]["usd"] is None


def test_the_table_is_safe_for_a_spreadsheet():
    rows = spending.save([], {"amount": 5, "currency": "USD", "what": '=HYPERLINK("x")'}, 1, "2027-01-15")[0]
    got = list(csv.reader(io.StringIO(spending.table(rows))))
    assert got[1] == ["2027-01-15", '\'=HYPERLINK("x")', "Other", "5.00", "USD", "5.00"]


def test_damaged_rows_are_left_out_and_the_chat_gets_sums_only():
    assert spending.clean([{"id": "a", "amount": -1}, "x", {"amount": 3}, {"id": "b", "amount": 3, "usd": True, "kind": "zzz", "date": "?"}]) == [
        {"id": "b", "date": "", "amount": 3.0, "currency": "USD", "usd": None, "what": "", "kind": "other"}]
    trip = trips.Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 1, "lon": 1, "budget": "900", "spent": add([], "50 secret dinner")})
    said = trips.trip_context(trip)
    assert "Spent on this trip so far: $50 of a budget of $900 (food and drink $50)" in said and "secret" not in said
    assert trips.Trip.from_dict({"destination": "x", "city": "", "country": "", "country_code": "", "lat": 0, "lon": 0, "budget": "lots", "spent": 3}).budget == 0


def test_written_down_in_the_window(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "trips.json")
    world = make_world(tmp_path)
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    desk = _desk(world, data)

    async def rate(code):
        return {"EUR": 0.8, "USD": 1.0}.get(code)

    async def country(code):
        return {"currency_code": "EUR"}
    desk.weather.get_usd_exchange_rate, desk._country = rate, country
    trip = trips.save_trip(desk.uid, trips.Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 1, "lon": 1}))
    got = ask(desk, "spent_add", id=trip.id, text="8 lunch")["data"]
    assert got["total"] == 10 and got["added"]["currency"] == "EUR"
    assert ask(desk, "spent_budget", id=trip.id, budget="$100")["data"]["left"] == 90
    assert "Write the budget" in ask(desk, "spent_budget", id=trip.id, budget="lots")["error"]
    assert ask(desk, "trip", id=trip.id)["data"]["spent"]["rows"][0]["what"] == "Lunch"
    assert "Lunch" in ask(desk, "spent_table", id=trip.id)["data"]["text"]
    assert ask(desk, "spent_remove", id=trip.id, cost=got["id"])["data"]["rows"] == []
    assert ask(desk, "spent_budget", id=trip.id, budget="")["data"]["budget"] == 0
    assert not ask(desk, "spent_table", id=trip.id)["ok"]
