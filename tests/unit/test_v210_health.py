"""NineS 2.1.0: the check-up (/health, "@NineS !status" in #break_room) and the device stored with each point."""
from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

from services import checkup
from tests.support_v2 import UID, add_point, command, config, interaction, make_world, run


def facts(**over):
    base = {
        "version": "2.1.0", "uptime_s": 7200,
        "discord": {"ok": True, "state": "connected"},
        "ai": {"ok": True, "provider": "Claude", "model": "claude-haiku-5-5", "last_answer_minutes_ago": 12},
        "updates": {"last_tick_minutes_ago": 0.5, "last_error": None},
        "phone": {"age_s": 600, "device": "iPhone", "source": "location"},
        "budget": {"spent_usd": 0.4, "cap_usd": 2.0, "unreadable": False, "damaged": False},
        "last_backup": "nines_companion-2026-12-19.db",
    }
    base.update(over)
    return base


def test_all_good_is_green_and_says_so():
    c = checkup.build(facts())
    assert c.level == checkup.OK and "All good" in c.title and c.color == checkup.COLORS[checkup.OK]
    text = c.text()
    assert "last heard from iPhone 10 min ago" in text and "$0.40 of $2.00" in text
    assert c.footer == "NineS 2.1.0 · up 2 h"


def test_a_quiet_phone_is_amber_not_red():
    c = checkup.build(facts(phone={"age_s": 30 * 3600, "device": None}))
    assert c.level == checkup.WATCH
    assert any(line.label == "Phone" and "30 h ago" in line.text for line in c.lines)
    assert checkup.build(facts(phone={"age_s": None})).level == checkup.WATCH


def test_problems_are_red_and_explained():
    c = checkup.build(facts(discord={"ok": False, "state": "connecting / offline"},
                            ai={"ok": False, "provider": "Claude", "last_error": "overloaded"}))
    assert c.level == checkup.PROBLEM
    assert "overloaded" in c.text() and "connecting / offline" in c.text()
    spent = checkup.build(facts(budget={"spent_usd": 2.0, "cap_usd": 2.0}))
    assert spent.level == checkup.PROBLEM and "resumes tomorrow" in spent.text()
    nearly = checkup.build(facts(budget={"spent_usd": 1.7, "cap_usd": 2.0}))
    assert nearly.level == checkup.WATCH


def test_the_public_card_leaves_the_phone_out():
    c = checkup.build(facts(), public=True)
    assert not any(line.label == "Phone" for line in c.lines)
    assert "iPhone" not in c.text()


def test_missing_parts_are_left_out_not_guessed():
    c = checkup.build({"version": "2.1.0"})
    assert c.lines == [] and c.level == checkup.OK and c.footer == "NineS 2.1.0"


def test_ago_and_lasted_read_naturally():
    assert checkup.ago(10) == "just now" and checkup.ago(125) == "2 min ago"
    assert checkup.ago(3 * 3600) == "3 h ago" and checkup.ago(3 * 86400) == "3 days ago" and checkup.ago(None) == "never"
    assert checkup.lasted(30) == "under a minute" and checkup.lasted(5 * 86400) == "5 days"


def test_the_device_is_stored_with_the_point_and_old_databases_gain_the_column(tmp_path):
    world = make_world(tmp_path)
    run(add_point(world.storage, when=time.time() - 300, device="iPhone 15"))
    info = run(world.storage.last_point_info(UID))
    assert info["device"] == "iPhone 15" and info["source"] == "location"
    run(world.storage.init_db())                       # a second start: the ALTER TABLE is a harmless no-op
    run(add_point(world.storage, when=time.time() - 60))
    assert run(world.storage.last_point_info(UID))["device"] is None
    assert run(world.storage.last_point_info(999)) is None


def test_the_health_command_posts_a_card(tmp_path):
    world = make_world(tmp_path)
    run(add_point(world.storage, when=time.time() - 120, device="AB"))

    async def report():
        return {"discord": {"ok": True, "state": "connected"}, "ai": {"ok": True, "provider": "Claude", "model": "m"},
                "updates": {"last_tick_minutes_ago": 1, "last_error": None}, "last_backup": None}
    world.bot.status_report = report
    inter, followup = interaction()
    run(command(world, "health").callback(inter))
    assert len(followup.embeds) == 1
    card = followup.embeds[0]
    assert "check-up" in card.title and "last heard from AB" in card.description
    assert "Backup" in card.description and "NineS" in card.footer.text


def test_the_owntracks_device_reaches_the_database(tmp_path):
    from fastapi.testclient import TestClient
    from services.location import GeoPlace
    from services.storage import CompanionStorage
    from web.server import create_tracker_app, device_label
    from tests.support_v2 import Weather

    storage = CompanionStorage(tmp_path / "t.db")
    run(storage.init_db())

    class Map:
        async def reverse_geocode(self, lat, lon):
            return GeoPlace(latitude=lat, longitude=lon, neighborhood="Downtown", city="Seattle", region="WA",
                            country="United States", country_code="US", formatted_address="1 Main St")

    cfg = config(tmp_path, db_path=tmp_path / "t.db")
    client = TestClient(create_tracker_app(cfg, storage, Map(), Weather()))
    r = client.post(f"/api/location?token={'x' * 40}&user_id={UID}",
                    json={"_type": "location", "lat": 47.6, "lon": -122.3, "tid": "JP"},
                    headers={"X-Limit-D": "iPhone-15 <b>"})
    assert r.status_code == 200 and r.json() == []
    assert run(storage.last_point_info(UID))["device"] == "iPhone-15 b"     # the header wins; odd characters dropped
    req = SimpleNamespace(headers={})
    assert device_label(req, {"tid": "JP"}) == "JP" and device_label(req, {}) is None
    assert device_label(req, {"device": "x" * 90}) == "x" * 40


def test_status_in_the_shared_channel_gets_the_public_card(tmp_path):
    world = make_world(tmp_path)
    run(add_point(world.storage, when=time.time() - 120, device="AB"))
    sent = []

    async def send(content=None, **kwargs):
        sent.append(kwargs.get("embed"))

    world.bot.roundtable = MagicMock()
    world.bot.roundtable.decide.return_value = SimpleNamespace(kind="command")
    message = SimpleNamespace(author=SimpleNamespace(id=UID, display_name="me", bot=False), content="@NineS !status",
                              created_at=SimpleNamespace(timestamp=lambda: time.time()),
                              channel=SimpleNamespace(send=send))
    run(world.bot._on_roundtable_message(message))
    assert len(sent) == 1 and "check-up" in sent[0].title and "Phone" not in sent[0].description
    sent.clear()
    message.content = "@NineS !help"
    run(world.bot._on_roundtable_message(message))
    assert len(sent) == 3 and all("check-up" not in (e.title or "") for e in sent)      # the help pages, as before
