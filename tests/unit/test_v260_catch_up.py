"""NineS 2.6.0: catching up on skipped versions, /whatsnew, and a calmer, more honest log."""
from __future__ import annotations

import json
import logging

import bot as bot_module
from services import metrics, trip, whatsnew
from tests.support_v2 import command, interaction, make_world, run

NOTES = {
    "1.6.2": "🆕 **NineS 1.6.2**: steadier weather.\nBody.",
    "2.0.0": "🆕 **NineS 2.0.0**: a tidy-up under the hood.\nBody.",
    "2.1.0": "🆕 **NineS 2.1.0**: a check-up you can ask for.\nBody.",
    "2.10.0": "🆕 **NineS 2.10.0**: ten.\nBody.",
}


def test_versions_sort_as_numbers_and_headlines_drop_the_lead():
    assert whatsnew.vkey("2.10.0") > whatsnew.vkey("2.9.0") and whatsnew.vkey("junk") == (0,)
    assert whatsnew.headline(NOTES["2.1.0"]) == "a check-up you can ask for"
    assert whatsnew.headline("🆕 **What's new in NineS 1.6.0**\n...") == "small fixes"
    for version, note in bot_module.WHATS_NEW.items():
        assert whatsnew.headline(note) and "NineS" not in whatsnew.headline(note)[:6], version


def test_skipped_versions_are_the_ones_between_last_seen_and_now():
    assert whatsnew.skipped(NOTES, ["1.6.2"], "2.10.0") == ["2.0.0", "2.1.0"]
    assert whatsnew.skipped(NOTES, ["1.6.2", "2.1.0"], "2.10.0") == []
    assert whatsnew.skipped(NOTES, [], "2.10.0") == []                    # a fresh install skipped nothing
    assert whatsnew.skipped(NOTES, ["2.10.0"], "2.1.0") == []             # after a rollback: nothing either
    text = whatsnew.catch_up(NOTES, ["2.0.0", "2.1.0"], "1.6.2")
    assert "since 1.6.2" in text and "**2.0.0**: a tidy-up under the hood" in text and len(text) < 2000


def _live(world, monkeypatch, tmp_path, seen):
    from services import fleet_gate, live_config
    data = tmp_path / "wn"
    data.mkdir()
    if seen is not None:
        (data / "whats_new.json").write_text(json.dumps(seen), encoding="utf-8")
    monkeypatch.setattr(live_config, "DATA_DIR", data)
    monkeypatch.setattr(fleet_gate, "rehearsing", lambda: False)
    posts: list[str] = []

    async def announce(text):
        posts.append(text)

    world.bot.announce = announce
    world.bot.home_channel = object()
    world.bot._whats_new_done = False
    return posts


def test_an_update_across_several_versions_posts_one_catch_up(tmp_path, monkeypatch):
    world = make_world(tmp_path)
    posts = _live(world, monkeypatch, tmp_path, {"1.6.2": 1.0})
    run(world.bot._post_whats_new())
    assert posts[0] == bot_module.WHATS_NEW[bot_module.NINES_VERSION]
    assert len(posts) == 2 and "Also new since 1.6.2" in posts[1] and "**2.0.0**" in posts[1]
    assert f"**{bot_module.NINES_VERSION}**" not in posts[1]
    world.bot._whats_new_done = False
    run(world.bot._post_whats_new())
    assert len(posts) == 2                                                # once only


def test_a_fresh_install_gets_only_the_current_note(tmp_path, monkeypatch):
    world = make_world(tmp_path)
    posts = _live(world, monkeypatch, tmp_path, None)
    run(world.bot._post_whats_new())
    assert posts == [bot_module.WHATS_NEW[bot_module.NINES_VERSION]]


def test_whatsnew_command_shows_a_card_for_any_version(tmp_path):
    world = make_world(tmp_path)
    now = world.bot.whats_new_embed()
    assert bot_module.NINES_VERSION in now.title and "running now" in now.footer.text
    previous = whatsnew.recent(bot_module.WHATS_NEW, bot_module.NINES_VERSION, 2)[1]
    assert any(f.name == "Other versions" and f"`{previous}`" in f.value for f in now.fields)
    old = world.bot.whats_new_embed("v2.1.0")
    assert "2.1.0" in old.title and "/health" in old.description and "2.1.0" not in old.fields[0].value.split("\n")[0][:8]
    assert "no note" in world.bot.whats_new_embed("9.9.9").title
    cmd = command(world, "whatsnew")
    assert len(cmd.description) <= 100
    inter, _ = interaction()
    run(cmd.callback(inter, "2.0.0"))


def test_trips_migration_is_reported_only_when_it_happened(tmp_path, monkeypatch):
    monkeypatch.setattr(trip, "_load", lambda: ({}, False))
    monkeypatch.setattr(trip, "_save", lambda data: None)
    assert trip.migrate_store() is True and trip.last_migration_changed is False
    monkeypatch.setattr(trip, "_load", lambda: ({}, True))
    assert trip.migrate_store() is True and trip.last_migration_changed is True


def test_a_dropped_connection_is_one_warning_line_and_is_counted(tmp_path):
    import run as runner
    metrics.enable(tmp_path / "m.json")
    try:
        record = logging.LogRecord("discord.client", logging.ERROR, __file__, 1, "Attempting a reconnect in %.2fs",
                                   (1.5,), (ValueError, ValueError("x"), None))
        assert runner._CalmReconnects().filter(record) is True
        assert record.levelname == "WARNING" and record.exc_info is None
        assert record.getMessage() == "Discord connection dropped; attempting a reconnect in 1.50s"
        other = logging.LogRecord("discord.client", logging.ERROR, __file__, 1, "Something else broke", (), None)
        runner._CalmReconnects().filter(other)
        assert other.levelname == "ERROR"
        s = metrics.summary(7)
        assert s["reconnects"] == 1 and "1 Discord reconnect" in "\n".join(metrics.lines(s))
    finally:
        metrics.disable()
