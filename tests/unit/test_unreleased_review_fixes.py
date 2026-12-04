"""Fixes from the pre-release code review (CHANGELOG "Unreleased").

* start-up settings: no allowed Discord user means no start, DISCORD_TOKEN works, blank numbers mean the default;
* a blank home never makes every place "away";
* a chat message only moves the stored location with a map link or a bare "lat, lon" (never prices);
* a map service that is down never swallows the answer to such a message;
* a slash command that fails without @guarded still answers instead of hanging on "thinking...".

Offline: no Discord, no network, no real .env (config.BASE_DIR points at a temp folder)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import bot as bot_module
import config
from services.location import extract_coordinates_from_text, extract_shared_location
from services.updates import home_is_set, is_away_from_home

UID = 123456789012345678
SETTINGS = (
    "DISCORD_BOT_TOKEN", "DISCORD_TOKEN", "DISCORD_DEFAULT_USER_ID", "ALLOWED_DISCORD_USER_IDS",
    "TRACKER_SECRET_TOKEN", "TRACKER_PORT", "LOCATION_HISTORY_DAYS", "DWELL_RADIUS_METERS",
    "PROACTIVE_DISTANCE_METERS", "PROACTIVE_COOLDOWN_MINUTES", "DWELL_MINUTES",
)


# =========================================================================== start-up settings
@pytest.fixture
def env(tmp_path, monkeypatch):
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)          # data/ is created here, not in the repo
    monkeypatch.setenv("TRACKER_SECRET_TOKEN", "x" * 40)
    return monkeypatch


@pytest.mark.parametrize("user_id", [None, "", "your_discord_user_id_here"])
def test_no_allowed_discord_user_refuses_to_start(env, user_id):
    if user_id is not None:
        env.setenv("DISCORD_DEFAULT_USER_ID", user_id)
    with pytest.raises(config.ConfigError, match="DISCORD_DEFAULT_USER_ID"):
        config.load_config()


def test_the_default_user_or_an_allowed_list_is_enough(env):
    env.setenv("DISCORD_DEFAULT_USER_ID", str(UID))
    assert config.load_config().allowed_discord_user_ids == frozenset({UID})
    env.delenv("DISCORD_DEFAULT_USER_ID")
    env.setenv("ALLOWED_DISCORD_USER_IDS", "5, 6")
    assert config.load_config().allowed_discord_user_ids == frozenset({5, 6})


def test_discord_token_is_read_when_discord_bot_token_is_blank(env):
    env.setenv("DISCORD_DEFAULT_USER_ID", str(UID))
    env.setenv("DISCORD_TOKEN", "token-from-the-other-name")
    assert config.load_config().discord_bot_token == "token-from-the-other-name"
    env.setenv("DISCORD_BOT_TOKEN", "the-main-name")
    assert config.load_config().discord_bot_token == "the-main-name"


def test_blank_numbers_mean_the_default_and_a_typo_is_a_plain_error(env):
    env.setenv("DISCORD_DEFAULT_USER_ID", str(UID))
    for name in ("TRACKER_PORT", "LOCATION_HISTORY_DAYS", "DWELL_RADIUS_METERS"):
        env.setenv(name, " ")
    cfg = config.load_config()
    assert (cfg.tracker_port, cfg.location_history_days, cfg.dwell_radius_meters) == (8765, 90, 120.0)
    env.setenv("LOCATION_HISTORY_DAYS", "ninety")
    with pytest.raises(config.ConfigError, match="LOCATION_HISTORY_DAYS"):
        config.load_config()


# =========================================================================== home not set
def test_a_blank_home_never_counts_as_away():
    no_home = SimpleNamespace(home_lat=0.0, home_lon=0.0, away_distance_miles=5.0)
    london = SimpleNamespace(home_lat=51.5072, home_lon=-0.1276, away_distance_miles=5.0)
    assert not home_is_set(no_home) and home_is_set(london)
    assert not is_away_from_home(47.6062, -122.3321, no_home)          # Seattle, with no home set
    assert is_away_from_home(47.6062, -122.3321, london)


# =========================================================================== coordinates in chat
@pytest.mark.parametrize("text", [
    "Two pho were 45.000, 12.500 for the coffee",
    "Bill: 120.000, 35.000 tip",
    "dinner 1.250.000, 300.000 tip",
    "where should I eat?",
])
def test_prices_in_chat_are_not_a_location(text):
    assert extract_shared_location(text) is None


@pytest.mark.parametrize("text, expected", [
    ("https://www.google.com/maps/place/Tokyo/@35.659512,139.700411,17z", (35.659512, 139.700411)),
    ("meet me here https://maps.apple.com/?ll=48.858370,2.294481&q=Pin", (48.85837, 2.294481)),
    ("https://www.google.com/maps/search/?api=1&query=35.659512,139.700411", (35.659512, 139.700411)),
    ("https://www.google.com/maps/search/35.659512,+139.700411", (35.659512, 139.700411)),
    ("go https://www.google.com/maps/dir/?api=1&destination=35.659512,139.700411 now", (35.659512, 139.700411)),
    ("geo:35.659512,139.700411", (35.659512, 139.700411)),
    ("https://www.google.com/maps/search/?api=1&query=35.659512%2C139.700411", (35.659512, 139.700411)),
    ("48.85837, 2.29448", (48.85837, 2.29448)),
    ("  (48.85837,2.29448). ", (48.85837, 2.29448)),
])
def test_map_links_and_a_bare_pair_are_a_location(text, expected):
    assert extract_shared_location(text) == expected


def test_checkin_still_reads_a_pair_inside_text():
    assert extract_coordinates_from_text("I'm at 48.85837, 2.29448 now") == (48.85837, 2.29448)


# =========================================================================== on_message with the map down
def _bot(tmp_path, monkeypatch, agent, location_service, storage):
    monkeypatch.setattr(bot_module, "AGENT_DIR", tmp_path)       # reply timings go to the temp folder
    cfg = SimpleNamespace(
        allowed_discord_user_ids=frozenset({UID}), discord_alert_channel_id=777, dwell_minutes=15,
        dwell_radius_meters=120.0, agents_channel_id=None, agent_peers="", discord_home_guild="",
        discord_home_channel="",
    )
    nines_bot = bot_module.TravelCompanionBot.__new__(bot_module.TravelCompanionBot)
    nines_bot.cfg, nines_bot.agent = cfg, agent
    nines_bot.location_service, nines_bot.storage = location_service, storage
    nines_bot.home_channel = MagicMock(id=777)
    nines_bot.in_agents_channel = lambda channel: False
    nines_bot.in_nines_channel = lambda channel: True
    nines_bot._connection = MagicMock(user=None)
    return nines_bot


def _message(content):
    msg = MagicMock()
    msg.type = discord.MessageType.default
    msg.author.bot, msg.author.id = False, UID
    msg.channel = MagicMock(id=777, parent_id=None)
    msg.content, msg.attachments = content, []
    msg.reply = AsyncMock()
    return msg


def test_a_map_link_still_gets_an_answer_when_the_map_service_is_down(tmp_path, monkeypatch):
    agent = SimpleNamespace(ask=AsyncMock(return_value="Answer"))
    maps = SimpleNamespace(reverse_geocode=AsyncMock(side_effect=RuntimeError("HTTP 429")))
    storage = SimpleNamespace(upsert_location=AsyncMock())
    nines_bot = _bot(tmp_path, monkeypatch, agent, maps, storage)
    msg = _message("what's near https://www.google.com/maps/place/x/@35.659512,139.700411,17z")
    asyncio.run(nines_bot.on_message(msg))
    maps.reverse_geocode.assert_awaited_once()
    assert not storage.upsert_location.called
    assert msg.reply.await_args.args[0] == "Answer"


def test_a_price_in_chat_does_not_move_the_stored_location(tmp_path, monkeypatch):
    agent = SimpleNamespace(ask=AsyncMock(return_value="Answer"))
    maps = SimpleNamespace(reverse_geocode=AsyncMock())
    storage = SimpleNamespace(upsert_location=AsyncMock())
    nines_bot = _bot(tmp_path, monkeypatch, agent, maps, storage)
    msg = _message("Two pho were 45.000, 12.500 for the coffee. Fair?")
    asyncio.run(nines_bot.on_message(msg))
    assert not maps.reverse_geocode.called and not storage.upsert_location.called
    assert msg.reply.await_args.args[0] == "Answer"


# =========================================================================== slash command errors
def _interaction(done: bool):
    inter = MagicMock()
    inter.command.qualified_name = "checkin"
    inter.response.is_done = MagicMock(return_value=done)
    inter.response.send_message = AsyncMock()
    inter.followup.send = AsyncMock()
    return inter


def test_a_failing_command_answers_after_thinking():
    inter = _interaction(done=True)                           # deferred: "NineS is thinking..." is up
    error = discord.app_commands.CommandInvokeError(MagicMock(), RuntimeError("map down"))
    asyncio.run(bot_module.OwnerOnlyTree.on_error(MagicMock(), inter, error))
    inter.followup.send.assert_awaited_once_with(bot_module.OOPS)
    assert not inter.response.send_message.called


def test_a_command_that_fails_before_answering_says_so_privately():
    inter = _interaction(done=False)
    error = discord.app_commands.AppCommandError("boom")
    asyncio.run(bot_module.OwnerOnlyTree.on_error(MagicMock(), inter, error))
    inter.response.send_message.assert_awaited_once_with(bot_module.OOPS, ephemeral=True)


# =========================================================================== the public tracker server
def test_the_tracker_server_publishes_no_api_docs(tmp_path):
    from fastapi.testclient import TestClient

    from services.storage import CompanionStorage
    from web.server import create_tracker_app

    cfg = SimpleNamespace(tracker_secret_token="x" * 40, discord_default_user_id=None)
    app = create_tracker_app(cfg, CompanionStorage(tmp_path / "t.db"), MagicMock(), MagicMock())
    client = TestClient(app)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404, path
    assert client.get("/health").json() == {"ok": True}
