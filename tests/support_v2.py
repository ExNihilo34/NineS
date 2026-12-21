"""Shared stand-ins for the 2.x tests: a bot with a real (temporary) database, no Discord, no network, no model."""
from __future__ import annotations

import asyncio
import itertools
from datetime import datetime
from types import SimpleNamespace

import bot as bot_module
from config import Config
from services.agent import TravelCompanionAgent
from services.fleet_budget import FleetBudget
from services.fleet_gate import ChatBudget
from services.storage import CompanionStorage

UID = 4242
NOON = datetime(2026, 12, 20, 12, 0, 0)
_ids = itertools.count(1)


class Weather:
    def __init__(self):
        self.calls = 0

    async def get_local_weather(self, lat, lon):
        self.calls += 1
        return SimpleNamespace(timezone="America/Los_Angeles", temp_f=41, temp_c=5, condition="Overcast",
                               precip_probability=20)

    async def get_country_context(self, cc):
        self.calls += 1
        return SimpleNamespace(usd_to_local_rate=1.0, currency_code="USD", emergency_number="911")

    async def get_daily_forecast(self, lat, lon, start, end):
        return None


class Followup:
    def __init__(self):
        self.sent: list = []
        self.embeds: list = []
        self.views: list = []

    async def send(self, content=None, **kwargs):
        self.sent.append(content or "")
        if kwargs.get("embed") is not None:
            self.embeds.append(kwargs["embed"])
        if kwargs.get("view") is not None:
            self.views.append(kwargs["view"])
        return SimpleNamespace(jump_url="https://discord.example/m")


def interaction():
    """(interaction, followup) for calling a slash command's callback directly."""
    followup = Followup()

    async def defer(**_kwargs):
        return None

    async def send_message(content=None, **kwargs):
        await followup.send(content, **kwargs)

    inter = SimpleNamespace(user=SimpleNamespace(id=UID),
                            response=SimpleNamespace(defer=defer, send_message=send_message, is_done=lambda: False),
                            followup=followup, channel_id=1, channel=None, id=next(_ids))
    return inter, followup


def run(coro):
    async def settled():
        result = await coro
        await asyncio.sleep(0.02)
        return result
    return asyncio.run(settled())


def config(tmp_path, **over) -> Config:
    values = dict(
        discord_bot_token="fake", discord_default_user_id=UID, discord_alert_channel_id=None,
        allowed_discord_user_ids=frozenset({UID}), gemini_api_key="", gemini_model="gemini-2.5-flash",
        google_maps_api_key=None, tracker_host="127.0.0.1", tracker_port=8765,
        public_tracker_url="http://localhost:8765", tracker_secret_token="x" * 40,
        proactive_distance_meters=500.0, proactive_cooldown_minutes=20, dwell_minutes=15,
        dwell_radius_meters=120.0, location_history_days=90, db_path=tmp_path / "nines.db",
    )
    values.update(over)
    return Config(**values)


def make_world(tmp_path, **cfg_over):
    """A bot, its agent and storage on a temporary database. Call inside a test (not async)."""
    async def build():
        storage = CompanionStorage(tmp_path / "nines.db")
        await storage.init_db()
        cfg = config(tmp_path, **cfg_over)
        agent = TravelCompanionAgent("", "", storage, location_service=None, weather_currency=None)
        agent.weather_currency = Weather()
        agent.chat_budget = ChatBudget(FleetBudget("NineS", tmp_path / "fleet", now=lambda: NOON))
        bot = bot_module.TravelCompanionBot(cfg, storage, agent.location_service, agent.weather_currency, agent)
        return SimpleNamespace(bot=bot, agent=agent, storage=storage, cfg=cfg, tmp=tmp_path)
    return asyncio.run(build())


def command(world, name: str):
    cmd = world.bot.tree
    for part in name.split():
        cmd = cmd.get_command(part)
    return cmd


async def add_point(storage, uid=UID, lat=47.6062, lon=-122.3321, when=None, device=None, source="location"):
    return await storage.upsert_location(
        user_id=uid, latitude=lat, longitude=lon, neighborhood="Downtown", city="Seattle", region="WA",
        country="United States", country_code="US", formatted_address="1 Main St", source=source,
        recorded_at=when, device=device)
