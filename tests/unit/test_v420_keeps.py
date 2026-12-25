"""NineS 4.2.0: places kept for later: the file, the list, and where they come back."""
import json
import re
from types import SimpleNamespace

import pytest

from services import keeps
from services.trip import KEPT, Trip, TripPlanner, _kept_place

TILES = {"name": "Museu do Azulejo", "category": "Museum", "lat": 38.7249, "lon": -9.1139, "maps": "https://maps.example/x", "directions": "file:///c:/x"}
MARKET = {"name": "Nishiki Market", "lat": 35.0050, "lon": 135.7649}
ALFAMA = (38.7115, -9.1300)


@pytest.fixture()
def store(tmp_path):
    keeps.enable(tmp_path / "keeps.json")
    yield tmp_path / "keeps.json"
    keeps.disable()


def test_a_place_is_kept_once_and_comes_back_with_its_note(store):
    row = keeps.keep(TILES)
    assert row["maps"] == TILES["maps"] and row["directions"] == ""        # only real web addresses are kept
    keeps.change(row["id"], note="  closed on\nMondays ")
    assert keeps.keep(TILES)["note"] == "closed on Mondays" and len(keeps.latest()) == 1
    keeps.drop(row["id"])
    assert keeps.latest() == []
    assert keeps.keep(TILES)["note"] == "closed on Mondays"
    keeps.drop(row["id"])
    assert keeps.restore()["name"] == TILES["name"]
    with pytest.raises(keeps.KeepError):
        keeps.restore()


def test_nothing_is_written_when_off_or_when_the_file_is_broken(tmp_path):
    keeps.disable()
    with pytest.raises(keeps.KeepError):
        keeps.keep(TILES)
    file = tmp_path / "keeps.json"
    file.write_text("{ half a file", encoding="utf-8")
    keeps.enable(file)
    try:
        assert keeps.latest() == [] and keeps.for_prompt(*ALFAMA) == ""
        with pytest.raises(keeps.KeepError):
            keeps.keep(TILES)
        assert file.read_text(encoding="utf-8") == "{ half a file"
    finally:
        keeps.disable()


@pytest.mark.parametrize("bad", [{}, {"name": "X"}, {"name": "X", "lat": 0, "lon": 0}, {"name": "X", "lat": 99, "lon": 5}, {"name": " ", "lat": 1, "lon": 1},
                                 {"name": "X", "lat": "nan", "lon": 5}])
def test_a_place_without_a_spot_is_refused(store, bad):
    with pytest.raises(keeps.KeepError):
        keeps.keep(bad)
    assert not store.exists()


def test_the_list_reads_close_by_then_trips_then_been_there(store):
    for place in (MARKET, TILES, {"name": "Far Diner", "lat": 40.0, "lon": -100.0}, {"name": "Old Cafe", "lat": 38.712, "lon": -9.13}):
        keeps.keep(place)
    keeps.change(keeps.key("Old Cafe", 38.712, -9.13), been=True)
    rows = keeps.grouped(ALFAMA, [("Kyoto", 35.0116, 135.7681)])
    assert [(r["name"], r["group"]) for r in rows] == [("Museu do Azulejo", "Close by"), ("Nishiki Market", "For Kyoto"),
                                                       ("Far Diner", "Farther away"), ("Old Cafe", "Been there")]
    assert all(r["miles"] is None for r in keeps.grouped(None, []))
    said = keeps.for_prompt(*ALFAMA)
    assert "Azulejo" in said and "Old Cafe" not in said and "Nishiki" not in said


def test_a_plan_is_told_what_was_kept(store):
    keeps.keep(MARKET)
    keeps.change(keeps.key(MARKET["name"], MARKET["lat"], MARKET["lon"]), note="go hungry")
    trip = Trip(destination="Kyoto", city="Kyoto", country="Japan", country_code="JP", lat=35.0116, lon=135.7681)
    trip.places = [_kept_place(p) for p in keeps.near(trip.lat, trip.lon, keeps.TRIP_MILES)]
    prompt = TripPlanner._itinerary_prompt(SimpleNamespace(_event_searches=lambda t: []), trip, None, None, "", "")
    assert "P1 Nishiki Market" in prompt and "go hungry" in prompt and f"'{KEPT}'" in prompt


def test_the_shared_room_never_hears_of_them():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    for file in ("bot.py", "services/roundtable.py", "services/meeting.py", "services/partners.py"):
        assert not re.search(r"import .*\bkeeps\b|\bkeeps\.(near|latest|grouped|for_prompt)", (root / file).read_text(encoding="utf-8")), file


def test_the_saved_list_is_there_while_nines_is_off(store):
    from desktop import saved
    keeps.keep(TILES)
    got = saved.answer(store.parent, "keeps", {})
    assert got["saved"] and got["data"]["places"][0]["group"] == "Everywhere"
    json.dumps(got)
