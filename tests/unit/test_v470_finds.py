"""NineS 4.7.0: the last answers to a search are there at once, and still there when no service answers."""
import json
import time
from types import SimpleNamespace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from desktop import saved
from services import finds
from services.location import NearbyPlace
from tests.support_v2 import add_point, make_world, run
from tests.unit.test_v300_desk import _desk, ask
from tests.unit.test_v3140_at_once import _home

HERE = (38.7120, -9.1300)


def place(name, lat, lon, **more):
    return {"key": name, "name": name, "lat": lat, "lon": lon, "miles": 0.1, "walk": 2, "open": True, "hours": "Open until 7 PM", **more}


def answer(*places, where="Alfama", elsewhere=False):
    return {"what": "Cafe", "where": where, "lat": HERE[0], "lon": HERE[1], "elsewhere": elsewhere, "places": list(places)}


@pytest.fixture
def file(tmp_path):
    finds.enable(tmp_path / "finds.json")
    yield tmp_path / "finds.json"
    finds.disable()


NEAR, FAR = place("Near", 38.7121, -9.1300), place("Far", 38.7150, -9.1300)


def test_the_same_question_from_the_same_spot(file):
    finds.remember(answer(NEAR, FAR), "cafe", "", False, ["Mo-Su 08:00-19:00", ""], "Europe/Lisbon")
    noon = datetime(2027, 1, 14, 12, 0, tzinfo=ZoneInfo("Europe/Lisbon"))
    got = finds.recall(" Cafe ", "", False, HERE, clock=noon)
    assert got["old"] and [p["name"] for p in got["places"]] == ["Near", "Far"] and got["places"][0]["open"] is True
    assert "raw_hours" not in got["places"][0]
    # From the other end of the street the distances and the order are new.
    moved = finds.recall("cafe", "", False, (38.7149, -9.1300), clock=noon)
    assert [p["name"] for p in moved["places"]] == ["Far", "Near"] and moved["places"][1]["walk"] == 4
    assert finds.recall("cafe", "", False, (38.7300, -9.1300)) is None and finds.recall("cafe", "", False, None) is None
    assert finds.recall("bar", "", False, HERE) is None and finds.recall("cafe", "", True, HERE) is None


def test_yesterdays_open_is_not_todays(file):
    finds.remember(answer(NEAR, FAR), "cafe", "", True, ["Mo-Su 08:00-19:00", ""], "Europe/Lisbon")
    night = datetime(2027, 1, 14, 23, 0, tzinfo=ZoneInfo("Europe/Lisbon"))
    got = finds.recall("cafe", "", True, HERE, clock=night)
    assert [(p["name"], p["open"]) for p in got["places"]] == [("Far", None)]
    rows = json.loads(file.read_text(encoding="utf-8"))
    rows[0]["zone"] = ""
    file.write_text(json.dumps(rows), encoding="utf-8")
    first = finds.recall("cafe", "", True, HERE)["places"][0]
    assert first["open"] is None and first["hours"] == "Mo-Su 08:00-19:00"


def test_hours_once_known_are_not_lost(file):
    finds.remember(answer(NEAR), "cafe", "", False, ["Mo-Su 08:00-19:00"])
    finds.remember(answer(NEAR, FAR), "cafe", "", False, ["", ""])
    assert [p["hours"] for p in finds.recall("cafe", "", False, HERE)["places"]] == ["Mo-Su 08:00-19:00", ""]


def test_a_named_place_does_not_need_the_phone(file):
    finds.remember(answer(NEAR, where="Porto", elsewhere=True), "cafe", "Porto", False, [""])
    got = finds.recall("cafe", "porto", False, None)
    assert got["where"] == "Porto" and got["places"][0]["miles"] == 0.1


def test_old_empty_and_damaged(file):
    finds.remember(answer(), "cafe", "", False, [])
    assert finds.recent() == [] and not file.exists()
    finds.remember(answer(NEAR), "cafe", "", False, [""], now=time.time() - 31 * 86400)
    assert finds.recall("cafe", "", False, HERE) is None
    for n in range(finds.MOST + 5):
        finds.remember(answer(NEAR), f"kind {n}", "", False, [""])
    assert len(json.loads(file.read_text(encoding="utf-8"))) == finds.MOST and finds.recent()[0]["what"] == f"kind {finds.MOST + 4}"
    finds.forget()
    assert finds.recent() == []
    for junk in ("{", "{}", '[1, {"places": 3}]'):
        file.write_text(junk, encoding="utf-8")
        assert finds.recall("cafe", "", False, HERE) is None


def test_the_window_has_them_while_nines_is_off(file):
    _home(file.parent, "JP")
    finds.remember(answer(NEAR, where="Porto", elsewhere=True), "cafe", "Porto", False, [""])
    assert saved.answer(file.parent, "nearby", {"what": "cafe", "place": "Porto"})["data"]["places"][0]["name"] == "Near"
    assert saved.answer(file.parent, "nearby", {"what": "bar", "place": "Porto"}) is None
    assert saved.answer(file.parent, "finds", {})["data"]["recent"][0]["place"] == "Porto"


def test_the_link_remembers_and_answers_when_the_services_fail(file, tmp_path):
    world = make_world(tmp_path)
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    desk = _desk(world, data)
    run(add_point(world.storage, lat=HERE[0], lon=HERE[1], when=time.time()))
    found = NearbyPlace(name="Near", category="Cafe", distance_meters=11, distance_miles=0.01, walk_minutes=1, address="Rua 1", rating=None, user_ratings_total=None,
                        open_now=None, maps_url="https://maps.example", latitude=38.7121, longitude=-9.13, hours="Mo-Su 00:00-24:00")

    async def works(*a, **k):
        return [found]

    async def fails(*a, **k):
        raise RuntimeError("down")
    desk.location = SimpleNamespace(find_nearby_places=works, google_maps_api_key=None)
    first = ask(desk, "nearby", what="cafe")
    assert first["ok"], first
    desk.location.find_nearby_places = fails
    assert ask(desk, "nearby", what="cafe")["ok"] is False
    last = ask(desk, "nearby_last", what="cafe")["data"]
    assert last["old"] and last["places"][0]["name"] == "Near"
    assert ask(desk, "nearby_last", what="bar")["data"] == {}
    assert len(ask(desk, "finds")["data"]["recent"]) == 1 and ask(desk, "finds", forget=True)["data"]["recent"] == []


def test_off_until_switched_on(tmp_path):
    finds.disable()
    finds.remember(answer(NEAR), "cafe", "", False, [""])
    assert finds.recall("cafe", "", False, HERE) is None and list(tmp_path.iterdir()) == []
