"""NineS 5.0.0: one search over everything the traveler has."""
import pytest

from services import recall
from services import trip as trips
from tests.unit.test_v300_desk import _desk, ask, make_world

DATA = {
    "kept": [{"id": "k1", "name": "Café São Miguel", "note": "Ask for the window", "category": "Cafe", "address": "Rua A", "at": 50}],
    "entries": [{"title": "The tile museum", "body": "Two **hours** " + "and more " * 40 + "went by at the azulejo wall", "place": "Lisbon", "at": 100, "zone": "Europe/Lisbon"},
                {"title": "Rain", "body": "A museum day", "place": "Lisbon", "at": 200}],
    "stops": [{"place": "Alfama, Lisbon", "address": "Rua B", "arrived": 10}, {"place": "Alfama, Lisbon", "address": "Rua B", "arrived": 30}],
    "trips": [{"id": "t1", "title": "Lisbon, Portugal", "start": "2027-01-14", "interests": "tiles", "notes": ["one slow morning"],
               "bookings": [{"title": "Casa do Largo", "place": "Rua C", "code": "4417-209", "note": "", "date": "2027-01-14"}],
               "costs": [{"what": "Postcards", "amount": 19.0, "currency": "EUR", "date": "2027-01-15"}],
               "days": [{"title": "Hills", "label": "Fri", "date": "2027-01-15", "text": "Tram 28"}]}],
    "phrases": [{"said": "The bill, please", "local": "A conta, por favor", "sound": "ah KON-tah", "country": "Portugal"}],
    "turns": [{"role": "user", "text": "Where do people eat lunch?", "at": 1}, {"role": "assistant", "text": "Uphill, away from the square", "at": 2}]}


@pytest.mark.parametrize("asked,kind,page", [("sao miguel", "kept", "here"), ("4417", "booking", "trips"), ("postcards", "cost", "trips"), ("tram 28", "plan", "trips"),
                                             ("slow morning", "trip", "trips"), ("conta", "phrase", "toolkit"), ("uphill", "chat", "here"), ("alfama", "stop", "journal"),
                                             ("azulejo", "journal", "journal")])
def test_every_kind_is_found_and_knows_its_page(asked, kind, page):
    hits = recall.search(asked, DATA)
    assert hits[0]["kind"] == kind and hits[0]["go"][0] == page


def test_order_words_and_limits():
    assert [h["title"] for h in recall.search("museum", DATA)] == ["The tile museum", "Rain"]           # the title counts more than the date
    assert recall.search("museum zebra", DATA) == [] and recall.search("", DATA) == [] and recall.search("a", DATA) == [] and recall.search("*(", DATA) == []
    stop = recall.search("alfama", DATA)[0]
    assert stop["more"] == "2 times" and stop["at"] == 30
    many = {"stops": [{"place": f"Lisbon {n}", "address": "", "arrived": n} for n in range(50)], "trips": DATA["trips"]}
    hits = recall.search("lisbon", many)
    assert sum(h["kind"] == "stop" for h in hits) == recall.EACH and any(h["kind"] == "trip" for h in hits)


def test_the_found_words_are_shown():
    detail = recall.search("azulejo", DATA)[0]["detail"]
    assert "azulejo" in detail and len(detail) <= 112 and detail.startswith("…") and "*" not in detail


def test_through_the_desk(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "trips.json")
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    desk = _desk(make_world(tmp_path), data)
    trips.save_trip(desk.uid, trips.Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 1, "lon": 1,
                                                    "spent": [{"id": "a", "amount": 5, "currency": "EUR", "usd": 6, "what": "Ginjinha", "kind": "food", "date": "2027-01-15"}]}))
    hits = ask(desk, "recall", q="ginj")["data"]["hits"]
    assert [(h["kind"], h["more"]) for h in hits] == [("cost", "5.00 EUR")]
    assert ask(desk, "recall", q=" ")["data"]["hits"] == []


def test_without_the_engine(tmp_path):
    from desktop import saved
    from tests.unit.test_v3140_at_once import _home
    _home(tmp_path, "JP")
    got = saved.answer(tmp_path, "recall", {"q": "zzzz"})
    assert got["ok"] and got["data"]["hits"] == []


@pytest.mark.parametrize("label,start,want", [("Thu Jan 14", "2027-01-14", "2027-01-14"), ("Friday, January 1", "2026-12-30", "2027-01-01"), ("Day 2", "2027-01-14", "2027-01-15"),
                                              ("Thu Jan 14", "", ""), ("Thu Jul 14", "2027-01-14", "")])
def test_a_saved_plan_knows_its_dates_without_the_engine(label, start, want):
    from desktop import saved
    assert saved._date_of(label, start) == want
