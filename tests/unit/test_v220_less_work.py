"""NineS 2.2.0: less wasted work on every location ping, a pause after a failed weather lookup, a clearer
/tracker message with a button, and two start-up warnings about voice calls kept out of the log."""
from __future__ import annotations

import asyncio
import logging
import time

import bot as bot_module
from services import weather_currency as wc
from services.location import GeoPlace
from services.storage import CompanionStorage
from tests.support_v2 import UID, Weather, command, config, interaction, make_world, run

TOKEN = "x" * 40


class Map:
    async def reverse_geocode(self, lat, lon):
        return GeoPlace(latitude=lat, longitude=lon, neighborhood="Downtown", city="Seattle", region="WA",
                        country="United States", country_code="US", formatted_address="1 Main St")


def _client(tmp_path):
    from fastapi.testclient import TestClient
    from web.server import create_tracker_app
    storage = CompanionStorage(tmp_path / "t.db")
    run(storage.init_db())
    weather = Weather()
    app = create_tracker_app(config(tmp_path, db_path=tmp_path / "t.db"), storage, Map(), weather)
    return TestClient(app), weather, storage


def test_owntracks_points_no_longer_fetch_weather_or_exchange_rates(tmp_path):
    client, weather, storage = _client(tmp_path)
    r = client.post(f"/api/location?token={TOKEN}&user_id={UID}", json={"_type": "location", "lat": 47.6, "lon": -122.3})
    assert r.status_code == 200 and r.json() == []
    assert weather.calls == 0
    assert run(storage.last_point_info(UID)) is not None           # the point itself is stored as before


def test_the_location_page_still_gets_weather_and_the_rate(tmp_path):
    client, weather, _ = _client(tmp_path)
    r = client.post("/api/location", json={"user_id": UID, "lat": 47.6, "lon": -122.3}, headers={"X-NineS-Token": TOKEN})
    data = r.json()
    assert r.status_code == 200 and weather.calls == 2
    assert data["weather"]["temp_f"] == 41 and data["currency_rate_str"] == "$1 = 1.00 USD"
    assert data["emergency_number"] == "911" and data["neighborhood"] == "Downtown"


def test_a_failed_weather_lookup_is_not_repeated_at_once(monkeypatch):
    service = wc.WeatherAndCurrencyService()
    calls = []

    async def fetch(lat, lon):
        calls.append((lat, lon))
        return None

    monkeypatch.setattr(service, "_fetch_weather", fetch)

    async def go():
        assert await service.get_local_weather(47.6, -122.3) is None
        assert await service.get_local_weather(47.6, -122.3) is None       # inside the pause: no second request
        assert await service.get_local_weather(48.9, 2.35) is None         # another place is still asked
        await service.close()
    asyncio.run(go())
    assert calls == [(47.6, -122.3), (48.9, 2.35)]


def test_an_older_reading_is_used_while_the_service_is_down(monkeypatch):
    service = wc.WeatherAndCurrencyService()
    snap = wc.WeatherSnapshot(50, 10, 48, 9, "Overcast", 10, 3, "America/Los_Angeles")
    key = (47.6, -122.3)
    service._weather_cache[key] = (time.time() - 20 * 60, snap)            # 20 minutes old: past the normal cache

    async def fetch(lat, lon):
        return None

    monkeypatch.setattr(service, "_fetch_weather", fetch)

    async def go():
        assert await service.get_local_weather(*key) is snap
        service._weather_cache[key] = (time.time() - 2 * 3600, snap)       # two hours old: too stale to show
        service._weather_failed_at.clear()
        assert await service.get_local_weather(*key) is None
        await service.close()
    asyncio.run(go())


def test_a_success_after_a_failure_clears_the_pause(monkeypatch):
    service = wc.WeatherAndCurrencyService()
    snap = wc.WeatherSnapshot(50, 10, 48, 9, "Clear sky", 0, 3, "America/Los_Angeles")
    answers = [None, snap]

    async def fetch(lat, lon):
        return answers.pop(0)

    monkeypatch.setattr(service, "_fetch_weather", fetch)

    async def go():
        assert await service.get_local_weather(1.0, 2.0) is None
        service._weather_failed_at[(1.0, 2.0)] -= wc.WEATHER_FAILURE_PAUSE_SECONDS + 1
        assert await service.get_local_weather(1.0, 2.0) is snap
        assert (1.0, 2.0) not in service._weather_failed_at
        await service.close()
    asyncio.run(go())


def test_the_tracker_message_is_plain_and_fits_discord():
    text = bot_module.tracker_message("https://x.example/tracker?user_id=1&token=t", "https://x.example/api/location",
                                      "https://x.example/api/location?user_id=1&token=t", 1, "t" * 43, 15, 500)
    assert len(text) < 2000
    assert "Connect your phone's location" in text and "OwnTracks" in text and "Start live tracking" in text
    assert "Telemetry" not in text and "Webhook" not in text
    assert "/health" in text


def test_the_tracker_command_sends_a_private_message_with_a_button(tmp_path):
    world = make_world(tmp_path, public_tracker_url="https://nines.example")
    inter, followup = interaction()
    run(command(world, "tracker").callback(inter))
    assert len(followup.sent) == 1 and len(followup.views) == 1
    button = followup.views[0].children[0]
    assert button.url.startswith("https://nines.example/tracker?user_id=") and "location page" in button.label


def test_the_voice_warnings_stay_out_of_the_log():
    import run as run_module
    drop = run_module._DropKnownNoise()

    def record(name, msg):
        return logging.LogRecord(name, logging.WARNING, __file__, 1, msg, None, None)

    assert drop.filter(record("discord.client", "PyNaCl is not installed, voice will NOT be supported")) is False
    assert drop.filter(record("discord.client", "davey is not installed, voice will NOT be supported")) is False
    assert drop.filter(record("discord.client", "Attempting a reconnect in 3.2s")) is True
    assert drop.filter(record("nines.bot", "voice will NOT be supported")) is True
