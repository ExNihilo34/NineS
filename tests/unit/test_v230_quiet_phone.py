"""NineS 2.3.0: one heads-up when the phone stops reporting its location, one when it is back; /settings view
as a grouped card; the new phone_quiet_hours setting."""
from __future__ import annotations

import time
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import bot as bot_module
from services import live_config
from services import updates as updates_module
from services.updates import UpdateScheduler
from tests.support_v2 import UID, add_point, command, interaction, make_world, run

TZ = ZoneInfo("America/Los_Angeles")
NOON = datetime(2026, 12, 20, 12, 0, tzinfo=TZ)
NIGHT = datetime(2026, 12, 20, 3, 0, tzinfo=TZ)
HOUR = 3600


@pytest.fixture
def quiet(tmp_path, monkeypatch):
    settings: dict = {}
    monkeypatch.setattr(updates_module, "get_setting", lambda key, default=None: settings.get(key, default))
    world = make_world(tmp_path)
    said: list = []

    async def announce(text):
        said.append(text)

    scheduler = UpdateScheduler(world.agent, world.storage, cfg=SimpleNamespace(), announce=announce)
    return SimpleNamespace(scheduler=scheduler, storage=world.storage, said=said, settings=settings, st={})


def check(q, local=NOON):
    run(q.scheduler._phone_quiet_check(UID, q.st, local.timestamp(), local))


def test_nothing_is_said_while_the_phone_keeps_reporting(quiet):
    run(add_point(quiet.storage, when=NOON.timestamp() - 5 * HOUR))
    check(quiet)
    assert quiet.said == [] and quiet.st == {}


def test_one_note_after_two_quiet_days_and_one_when_it_is_back(quiet):
    last = NOON.timestamp() - 50 * HOUR
    run(add_point(quiet.storage, when=last, device="iPhone"))
    check(quiet)
    assert len(quiet.said) == 1
    note = quiet.said[0]
    assert "haven't heard from your phone since Fri Dec 18" in note and "(2 days)" in note
    assert "phone_quiet_hours 0" in note and "Always" in note
    assert quiet.st["phone_quiet_told"] == last
    check(quiet)                                            # the next tick: not again
    assert len(quiet.said) == 1
    run(add_point(quiet.storage, when=NOON.timestamp() - 60, device="iPhone"))
    check(quiet)
    assert len(quiet.said) == 2 and "(iPhone) is sending its location again" in quiet.said[1]
    assert "2 days" in quiet.said[1] and "phone_quiet_told" not in quiet.st
    check(quiet)
    assert len(quiet.said) == 2


def test_not_at_night(quiet):
    run(add_point(quiet.storage, when=NIGHT.timestamp() - 60 * HOUR))
    check(quiet, NIGHT)
    assert quiet.said == []
    check(quiet, NOON)
    assert len(quiet.said) == 1


def test_a_manual_check_in_never_triggers_it(quiet):
    run(add_point(quiet.storage, when=NOON.timestamp() - 90 * HOUR, source="slash_checkin"))
    check(quiet)
    assert quiet.said == []


def test_the_setting_changes_the_wait_and_zero_turns_it_off(quiet):
    run(add_point(quiet.storage, when=NOON.timestamp() - 10 * HOUR))
    quiet.settings["phone_quiet_hours"] = 0
    check(quiet)
    assert quiet.said == []
    quiet.settings["phone_quiet_hours"] = 6
    check(quiet)
    assert len(quiet.said) == 1 and "(10 hours)" in quiet.said[0]


def test_no_points_at_all_says_nothing(quiet):
    check(quiet)
    assert quiet.said == []


def test_span_reads_in_round_words():
    assert updates_module._span(1800) == "about an hour"
    assert updates_module._span(10 * HOUR) == "10 hours" and updates_module._span(75 * HOUR) == "3 days"


def test_the_setting_is_parsed_and_described():
    assert live_config.parse_value("phone_quiet_hours", "24") == 24
    assert live_config.parse_value("phone_quiet_hours", "12h") == 12
    assert live_config.parse_value("phone_quiet_hours", "off") == 0
    assert live_config.describe("phone_quiet_hours", 48) == "after 48 h"
    assert live_config.describe("phone_quiet_hours", 0) == "off"
    with pytest.raises(ValueError):
        live_config.parse_value("phone_quiet_hours", "900")
    assert live_config.parse_value("search_radius_miles", "1.5 mi") == 1.5        # the older kinds still parse
    assert live_config.parse_value("briefing_dwell_minutes", "30 min") == 30


def test_every_setting_is_in_exactly_one_section():
    listed = [key for _, keys in live_config.sections() for key in keys]
    assert sorted(listed) == sorted(live_config.SETTINGS)
    assert len(live_config.SETTINGS) <= 25                 # Discord allows 25 choices on /settings set


def test_settings_view_is_one_grouped_card(tmp_path, monkeypatch):
    monkeypatch.setattr(live_config, "SETTINGS_FILE", tmp_path / "settings.json")
    live_config.set_setting("result_count", 8)
    world = make_world(tmp_path)
    inter, followup = interaction()
    run(command(world, "settings view").callback(inter))
    assert len(followup.embeds) == 1
    card = followup.embeds[0]
    names = [f.name for f in card.fields]
    assert any("Searches" in n for n in names) and any("Briefings" in n for n in names)
    text = "\n".join(f.value for f in card.fields)
    assert "**8** ✏️" in text and "`result_count`" in text and "after 48 h" in text
    assert all(len(f.value) <= 1024 for f in card.fields)
    assert len(card.title) + len(card.description) + sum(len(f.name) + len(f.value) for f in card.fields) < 6000
