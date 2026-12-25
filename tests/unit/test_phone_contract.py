"""What docs/PHONE_API.md promises to every phone app: fields may be added, none may go or change its name.

A phone app is installed on its own and may be older than NineS. If a test here fails, put the field back; do not change the test."""
import json
import re
from types import SimpleNamespace

import pytest

from services import keeps, phrases, spending, trip as trips
from tests.support_v2 import UID, run
from tests.unit.test_v530_phone import HEAD, ROOT, TODAY, _client, _trip, at_place, item, world  # noqa: F401

DOC = (ROOT / "docs" / "PHONE_API.md").read_text(encoding="utf-8")
SAMPLES = [json.loads(block) for block in re.findall(r"```json\n(.+?)```", DOC, re.S)]


def shape(sample, real, path=""):
    """Every field of the sample is in the real answer, with the same kind of value."""
    if isinstance(sample, dict):
        assert isinstance(real, dict), path
        for key, value in sample.items():
            assert key in real, f"{path}.{key} is gone"
            shape(value, real[key], f"{path}.{key}")
    elif isinstance(sample, list):
        assert isinstance(real, list) and real, f"{path} is empty here, so nothing was checked"
        shape(sample[0], real[0], path + "[0]")
    elif isinstance(sample, bool) or isinstance(sample, str):
        assert type(real) is type(sample), path
    else:
        assert isinstance(real, (int, float)) and not isinstance(real, bool), path


@pytest.fixture
def full(world, tmp_path):                                                    # noqa: F811
    _trip(budget=900.0, spent=[{"id": "s1", "what": "Breakfast", "amount": 6.4, "currency": "EUR", "usd": 7.44, "date": TODAY.isoformat(), "kind": "food"}],
          bookings=[{"id": "b1", "kind": "table", "title": "Dinner with fado", "date": TODAY.isoformat(), "time": "20:30", "place": "Rua dos Remédios", "code": "SECRET-7"}])
    run(at_place(world, 38.71, -9.13, "Alfama"))
    phrases.enable(tmp_path / "data")
    keeps.enable(tmp_path / "data" / "keeps.json")
    keeps.keep({"name": "Tile Museum", "category": "Museum", "lat": 38.7249, "lon": -9.1139})

    async def country(code):
        return {"currency_code": "EUR", "usd_to_local_rate": 0.93, "emergency_number": "112"}
    world.desk._country = country
    yield world
    phrases.disable()
    keeps.disable()


def test_the_first_screen_has_every_field_it_promises(full):
    got = _client(full).get("/api/app/summary", headers=HEAD)
    assert got.status_code == 200
    shape(SAMPLES[0], got.json())
    assert "SECRET-7" not in got.text and "38.71," not in json.dumps(got.json()["here"])


def test_the_phrasebook_has_every_field_it_promises(full):
    phrases.add([{"said": "Hello", "local": "Olá", "sound": "oh-LAH", "tip": ""}], "Portugal", "PT", "Portuguese", "pt")
    got = _client(full).get("/api/app/phrases", headers=HEAD).json()
    shape(SAMPLES[1], got)


def test_writing_answers_the_way_it_promises(full):
    client = _client(full)
    cost = item(text="12.50 lunch")
    first, again = client.post("/api/app/cost", headers=HEAD, json=cost).json(), client.post("/api/app/cost", headers=HEAD, json=cost).json()
    assert first["ok"] is True and first["again"] is False and first["said"].startswith("Lunch: 12.50 EUR") and again == {**first, "again": True}
    t = trips.list_trips(UID)[0]
    seen = client.post("/api/app/been", headers=HEAD, json=item(trip=t.id, date=TODAY.isoformat(), name="Miradouro da Graça", been=True))
    note = client.post("/api/app/note", headers=HEAD, json=item(text="Quiet up here", rating=5))
    assert seen.status_code == note.status_code == 200 and {"ok", "again", "said"} <= set(note.json())
    assert client.post("/api/app/cost", headers=HEAD, json=item(text="lunch")).status_code == 422


def test_a_wrong_link_is_told_apart_from_a_right_one(full):
    client = _client(full)
    assert client.get("/health", headers={"X-NineS-Token": "wrong"}).json() == {"ok": True}
    assert client.get("/health", headers=HEAD).json()["status"]
    assert client.get("/api/app/summary").status_code == 401


def test_the_paper_names_every_kind_and_state():
    from services import bookings
    assert all(f"`{kind}`" in DOC for kind in bookings.KINDS)
    assert spending.KINDS and all(f"`{s}`" in DOC for s in ("now", "upcoming", "past", "undated"))


class Cafe:
    name, category, latitude, longitude, distance_miles, walk_minutes, address = "Quiosque", "Cafe", 38.7121, -9.1301, 0.04, 1, "Largo 1"
    emergency_room = wheelchair = dogs_allowed = open_now = None
    rating, user_ratings_total, price_level, hours, maps_url, directions_url = 0, 0, "", "", "", ""


def test_places_around_have_every_field_they_promise(full):
    asked = []

    async def around(lat, lon, **more):
        asked.append((lat, lon, more["category"]))
        return [Cafe()]
    full.desk.location = SimpleNamespace(find_nearby_places=around)
    got = _client(full).post("/api/app/near", headers=HEAD, json={"what": "cafe", "lat": 38.7118, "lon": -9.13})
    assert got.status_code == 200 and asked == [(38.7118, -9.13, "cafe")]
    sample = {**SAMPLES[2], "places": [{k: v for k, v in SAMPLES[2]["places"][0].items() if k != "open"}]}       # open may be null
    shape(sample, got.json())
    assert got.json()["places"][0]["open"] is None and got.json()["places"][0]["kept"] is False


def test_a_search_does_not_move_the_traveler(full):
    async def around(lat, lon, **more):
        return [Cafe()]
    full.desk.location = SimpleNamespace(find_nearby_places=around)
    before = run(full.storage.get_user_state(UID))
    client = _client(full)
    client.post("/api/app/near", headers=HEAD, json={"what": "cafe", "lat": 48.0, "lon": 2.0})
    after = run(full.storage.get_user_state(UID))
    assert (after.latitude, after.longitude, after.updated_at) == (before.latitude, before.longitude, before.updated_at)
    assert client.post("/api/app/near", json={"what": "cafe"}).status_code == 401
    assert client.post("/api/app/near", headers=HEAD, json={"what": ""}).status_code == 422
    assert client.post("/api/app/near", headers=HEAD, json={"what": "cafe", "lat": "x", "lon": 2}).status_code == 422


def test_a_place_is_kept_once_and_can_be_taken_off(full):
    client = _client(full)
    keep = item(place={"name": "Quiosque", "kind": "Cafe", "lat": 38.7121, "lon": -9.1301})
    assert client.post("/api/app/keep", headers=HEAD, json=keep).json()["said"] == "Kept: Quiosque"
    assert client.post("/api/app/keep", headers=HEAD, json=keep).json()["again"] is True
    mine = client.get("/api/app/summary", headers=HEAD).json()["kept"]
    assert [p["name"] for p in mine] == ["Quiosque", "Tile Museum"]
    assert client.post("/api/app/keep", headers=HEAD, json=item(keep=False, id=mine[0]["id"])).json()["said"] == "Off your list: Quiosque"
    assert [p["name"] for p in client.get("/api/app/summary", headers=HEAD).json()["kept"]] == ["Tile Museum"]
    assert client.post("/api/app/keep", headers=HEAD, json=item(place={"name": "Nowhere"})).status_code == 422
