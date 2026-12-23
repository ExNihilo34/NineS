"""NineS 3.7.0: the "get ready" list of a trip, and "open now" that means it."""
from services import checklist, trip as trips
from services.desk import open_first
from services.trip import Trip, trip_heads_up


def test_the_starter_list_fits_the_destination():
    abroad, home = checklist.starter("PT"), checklist.starter("US")
    words = " ".join(i["text"] for i in abroad)
    assert "passport" in words and "Type C / F" in words and "travel.state.gov" in words
    assert "passport" not in " ".join(i["text"] for i in home) and len(home) >= 6
    assert "adapter" not in " ".join(i["text"] for i in checklist.starter("CO"))      # American plugs fit there
    assert [i["by"] for i in abroad] == sorted((i["by"] for i in abroad), reverse=True) and len(abroad) < checklist.MAX_ITEMS


def test_changing_the_list():
    items = checklist.change([], "add", "  Feed   the cat ")
    assert items == [{"text": "Feed the cat", "done": False, "by": 1}]
    assert checklist.change(items, "add", "feed the CAT") is None and checklist.change(items, "tick", "dog") is None
    done = checklist.change(items, "tick", "Feed the cat")
    assert checklist.ready(done) == [1, 1] and checklist.ready(items) == [0, 1]
    assert checklist.change(done, "remove", "Feed the cat") == []
    full = [{"text": str(n), "done": False, "by": 1} for n in range(checklist.MAX_ITEMS)]
    assert checklist.change(full, "add", "one more") is None


def test_the_countdown_note_says_what_is_left():
    t = Trip("Lisbon", "Lisbon", "Portugal", "PT", 38.7, -9.1, start="2027-01-14", end="2027-01-17")
    assert "on your list" not in trip_heads_up(t, 7)
    t.todo = [{"text": "Pack", "done": False, "by": 1}, {"text": "Passport", "done": False, "by": 60}, {"text": "Bank", "done": True, "by": 7}]
    assert "2 things left on your list: Passport; Pack" in trip_heads_up(t, 7)
    t.todo = [{"text": "Bank", "done": True, "by": 7}]
    assert "Everything on your list is done" in trip_heads_up(t, 7)


def test_a_damaged_list_does_not_lose_the_trip(tmp_path, monkeypatch):
    raw = {"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 1, "lon": 2}
    assert Trip.from_dict(raw).todo == []
    t = Trip.from_dict({**raw, "todo": ["x", {"text": ""}, {"text": "Pack", "by": True}, {"text": "Go", "by": 9999, "done": 1}]})
    assert t.todo == [{"text": "Pack", "done": False, "by": 1}, {"text": "Go", "done": True, "by": 1}]
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "trips.json")
    saved = trips.save_trip(5, Trip.from_dict(raw))
    trips.update_trip(5, saved.id, todo=checklist.starter("PT"))
    trips.add_note(5, saved.id, "slow mornings")
    again = trips.list_trips(5)[0]
    assert len(again.todo) > 8 and again.notes == ["slow mornings"]


def test_open_now_never_lists_a_closed_place():
    rows = [{"name": "a", "open": False, "hours": "Opens at 9 AM"}, {"name": "b", "open": None, "hours": ""}, {"name": "c", "open": True, "hours": "Open until 4 AM"}]
    got = open_first(rows)
    assert [p["name"] for p in got] == ["c", "b"] and got[1]["hours"] == "Hours not known"
