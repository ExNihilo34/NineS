"""NineS 3.0.0: the desk link (services/desk.py): what the desktop program can ask, who may ask, and what it never says."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from services import live_config, trip as trips
from services.desk import ACTIONS, Desk, DeskLink, _free_port, create_desk_app
from services.shapes import thin_trail, trail_miles
from tests.support_v2 import UID, Weather, add_point, make_world, run

KEY, PORT = "k" * 43, 8999
HEAD = {"x-desk-key": KEY, "host": f"127.0.0.1:{PORT}"}


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(trips, "TRIPS_FILE", data / "trips.json")
    for name in ("SETTINGS_FILE", "KEYWORDS_FILE", "RULES_FILE"):
        monkeypatch.setattr(live_config, name, data / getattr(live_config, name).name)
    for cache in ("_kw_cache", "_settings_cache", "_rules_cache"):
        if hasattr(live_config, cache):
            monkeypatch.setattr(live_config, cache, None)
    world = make_world(tmp_path)
    world.agent.journal.weather_currency = Weather()
    return SimpleNamespace(world=world, desk=_desk(world, data))


def _desk(world, data):
    import inspect
    known = {"cfg": world.bot.cfg, "config": world.bot.cfg, "storage": world.storage, "agent": world.agent, "bot": world.bot,
             "weather": Weather(), "weather_service": Weather(), "location": getattr(world.agent, "location", None),
             "version": "9.9.9", "notes": {"9.9.9": "🆕 **NineS 9.9.9**: a test.\n• one"}}
    wanted = inspect.signature(Desk.__init__).parameters
    return Desk(**{k: v for k, v in known.items() if k in wanted})


def ask(desk, name, **params):
    return run(desk.handle(name, params))


def client(desk):
    from fastapi.testclient import TestClient
    return TestClient(create_desk_app(desk, KEY, PORT))


def test_only_the_key_opens_the_link(desk):
    c = client(desk.desk)
    assert c.post("/desk/ping", headers=HEAD).json()["ok"]
    assert c.post("/desk/ping", headers={**HEAD, "x-desk-key": "wrong"}).status_code == 401
    assert c.post("/desk/ping", headers={"host": HEAD["host"]}).status_code == 401


def test_web_pages_and_foreign_names_are_refused_even_with_the_key(desk):
    c = client(desk.desk)
    assert c.post("/desk/ping", headers={**HEAD, "origin": "https://example.com"}).status_code == 403
    assert c.post("/desk/ping", headers={**HEAD, "host": "rebound.example.com"}).status_code == 403
    assert c.get("/desk/ping", headers=HEAD).status_code == 405             # nothing answers a plain link
    assert c.get("/docs", headers=HEAD).status_code == 404


def test_bad_bodies_and_unknown_requests_get_plain_answers(desk):
    c = client(desk.desk)
    assert c.post("/desk/ping", headers=HEAD, content=b"[1]").status_code == 400
    assert c.post("/desk/ping", headers=HEAD, content=b"{").status_code == 400
    got = c.post("/desk/format_the_disk", headers=HEAD).json()
    assert got["ok"] is False and "restart NineS" in got["error"]


def test_the_public_phone_server_has_no_desk(tmp_path):
    from web.server import create_tracker_app
    from services.storage import CompanionStorage
    from tests.support_v2 import config
    storage = CompanionStorage(tmp_path / "t.db")
    app = create_tracker_app(config(tmp_path, tracker_secret_token="t"), storage, None, Weather())
    assert not [r for r in app.routes if "desk" in getattr(r, "path", "")]


def test_overview_with_and_without_a_place(desk):
    empty = ask(desk.desk, "overview")
    assert empty["ok"] and empty["data"]["place"] is None and empty["data"]["stops"] == []
    run(add_point(desk.world.storage, when=time.time() - 60))
    full = ask(desk.desk, "overview")["data"]
    assert full["place"]["city"] == "Seattle" and full["place"]["neighborhood"] == "Downtown"
    assert full["check"]["lines"] and full["check"]["level"] in ("ok", "watch", "problem")
    json.dumps(full)


def test_a_request_that_needs_a_place_says_how_to_give_one(desk):
    got = ask(desk.desk, "nearby", what="cafe")
    assert got["ok"] is False and "Check in" in got["error"]


def test_map_journal_and_export(desk):
    now = time.time()
    for i in range(6):
        run(add_point(desk.world.storage, lat=47.60 + i * 0.01, when=now - 3600 + i * 300))
    got = ask(desk.desk, "map", days=1)["data"]
    assert got["points"] == 6 and got["miles"] > 2 and got["here"]
    assert ask(desk.desk, "journal_add", note="Good ramen <b>here</b>", rating=4)["ok"]
    entries = ask(desk.desk, "journal", days=5)["data"]["entries"]
    assert entries[0]["body"] == "Good ramen <b>here</b>" and entries[0]["rating"] == 4
    files = ask(desk.desk, "export", days=5)["data"]["files"]
    assert [f["name"].rsplit(".", 1)[1] for f in files] == ["html", "md"]
    assert "<b>here</b>" not in files[0]["text"]                           # notes are text, never page code


def test_settings_round_trip_and_wrong_values(desk):
    assert ask(desk.desk, "setting_set", key="search_radius_miles", value="1.5")["ok"]
    rows = {r["key"]: r for r in ask(desk.desk, "settings")["data"]["settings"]}
    assert rows["search_radius_miles"]["value"] == 1.5 and rows["search_radius_miles"]["changed"]
    assert ask(desk.desk, "setting_reset", key="search_radius_miles")["ok"]
    assert ask(desk.desk, "setting_set", key="search_radius_miles", value="lots")["ok"] is False
    assert ask(desk.desk, "setting_set", key="discord_bot_token", value="x")["ok"] is False


def test_words_can_be_taught_tried_and_taken_back(desk):
    assert ask(desk.desk, "word_add", word="Boba", category="cafe")["ok"]
    assert ask(desk.desk, "word_test", text="any boba near me?")["data"]["label"]
    assert ask(desk.desk, "word_remove", word="boba")["ok"]
    assert ask(desk.desk, "word_add", word="x", category="no such kind")["ok"] is False


def test_nothing_the_desktop_gets_holds_a_secret_except_the_phone_links(desk):
    run(add_point(desk.world.storage, when=time.time() - 60))
    token = desk.world.bot.cfg.tracker_secret_token
    for name in ("overview", "settings", "health", "learned", "whatsnew", "journal", "trips", "ping", "conversation"):
        text = json.dumps(ask(desk.desk, name))
        assert desk.world.bot.cfg.discord_bot_token not in text.replace("fakes", ""), name
        if token:
            assert token not in text, name


def test_every_failure_is_plain_words(desk, monkeypatch):
    async def broken(self, params):
        raise KeyError("secret detail")
    monkeypatch.setitem(ACTIONS, "ping", broken)
    got = ask(desk.desk, "ping")
    assert got["ok"] is False and "secret detail" not in got["error"] and "log" in got["error"]


def test_the_link_note_appears_and_goes_with_the_server(desk, tmp_path):
    import asyncio
    import httpx

    async def life():
        link = DeskLink(desk.desk, tmp_path, port=_free_port(18950))
        job = asyncio.create_task(link.run())
        for _ in range(200):
            if link.file.exists():
                break
            await asyncio.sleep(0.02)
        note = json.loads(link.file.read_text())
        async with httpx.AsyncClient(trust_env=False) as c:
            r = await c.post(f"http://127.0.0.1:{note['port']}/desk/ping", headers={"x-desk-key": note["key"]}, json={})
        link.server.should_exit = True
        await asyncio.wait_for(job, 10)
        return r.json(), link.file.exists()
    got, still = asyncio.run(life())
    assert got["data"]["version"] == "9.9.9" and still is False


def test_trail_helpers():
    line = [{"latitude": a, "longitude": b, "recorded_at": t} for a, b, t in
            ((47.0, -122.0, 0.0), (47.0, -122.0, 60.0), (47.1, -122.0, 1200.0), (47.1, -122.1, 999999.0))]
    lines = thin_trail(line)
    assert lines[0][0][:2] == [47.0, -122.0] and [47.1, -122.1] not in [p[:2] for p in lines[0]]  # a long silence: a new line
    assert trail_miles([]) == 0
