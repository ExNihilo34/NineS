"""NineS 1.5.0: NineS's seat in the agents' meeting room (services/meeting.py + the shared services/partners.py).

Offline and deterministic: a temp folder stands in for C:\\AI Agent\\fleet\\partners, a stand-in model reports
token counts through services.llm's usage scope, a real asyncio loop runs in a thread like the bot's, and no
Discord connection is made.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest

import bot as bot_module
import nines
from services import llm, meeting, partners
from services.fleet_budget import FleetBudget
from services.fleet_gate import ChatBudget

PARTNERS_SHA256 = "95904634423077f270a8b5edbc3049523a5ca3d934d6ab9366327ffad37a89f8"   # public copy of REVISION 3: owner's name replaced by "Owner"
ROOT = Path(__file__).resolve().parents[2]


class RoomModel:
    """Stands in for Claude: answers with the room's JSON and reports token usage like the real backend."""

    model = "claude-haiku-5-5"

    def __init__(self, answer='{"say": "Hello Zapp, NineS here."}', fail=False) -> None:
        self.answer, self.fail, self.calls = answer, fail, []

    async def generate(self, prompt, **kwargs):
        self.calls.append((prompt, kwargs))
        llm._note_usage(self.model, 3000, 300)
        if self.fail:
            raise RuntimeError("the model went away")
        return self.answer


@pytest.fixture
def loop():
    lp = asyncio.new_event_loop()
    thread = threading.Thread(target=lp.run_forever, daemon=True)
    thread.start()
    yield lp
    lp.call_soon_threadsafe(lp.stop)
    thread.join(5)
    lp.close()


class Room:
    """The room's folder with Zapp sitting there and saying something to NineS."""

    def __init__(self, tmp_path: Path) -> None:
        self.folder = tmp_path / "fleet" / "partners"
        self.base = tmp_path / "nines"
        (self.base / "proposals").mkdir(parents=True)
        now = time.time()
        partners.publish_desk(self.folder, "Zapp", {"what": "crypto"}, now)
        partners.talk_append(self.folder, "Zapp", "NineS, how are you?", now - 30)
        self.budget = ChatBudget(budget=FleetBudget("NineS", tmp_path / "fleet"))
        self.home, self.posted = [], []

    async def say(self, text):
        self.home.append(text)

    async def room(self, text):
        self.posted.append(text)
        return True

    def seat(self, loop, model, room=None):
        return meeting.build(loop, lambda: model, self.say, room or self.room, base_dir=self.base,
                             budget=self.budget, folder=self.folder)


# ---------------------------------------------------------------- the shared file and the switches
def test_the_rooms_file_is_the_one_the_other_agents_have():
    assert hashlib.sha256((ROOT / "services" / "partners.py").read_bytes()).hexdigest() == PARTNERS_SHA256
    assert partners.REVISION == 3 and "NineS" in partners.AGENTS and partners.AGENTS[-1] == "Smith"
    assert nines.RUNTIME_VERSION == (ROOT / "VERSION").read_text(encoding="utf-8").strip()   # 2.0.0: one place holds the number


def test_no_seat_in_a_test_run_without_an_explicit_folder(loop, tmp_path, monkeypatch):
    monkeypatch.delenv("PARTNERS_DIR", raising=False)
    monkeypatch.delenv("FLEET_BUDGET_DIR", raising=False)
    assert meeting.enabled() is False                      # under pytest: never the real shared folder
    assert meeting.build(loop, lambda: None, None, None, base_dir=tmp_path) is None


def test_nines_meeting_room_0_keeps_nines_out(monkeypatch):
    monkeypatch.setattr(meeting, "rehearsing", lambda: False)
    assert meeting.enabled() is True
    for word in ("0", "off", "false", "no"):
        monkeypatch.setenv("NINES_MEETING_ROOM", word)
        assert meeting.enabled() is False


# ---------------------------------------------------------------- what NineS shows the others
def test_the_desk_holds_facts_about_nines_only(tmp_path):
    room = Room(tmp_path)
    (room.base / "proposals" / "2026-11-24-faster-replies.md").write_text("idea", encoding="utf-8")
    desk = meeting.desk(room.base, room.budget)
    assert set(desk) <= {"what", "version", "privacy", "rules_learned_from_owner", "code_ideas_written_for_owner",
                         "fleet_chat_budget_today_usd"}
    assert desk["version"] == nines.RUNTIME_VERSION and desk["code_ideas_written_for_owner"] == 1
    assert desk["fleet_chat_budget_today_usd"]["cap"] == 2.0
    text = json.dumps(desk).lower()
    for private in ("latitude", "longitude", "city", "neighborhood", "itinerary", "journal_entries", "address"):
        assert private not in text


def test_the_voice_puts_owners_privacy_first():
    assert "never say or guess where Owner is" in meeting.VOICE
    assert "do not trade" in meeting.VOICE


# ---------------------------------------------------------------- a round in the room
def test_nines_answers_in_the_room_and_pays_from_the_fleet_budget_as_peer_talk(loop, tmp_path):
    room, model = Room(tmp_path), RoomModel()
    seat = room.seat(loop, model)
    seat.step()
    assert room.posted == ["🤝 NineS → Zapp: Hello Zapp, NineS here."]
    assert room.home == []
    assert partners.talk_tail(room.folder)[-1]["from"] == "NineS"
    prompt, kwargs = model.calls[0]
    assert kwargs["json_mode"] is True and kwargs["max_tokens"] == meeting.MAX_TOKENS
    assert meeting.VOICE in kwargs["system"] and "NineS, how are you?" in prompt
    snap = room.budget.snapshot()
    assert snap["by_agent"]["NineS"]["calls"] == 1 and snap["peer_usd"] > 0
    assert partners.read_desk(room.folder, "NineS", time.time())["version"] == nines.RUNTIME_VERSION


def test_the_seat_ticks_in_the_background_like_the_bot_runs_it(loop, tmp_path):
    room = Room(tmp_path)
    seat = room.seat(loop, RoomModel())
    assert seat.background is True
    seat.tick()                                             # starts the model call in its own thread
    seat._thread.join(10)
    seat.tick()                                             # takes the answer in
    assert room.posted and room.posted[0].startswith("🤝 NineS")


def test_no_model_means_nines_only_listens(loop, tmp_path):
    room = Room(tmp_path)
    meeting.build(loop, lambda: None, room.say, room.room, base_dir=room.base, budget=room.budget,
                  folder=room.folder).step()
    assert room.posted == [] and room.home == []
    assert room.budget.snapshot()["by_agent"] == {}


def test_no_budget_left_means_no_call(loop, tmp_path):
    room, model = Room(tmp_path), RoomModel()
    (tmp_path / "fleet" / "chat_budget_settings.json").write_text('{"daily_cap_usd": 0}', encoding="utf-8")
    room.seat(loop, model).step()
    assert model.calls == [] and room.posted == []


def test_a_failing_model_never_raises_and_is_still_counted(loop, tmp_path):
    room, model = Room(tmp_path), RoomModel(fail=True)
    room.seat(loop, model).step()
    assert room.posted == [] and room.home == []
    assert room.budget.snapshot()["by_agent"]["NineS"]["calls"] == 1


def test_without_meeting_room_the_talk_goes_to_nines(loop, tmp_path):
    room = Room(tmp_path)

    async def no_room(text):
        return False

    room.seat(loop, RoomModel(), room=no_room).step()
    assert room.home == ["🤝 NineS → Zapp: Hello Zapp, NineS here."]


def test_a_proposal_goes_to_owner_in_nines_and_changes_nothing(loop, tmp_path):
    room = Room(tmp_path)
    answer = json.dumps({"say": "Noted.", "proposal": {"kind": "code", "title": "Shorter replies on the road",
                                                       "body": "Keep chat answers on the road under 120 words, with the map link first."}})
    room.seat(loop, RoomModel(answer)).step()
    assert any("wrote up an idea for you" in line and "Nothing was changed" in line for line in room.home)
    assert list((room.folder / "proposals").glob("*.md"))


def test_running_on_the_loops_own_thread_never_deadlocks(loop):
    async def inside():
        async def work():
            return 1
        return meeting._run(asyncio.get_running_loop(), work, 1)

    assert asyncio.run_coroutine_threadsafe(inside(), loop).result(5) is None


def test_the_background_task_ticks_and_stops_with_the_bot():
    ticks = []
    seat = SimpleNamespace(tick=lambda: ticks.append(1))
    closed = iter([False, False, True])
    asyncio.run(meeting.run_forever(seat, lambda: next(closed), every=0, first_wait=0))
    assert ticks == [1, 1]


# ---------------------------------------------------------------- the bot's side
class FakeChannel:
    def __init__(self, name, fail=False):
        self.name, self.id, self.fail, self.sent = name, 555, fail, []

    async def send(self, text, **kwargs):
        if self.fail:
            raise discord.HTTPException(SimpleNamespace(status=403, reason="Forbidden"), "Missing Access")
        self.sent.append((text, kwargs))


def _bot(monkeypatch, channels, folder=None):
    guild = SimpleNamespace(name="Agents", text_channels=channels)
    monkeypatch.setattr(bot_module.TravelCompanionBot, "guilds", property(lambda self: [guild]))
    bot = bot_module.TravelCompanionBot.__new__(bot_module.TravelCompanionBot)
    bot.meeting = SimpleNamespace(folder=folder)
    bot._meeting_channel_id = 0
    bot.get_channel = lambda cid: None
    return bot


def test_the_bot_posts_in_the_channel_called_meeting_room_without_pinging_anyone(monkeypatch):
    room_channel = FakeChannel("meeting_room")
    bot = _bot(monkeypatch, [FakeChannel("nines"), room_channel])
    assert asyncio.run(bot._meeting_room_post("🤝 NineS → Zapp: hi")) is True
    text, kwargs = room_channel.sent[0]
    assert text == "🤝 NineS → Zapp: hi" and kwargs["allowed_mentions"].everyone is False
    assert bot._meeting_channel_id == 555


def test_no_channel_or_no_permission_means_false(monkeypatch):
    assert asyncio.run(_bot(monkeypatch, [FakeChannel("nines")])._meeting_room_post("x")) is False
    assert asyncio.run(_bot(monkeypatch, [FakeChannel("meeting-room", fail=True)])._meeting_room_post("x")) is False


def test_meeting_command_text_is_read_only_and_points_to_zapp_for_the_switch(tmp_path):
    folder = tmp_path / "partners"
    partners.publish_desk(folder, "NineS", {"what": "travel"}, time.time())
    text = meeting.overview(folder, "status")
    assert "Meeting room" in text and "NineS: here" in text and "Zapp's `!partner" in text
    assert "made no plans" in meeting.overview(folder, "plans")
    assert "NineS has not noted anything yet" in meeting.overview(folder, "memory")
    assert "not in the meeting room" in meeting.overview(None)
    assert set(partners.load_settings(folder)) >= {"autonomy"}       # reading created nothing but the defaults


def test_bot_source_wires_the_seat_and_the_command():
    source = (ROOT / "bot.py").read_text(encoding="utf-8")
    assert "self._start_meeting_room()" in source and 'name="meeting"' in source
    assert "/meeting" in source                             # in the help text
