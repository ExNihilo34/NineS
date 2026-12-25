"""What docs/PHONE_API.md promises to every phone app: fields may be added, none may go or change its name.

A phone app is installed on its own and may be older than NineS. If a test here fails, put the field back; do not change the test."""
import json
import re
from pathlib import Path

import pytest

from services import phrases, spending, trip as trips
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

    async def country(code):
        return {"currency_code": "EUR", "usd_to_local_rate": 0.93, "emergency_number": "112"}
    world.desk._country = country
    yield world
    phrases.disable()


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
