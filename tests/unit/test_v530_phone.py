"""NineS 5.3.0: the iPhone page: today's plan, costs, notes and seen stops, and what it must never do."""
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from services import trip as trips
from services.phone import Phone, PhoneError
from services.trip import Trip
from tests.support_v2 import UID, config, run
from tests.unit.test_v300_desk import _desk, make_world

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "test-token-phone"
HEAD = {"X-NineS-Token": TOKEN}
TODAY = date.today()


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "data" / "trips.json")
    w = make_world(tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    w.desk = _desk(w, tmp_path / "data")

    async def even(code):
        return 1.0
    w.desk.weather.get_usd_exchange_rate = even
    w.phone = Phone(w.desk, tmp_path)
    w.tmp = tmp_path
    return w


def _trip(**more):
    label = f"{TODAY:%a %b} {TODAY.day}"
    t = Trip(destination="Lisbon, Portugal", city="Lisbon", country="Portugal", country_code="PT", lat=38.71, lon=-9.13, start=TODAY.isoformat(),
             end=(TODAY + timedelta(days=2)).isoformat(), itinerary=f"**{label} · Hills and tiles**\n🌅 Morning: [Miradouro da Graça](https://www.google.com/maps/search/?api=1&query=Miradouro+38.716600,-9.131000)",
             places=[{"name": "Miradouro da Graça", "lat": 38.7166, "lon": -9.131}], **more)
    return trips.save_trip(UID, t)


async def at_place(world, lat, lon, hood, when=None):
    return await world.storage.upsert_location(user_id=UID, latitude=lat, longitude=lon, neighborhood=hood, city="Lisbon", region="", country="Portugal",
                                               country_code="PT", formatted_address="Rua 1", source="gps", recorded_at=when)


def _client(world, phone=True):
    from fastapi.testclient import TestClient
    from web.server import create_tracker_app
    cfg = config(world.tmp, db_path=world.tmp / "nines.db", tracker_secret_token=TOKEN)
    return TestClient(create_tracker_app(cfg, world.storage, None, world.desk.weather, phone=(lambda: world.phone) if phone else None))


def item(**more):
    return {"key": "k" * 8 + str(time.time_ns()), "at": time.time(), **more}


def test_a_booking_shows_without_its_code_and_nothing_tells_where_the_traveler_is(world):
    _trip(bookings=[{"id": "b1", "kind": "stay", "title": "Casa do Largo", "date": TODAY.isoformat(), "time": "15:00", "code": "SECRET99", "note": "door 4411", "place": "Largo 1"}])
    run(at_place(world, 38.7112, -9.1301, "Alfama"))
    seen = _client(world).get("/api/app/summary", headers=HEAD).json()
    assert seen["today"]["booked"][0]["name"] == "Casa do Largo" and seen["today"]["booked"][0]["at"] == "3:00 PM"
    text = json.dumps(seen)
    assert "SECRET99" not in text and "4411" not in text and "38.71120" not in text and "38.7112" not in text


def test_a_cost_is_written_once_even_when_the_phone_sends_it_twice(world):
    _trip()
    client, one = _client(world), item(text="12.50 USD lunch")
    first, second = (client.post("/api/app/cost", headers=HEAD, json=one).json() for _ in range(2))
    assert not first["again"] and second["again"] and second["said"] == first["said"] and "12.50 USD" in first["said"]
    assert [r["amount"] for r in trips.list_trips(UID)[0].spent] == [12.5]
    world.phone = Phone(world.desk, world.tmp)              # NineS was restarted in between
    assert client.post("/api/app/cost", headers=HEAD, json=one).json()["again"]
    assert len(trips.list_trips(UID)[0].spent) == 1


def test_a_cost_sent_late_belongs_to_the_day_it_was_written(world):
    _trip()
    run(world.phone.write("cost", {**item(text="8 USD tram"), "at": time.time() - 86400}))
    assert trips.list_trips(UID)[0].spent[0]["date"] == (TODAY - timedelta(days=1)).isoformat()


def test_a_note_sent_late_goes_to_the_stop_it_was_written_at(world):
    now = time.time()
    run(at_place(world, 38.7112, -9.1301, "Alfama", now - 9000))
    run(at_place(world, 38.7112, -9.1301, "Alfama", now - 7000))
    run(at_place(world, 38.7000, -9.2000, "Belém", now - 60))
    said = run(world.phone.write("note", {**item(text="The view", rating=5), "at": now - 6500}))["said"]
    row = run(world.storage.get_journal_entries(UID, since_ts=0, limit=5))[0]
    assert "Alfama" in said and row.neighborhood == "Alfama" and row.rating == 5 and abs(row.created_at - (now - 6500)) < 2


def test_a_note_without_a_known_stop_keeps_its_day(world):
    said = run(world.phone.write("note", {**item(text="On the plane"), "at": time.time() - 3 * 86400}))["said"]
    assert "on the day" in said


def test_a_stop_is_ticked_and_unticked(world):
    t = _trip()
    for been in (True, False):
        run(world.phone.write("been", item(trip=t.id, date=TODAY.isoformat(), name="Miradouro da Graça", been=been)))
        assert list(trips.list_trips(UID)[0].been.values()) == [been]


@pytest.mark.parametrize("what,params,words", [("cost", {"text": "lunch"}, "Write what it cost"), ("note", {"text": " "}, "Write something"),
                                               ("been", {"trip": "none", "name": "x", "date": "2026-01-01"}, "isn't saved"), ("restart", {}, "doesn't know")])
def test_what_cannot_be_used_is_said_and_not_remembered(world, what, params, words):
    _trip()
    one = item(**params)
    for _ in range(2):
        with pytest.raises(PhoneError, match=words):
            run(world.phone.write(what, one))


def test_the_door(world):
    _trip()
    client, ok = _client(world), item(text="1 USD gum")
    assert client.post("/api/app/cost", json=ok).status_code == 401
    assert client.post(f"/api/app/cost?token={TOKEN}", json=ok).status_code == 401           # a link alone cannot write
    assert client.post("/api/app/cost?user_id=99", headers=HEAD, json=ok).status_code == 403
    for other in ("restart", "trip_remove", "overview", "journal_add"):
        assert client.post(f"/api/app/{other}", headers=HEAD, json=ok).status_code == 404
    assert client.post("/api/app/note", headers=HEAD, json=item(text="x" * 30000)).status_code == 413
    assert client.post("/api/app/note", headers=HEAD, content=b"[1]").status_code == 400
    assert client.post("/api/app/cost", headers=HEAD, json=item(text="lunch")).json()["detail"].startswith("Write what it cost")
    assert _client(world, phone=False).post("/api/app/cost", headers=HEAD, json=ok).status_code == 404
    assert not trips.list_trips(UID)[0].spent
    codes = [client.post("/api/app/cost", headers=HEAD, json=item(text="lunch")).status_code for _ in range(61)]
    assert codes[-1] == 429


def test_the_kept_copy_has_no_secret_and_is_renewed_with_every_version(world):
    from nines import RUNTIME_VERSION
    client = _client(world)
    worker = client.get("/app/worker.js")
    assert worker.headers["service-worker-allowed"] == "/app" and f'"nines-{RUNTIME_VERSION}"' in worker.text and "{{" not in worker.text
    assert "/api/" not in worker.text and TOKEN not in worker.text and worker.headers["cache-control"] == "no-cache"
    page = client.get(f"/app?token={TOKEN}")
    assert TOKEN not in page.text and "frame-ancestors 'none'" in page.headers["content-security-policy"]


def test_every_icon_and_id_the_page_uses_is_there():
    html = (ROOT / "web" / "templates" / "app.html").read_text(encoding="utf-8")
    ids = set(re.findall(r'id="([\w-]+)"', html))
    used = set(re.findall(r'\$\("([\w-]+)"\)', html)) | {"i-" + n for n in re.findall(r'icon\("(\w+)"\)', html)} | set(re.findall(r'href="#([\w-]+)"', html))
    assert used <= ids and html.count("fetch(") == 1


@pytest.fixture
def book(tmp_path):
    from services import phrases
    phrases.enable(tmp_path / "data")
    yield phrases
    phrases.disable()


def test_the_phrasebook_comes_to_the_phone(world, book):
    _trip()
    row = {"said": "Thank you", "local": "Obrigado", "sound": "oh-bree-GAH-doo", "tip": ""}
    book.add([row], "Portugal", "PT", "Portuguese", "pt")
    client = _client(world)
    assert client.get("/api/app/phrases").status_code == 401 and _client(world, phone=False).get("/api/app/phrases", headers=HEAD).status_code == 404
    got = client.get("/api/app/phrases", headers=HEAD).json()
    assert got["places"][0]["code"] == "PT" and got["phrases"][0]["local"] == "Obrigado" and got["phrases"][0]["lang"] == "pt"


def test_one_sentence_at_a_time(world, book, monkeypatch):
    import asyncio
    _trip()
    asked = []

    async def write(sentences, country):
        asked.append(sentences)
        await asyncio.sleep(0.05)
        return "Portuguese", [{"said": s, "local": "Bom dia", "sound": "bong DEE-uh", "tip": ""} for s in sentences]

    async def silent(row):
        return None
    monkeypatch.setattr(world.agent, "write_phrases", write)
    monkeypatch.setattr(world.desk, "_sound_of", silent)

    async def both():
        return await asyncio.gather(*(world.phone.say({"text": "Good morning", "code": "PT", "country": "Portugal"}) for _ in range(2)), return_exceptions=True)
    first, second = run(both())
    assert first["phrases"][0]["id"] == first["id"] and isinstance(second, PhoneError) and asked == [["Good morning"]]
    run(world.phone.say({"text": "good morning", "code": "PT", "country": "Portugal"}))
    assert len(asked) == 1                                  # already in the book: nothing is asked twice
    with pytest.raises(PhoneError, match="What do you need"):
        run(world.phone.say({"text": "", "code": "PT", "country": "Portugal"}))
