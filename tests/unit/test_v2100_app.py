"""NineS 2.10.0: the NineS app for the iPhone home screen (/app, its manifest and icons, /api/app/summary)."""
from __future__ import annotations

import json
import re
import struct
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from services import trip as trips
from services.storage import CompanionStorage
from services.trip import Trip
from tests.support_v2 import UID, Weather, command, config, interaction, make_world, run

TOKEN = "test-token-app"
ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "web" / "templates" / "app.html"
TODAY = date.today()


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "data" / "trips.json")


def _client(tmp_path, with_place=False):
    from fastapi.testclient import TestClient
    from web.server import create_tracker_app
    storage = CompanionStorage(tmp_path / "t.db")
    run(storage.init_db())
    if with_place:
        run(storage.upsert_location(
            user_id=UID, latitude=38.7223, longitude=-9.1393, neighborhood="Baixa", city="Lisbon", region="",
            country="Portugal", country_code="PT", formatted_address="Rua Augusta 1, Lisbon", accuracy_m=10.0,
            source="gps", dwell_minutes_threshold=15, dwell_radius_meters=120.0, recorded_at=time.time() - 600,
        ))
    app = create_tracker_app(config(tmp_path, db_path=tmp_path / "t.db", tracker_secret_token=TOKEN), storage, None, Weather())
    return TestClient(app)


def _trip(city, country, cc, start=None, end=None, **more):
    return Trip(destination=f"{city}, {country}", city=city, country=country, country_code=cc, lat=1.0, lon=2.0,
                start=start, end=end, **more)


def test_the_app_page_is_served_without_secrets_and_never_cached(tmp_path):
    r = _client(tmp_path).get(f"/app?user_id={UID}&token={TOKEN}")
    assert r.status_code == 200 and TOKEN not in r.text and "<title>NineS</title>" in r.text
    assert r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"


def test_the_page_is_an_installable_home_screen_app():
    html = PAGE.read_text(encoding="utf-8")
    for tag in ('rel="manifest"', 'rel="apple-touch-icon"', "apple-mobile-web-app-capable", "viewport-fit=cover"):
        assert tag in html
    assert "innerHTML" not in html and "eval(" not in html              # server text is never run as HTML
    assert not re.search(r"""(src|href)=["']https?://""", html)         # nothing loaded from outside
    assert "?token=" not in html                                         # the token travels in a header
    for word in ("Here", "Trips", "Status", "Brief me here", "Check in", "Add to Home Screen", "Forget this link"):
        assert word in html


def test_manifest_has_no_start_url_so_the_private_link_comes_along(tmp_path):
    r = _client(tmp_path).get("/app/manifest.webmanifest")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/manifest+json")
    m = r.json()
    assert "start_url" not in m and m["display"] == "standalone" and m["scope"] == "/app"
    assert {i["sizes"] for i in m["icons"]} == {"180x180", "512x512"}
    assert TOKEN not in json.dumps(m)


@pytest.mark.parametrize("size", [180, 512])
def test_icons_are_real_pngs_of_the_right_size(tmp_path, size):
    r = _client(tmp_path).get(f"/app/icon-{size}.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", r.content[16:24]) == (size, size)


def test_only_the_icons_are_served_from_the_static_folder(tmp_path):
    client = _client(tmp_path)
    for name in ("..%2F..%2F.env", "icon-999.png", "server.py"):
        assert client.get(f"/app/{name}").status_code == 404


def test_summary_needs_the_private_link(tmp_path):
    client = _client(tmp_path)
    assert client.get("/api/app/summary").status_code == 401
    assert client.get("/api/app/summary", headers={"X-NineS-Token": "wrong"}).status_code == 401
    assert client.get("/api/app/summary?user_id=99", headers={"X-NineS-Token": TOKEN}).status_code == 403


def test_summary_without_anything_saved(tmp_path):
    data = _client(tmp_path).get("/api/app/summary", headers={"X-NineS-Token": TOKEN}).json()
    assert data == {"here": None, "trips": []}


def test_summary_gives_place_names_and_trips_but_never_coordinates(tmp_path):
    soon = _trip("Tokyo", "Japan", "JP", (TODAY + timedelta(days=10)).isoformat(), (TODAY + timedelta(days=17)).isoformat(),
                 notes=["buy a SIM"], itinerary="Day 1: Shibuya")
    old = _trip("Berlin", "Germany", "DE", (TODAY - timedelta(days=40)).isoformat(), (TODAY - timedelta(days=35)).isoformat())
    trips.save_trip(UID, old)
    trips.save_trip(UID, soon)
    data = _client(tmp_path, with_place=True).get(f"/api/app/summary?user_id={UID}", headers={"X-NineS-Token": TOKEN}).json()
    assert data["here"]["place"] == "Baixa, Lisbon" and data["here"]["country"] == "Portugal"
    assert 9 <= data["here"]["minutes_ago"] <= 11
    first, second = data["trips"]
    assert first["title"] == "Tokyo, Japan" and first["state"] == "upcoming" and first["countdown"] == "in 10 days"
    assert first["focus"] is True and first["notes"] == 1 and first["planned"] is True
    assert second["title"] == "Berlin, Germany" and second["state"] == "past" and second["focus"] is False
    text = json.dumps(data)
    assert "38.72" not in text and "Rua Augusta" not in text and '"lat"' not in text


def test_tracker_message_has_an_iphone_app_button(tmp_path):
    world = make_world(tmp_path, public_tracker_url="https://example.test", tracker_secret_token=TOKEN)
    inter, _ = interaction()
    sent = {}

    async def send_message(content=None, **kwargs):
        sent.update(kwargs, content=content)

    inter.response.send_message = send_message
    run(command(world, "tracker").callback(inter))
    buttons = {b.label: b.url for b in sent["view"].children}
    assert buttons["iPhone app"].startswith("https://example.test/app?user_id=")
    assert "Add to Home Screen" in sent["content"] and len(sent["content"]) < 2000
