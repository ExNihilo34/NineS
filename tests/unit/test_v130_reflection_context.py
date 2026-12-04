"""NineS 1.3.0, requirement A (token economy): the nightly reflection runs only after new chat
turns, the chat history window is anchored after the last memory summary, and ordinary chat gets
only today's section of the itinerary.

Offline and deterministic: a temp SQLite file, a fake model that records its calls, fixed dates.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from services import agent as agent_module
from services import memory as memory_module
from services import trip as trip_module
from services.agent import TravelCompanionAgent, local_today
from services.memory import HISTORY_DROP_STEP, HISTORY_HARD_CAP, RECENT_TURNS, ConversationMemory, history_drop
from services.storage import CompanionStorage
from services.trip import (
    TODAY_SECTION_CHARS,
    RouteDecision,
    Trip,
    compact_section,
    itinerary_days,
    mentioned_days,
    parse_date,
    today_section,
    trip_context,
)
from services.updates import REVIEW_MIN_TURNS, UpdateScheduler

UID = 4242


class FakeLLM:
    """Stands in for Claude: records every call, never touches the network."""

    name = "FakeLLM"

    def __init__(self) -> None:
        self.generate_calls: list[dict] = []
        self.chat_calls: list[dict] = []

    async def generate(self, prompt, **kwargs):
        self.generate_calls.append({"prompt": prompt, **kwargs})
        if kwargs.get("json_mode"):
            return json.dumps({"reflection_summary": "Reviewed the day."})
        return "- summary bullet"

    async def chat(self, messages, **kwargs):
        self.chat_calls.append({"messages": messages, **kwargs})
        return "A plain answer."

    @property
    def reflections(self) -> list[dict]:
        return [c for c in self.generate_calls if c.get("long_form") and c.get("json_mode")]


def run(coro):
    return asyncio.run(coro)


async def new_storage(tmp_path) -> CompanionStorage:
    storage = CompanionStorage(tmp_path / "nines.db")
    await storage.init_db()
    return storage


def new_agent(storage, llm) -> TravelCompanionAgent:
    agent = TravelCompanionAgent("", "", storage, location_service=None, weather_currency=None)
    agent._client = llm
    return agent


def new_scheduler(storage, llm) -> UpdateScheduler:
    async def announce(_text):
        return None
    return UpdateScheduler(new_agent(storage, llm), storage, cfg=SimpleNamespace(), announce=announce)


async def gps_stop(storage, n=1):
    """What a new GPS stop does to the reflection trigger (storage.update_location calls this)."""
    for _ in range(n):
        await storage.increment_strategy_signal(UID)


async def chat(storage, n=1, start=0):
    for i in range(start, start + n):
        await storage.add_conversation_turns(UID, f"question {i}", f"answer {i}")


# =========================================================================== nightly reflection
def test_gps_stops_alone_do_not_trigger_the_nightly_reflection(tmp_path):
    async def scenario():
        storage, llm = await new_storage(tmp_path), FakeLLM()
        await gps_stop(storage, 9)
        prof = await storage.get_strategy_profile(UID)
        assert prof.signal_count_since_reflection == 9          # 1.2.0 reflected on this alone
        await new_scheduler(storage, llm).nightly_review(UID)
        assert llm.generate_calls == []
    run(scenario())


def test_reflection_runs_after_new_chat_turns_then_waits_for_the_next_ones(tmp_path):
    async def scenario():
        storage, llm = await new_storage(tmp_path), FakeLLM()
        assert await storage.get_reflection_state(UID) is None
        await chat(storage, 2)
        await gps_stop(storage)
        await new_scheduler(storage, llm).nightly_review(UID)
        assert len(llm.reflections) == 1
        at, turn_id = await storage.get_reflection_state(UID)
        assert turn_id == await storage.latest_conversation_turn_id(UID) == 4 and at > 0

        # Next night: only GPS stops since. A fresh scheduler and agent stand for a restart.
        await gps_stop(storage, 6)
        await new_scheduler(storage, llm).nightly_review(UID)
        await new_scheduler(storage, llm).nightly_review(UID)
        assert len(llm.reflections) == 1

        # One new exchange (with the stops as signals) is enough again.
        await chat(storage, 1, start=2)
        await new_scheduler(storage, llm).nightly_review(UID)
        assert len(llm.reflections) == 2
        assert (await storage.get_reflection_state(UID))[1] == 6
    run(scenario())


def test_without_signals_a_few_turns_wait_until_there_are_enough(tmp_path):
    async def scenario():
        storage, llm = await new_storage(tmp_path), FakeLLM()
        await chat(storage, REVIEW_MIN_TURNS - 1)
        scheduler = new_scheduler(storage, llm)
        assert await scheduler.review_due(UID) is False
        await scheduler.nightly_review(UID)
        assert llm.reflections == []
        await chat(storage, 1, start=REVIEW_MIN_TURNS - 1)
        assert await storage.count_chat_turns_since_reflection(UID) == REVIEW_MIN_TURNS
        await scheduler.nightly_review(UID)
        assert len(llm.reflections) == 1
    run(scenario())


def test_a_manual_reflection_also_moves_the_marker(tmp_path):
    async def scenario():
        storage, llm = await new_storage(tmp_path), FakeLLM()
        await chat(storage, 7)
        await new_agent(storage, llm).evolve_strategy(UID)      # /strategy evolve
        assert len(llm.reflections) == 1
        assert await storage.count_chat_turns_since_reflection(UID) == 0
        await new_scheduler(storage, llm).nightly_review(UID)
        assert len(llm.reflections) == 1
    run(scenario())


def test_an_existing_database_is_migrated_safely(tmp_path):
    async def scenario():
        storage = await new_storage(tmp_path)
        now = time.time()
        with sqlite3.connect(storage.db_path) as db:           # a 1.2.0 database: no reflection_state
            db.execute("DROP TABLE reflection_state")
            for i, age in enumerate((5000, 5000, 100, 100)):
                db.execute(
                    "INSERT INTO conversation_turns (user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                    (UID, "user" if i % 2 == 0 else "assistant", f"old turn {i}", now - age),
                )
            db.execute(
                "INSERT INTO user_strategy_profile (user_id, last_reflection_at, reflection_summary) VALUES (?, ?, ?)",
                (UID, now - 1000, "kept"),
            )
        await storage.init_db()                                  # 1.3.0 starts on it
        await storage.init_db()                                  # ... and again: still fine
        with sqlite3.connect(storage.db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM reflection_state").fetchone()[0] == 0
            assert db.execute("SELECT COUNT(*) FROM conversation_turns").fetchone()[0] == 4
        assert (await storage.get_strategy_profile(UID)).reflection_summary == "kept"
        assert await storage.get_reflection_state(UID) is None
        # No marker yet: turns newer than the old profile's last_reflection_at count (one question).
        assert await storage.count_chat_turns_since_reflection(UID) == 1
        await storage.save_reflection_state(UID, await storage.latest_conversation_turn_id(UID), at=now)
        assert await storage.count_chat_turns_since_reflection(UID) == 0
    run(scenario())


def test_briefings_with_gps_signals_and_no_chat_never_reflect(tmp_path, monkeypatch):
    """The real ask(remember=False) path (morning brief, arrival briefing): it ends in
    _maybe_schedule_auto_evolve, which in 1.2.0 reflected on 4 GPS-stop signals alone."""
    agent, llm, _ = ask_setup(tmp_path, monkeypatch, auto_evolve=True)
    storage = agent.storage

    async def scenario():
        await gps_stop(storage, agent_module.AUTO_EVOLVE_SIGNAL_THRESHOLD + 3)
        answer = await agent.ask(UID, "Good morning. Write today's Morning Brief.", remember=False)
        await drain()
        assert answer == "A plain answer." and len(llm.chat_calls) == 1
        assert llm.generate_calls == []                          # no Sonnet reflection
        assert await storage.latest_conversation_turn_id(UID) == 0
        assert (await storage.get_strategy_profile(UID)).signal_count_since_reflection >= 4

        # Same signals, and now the traveler asks something: the reflection may run.
        await agent.ask(UID, "how late does the U-Bahn run tonight?")
        await drain()
        assert len(llm.reflections) == 1

        # More stops and another briefing, nothing said since: quiet again.
        await gps_stop(storage, 5)
        await agent.ask(UID, "Good morning. Write today's Morning Brief.", remember=False)
        await drain()
        assert len(llm.reflections) == 1
    run(scenario())


def test_reactions_with_gps_signals_and_no_chat_never_reflect(tmp_path, monkeypatch):
    agent, llm, _ = ask_setup(tmp_path, monkeypatch, auto_evolve=True)

    async def scenario():
        await gps_stop(agent.storage, 6)
        agent._maybe_schedule_auto_evolve(UID)                   # what bot.py does after a reaction
        await drain()
        assert llm.generate_calls == []
    run(scenario())


# =========================================================================== history window
def texts(messages):
    out = []
    for m in messages:
        content = m["content"]
        out.append(content if isinstance(content, str) else content[-1]["text"])
    return out


def test_history_window_is_anchored_after_the_last_summary(tmp_path):
    async def scenario():
        storage = await new_storage(tmp_path)
        memory = ConversationMemory(storage, lambda: None)      # no model: no background summaries
        await chat(storage, 14)                                  # turn ids 1..28
        await storage.save_conversation_summary(UID, "older chat", 12)

        summary, first = await memory.messages(UID)
        assert summary == "older chat"
        assert texts(first)[0] == "question 6" and len(first) == 16

        # More questions only append: the earlier messages stay byte-identical (cacheable prefix),
        # where 1.2.0's "newest 16" window would have started two turns later each time.
        previous = first
        for i in range(14, 19):
            await chat(storage, 1, start=i)
            _, current = await memory.messages(UID)
            assert len(current) == len(previous) + 2
            assert current[:len(previous)] == previous
            previous = current
        assert len(previous) == 26 > RECENT_TURNS

        # The next summary moves the anchor; the window starts right after it.
        await storage.save_conversation_summary(UID, "older chat, updated", 22)
        summary, after = await memory.messages(UID)
        assert summary == "older chat, updated"
        assert texts(after)[0] == "question 11" and len(after) == 16
    run(scenario())


def test_without_a_summary_the_window_is_the_newest_turns_as_before(tmp_path):
    async def scenario():
        storage = await new_storage(tmp_path)
        memory = ConversationMemory(storage, lambda: None)
        await chat(storage, 12)
        summary, messages = await memory.messages(UID)
        assert summary == "" and len(messages) == RECENT_TURNS
        assert texts(messages)[0] == "question 4" and texts(messages)[-1] == "answer 11"
    run(scenario())


def test_history_window_has_a_hard_cap(tmp_path):
    assert [history_drop(n) for n in (0, 16, 40, 42, 48, 50, 56, 58)] == [0, 0, 0, 8, 8, 16, 16, 24]
    assert HISTORY_HARD_CAP == 40 and HISTORY_DROP_STEP % 2 == 0

    async def scenario():
        storage = await new_storage(tmp_path)
        memory = ConversationMemory(storage, lambda: None)      # summaries never get written
        await chat(storage, 1)
        await storage.save_conversation_summary(UID, "start", 2)
        starts = []
        for i in range(1, 60):
            await chat(storage, 1, start=i)
            _, messages = await memory.messages(UID)
            assert len(messages) <= HISTORY_HARD_CAP
            assert messages[0]["role"] == "user" and messages[-1]["role"] == "assistant"
            starts.append(texts(messages)[0])
        assert len(messages) > HISTORY_HARD_CAP - HISTORY_DROP_STEP
        # The start of the window moves in steps, not on every question.
        changes = sum(1 for a, b in zip(starts, starts[1:]) if a != b)
        assert 0 < changes <= (59 * 2) // HISTORY_DROP_STEP
    run(scenario())


def test_summarizing_keeps_the_recent_turns_and_the_anchor_follows(tmp_path):
    async def scenario():
        storage, llm = await new_storage(tmp_path), FakeLLM()
        memory = ConversationMemory(storage, lambda: llm)
        await chat(storage, 14)
        assert await memory.summarize(UID) is True
        assert len(llm.generate_calls) == 1
        summary, messages = await memory.messages(UID)
        assert summary == "- summary bullet"
        assert len(messages) == RECENT_TURNS and texts(messages)[0] == "question 6"
        assert await memory.summarize(UID) is False              # nothing new: no second call
        assert len(llm.generate_calls) == 1
    run(scenario())


# =========================================================================== itinerary in context
ITINERARY = (
    "✈️ **Berlin itinerary · Fri Nov 13 – Thu Nov 19, 2026**\n\n"
    "**Fri Nov 13**\nMorning: Brandenburg Gate walk.\nEvening: Friday-only techno at Tresor.\n\n"
    "**Sat Nov 14**\nMorning: Topography of Terror.\nAfternoon: Checkpoint Charlie saturday-marker.\n\n"
    "**Sun Nov 15**\nMorning: Mauerpark flea market sunday-marker.\n\n"
    "**Tue Nov 17**\nMorning: Stasi Museum tuesday-marker.\n\n"
    "**Before you go**\n- Book the Reichstag dome before-you-go-marker.\n"
)


def berlin_trip(**overrides) -> Trip:
    data = dict(destination="Berlin, Germany", city="Berlin", country="Germany", country_code="DE",
                lat=52.52, lon=13.405, start="2026-11-13", end="2026-11-19",
                interests="Cold War history, EDM", itinerary=ITINERARY)
    data.update(overrides)
    return Trip(**data)


def test_itinerary_is_cut_into_day_sections():
    days = itinerary_days(berlin_trip(), date(2026, 11, 14))
    assert [d for d, _ in days] == [date(2026, 11, 13), date(2026, 11, 14), date(2026, 11, 15), date(2026, 11, 17)]
    assert "before-you-go-marker" not in days[-1][1]
    other = berlin_trip(itinerary="## Day 1: Arrival\nCheck in.\n## Day 2 · Saturday, November 14\nMuseums.\n")
    assert [d for d, _ in itinerary_days(other)] == [date(2026, 11, 13), date(2026, 11, 14)]


def test_chat_context_holds_only_todays_section():
    block = trip_context(berlin_trip(), today=date(2026, 11, 14))
    assert "today is Day 2 (Sat Nov 14)" in block
    assert "Topography of Terror" in block and "saturday-marker" in block
    for other_day in ("Tresor", "sunday-marker", "tuesday-marker", "before-you-go-marker"):
        assert other_day not in block
    assert len(block) < len(ITINERARY)


def test_a_day_without_a_section_gets_a_one_line_pointer_not_the_whole_trip():
    trip = berlin_trip()
    gap = today_section(trip, date(2026, 11, 16))                # Monday: nothing planned
    assert "\n" not in gap
    assert "no section for today (Mon Nov 16)" in gap and "Next planned day: Tue Nov 17" in gap
    before = trip_context(trip, today=date(2026, 11, 10))        # before the trip
    assert "Next planned day: Fri Nov 13" in before and "saturday-marker" not in before
    assert "ON this trip" not in before
    after = today_section(trip, date(2026, 11, 18))              # after the last planned day
    assert "\n" not in after and "no section for today" in after and "marker" not in after
    assert trip_context(berlin_trip(itinerary=""), today=date(2026, 11, 14)).count("\n") == 2


# --------------------------------------------------------------------------- review fixes
def test_date_parsing_for_trip_requests_still_works():
    """Regression: the first 1.3.0 build shadowed trip.py's month table and broke this."""
    today = date(2026, 11, 9)
    assert parse_date("Nov 13", today) == date(2026, 11, 13)
    assert parse_date("13 November", today) == date(2026, 11, 13)
    assert parse_date("11/13", today) == date(2026, 11, 13)
    assert trip_module.parse_date_range("Nov 13 - Nov 19", today) == (date(2026, 11, 13), date(2026, 11, 19))


MAPS = "https://www.google.com/maps/search/?api=1&query=52.5163%2C13.3777&query_place_id=ChIJiQnyVcZRqEcRY0xnhE77uyY"
DIRECTIONS = "https://www.google.com/maps/dir/?api=1&destination=52.5163%2C13.3777&travelmode=transit"


def linked_day(stops: int) -> str:
    lines = ["**Sat Nov 14**"]
    for part in ("Morning", "Afternoon", "Evening"):
        lines.append(f"{part}:")
        for i in range(stops):
            lines.append(f"- **[{part} stop {i}](<{MAPS}>)** · [🧭](<{DIRECTIONS}>), a short note on what to do there.")
    lines.append("Evening-end-marker: last train 00:30.")
    return "\n".join(lines)


def test_a_day_with_map_links_is_not_cut_off_before_the_evening():
    day = linked_day(4)
    assert len(day) > 3000                                       # far over the old 1,800 cap
    trip = berlin_trip(itinerary="**Fri Nov 13**\nArrive.\n\n" + day + "\n\n**Sun Nov 15**\nRest.\n")
    block = trip_context(trip, today=date(2026, 11, 14))
    assert "Evening stop 3" in block and "Evening-end-marker" in block
    assert "http" not in block and "🧭" not in block and "](" not in block
    assert "**Morning stop 0**, a short note" in block             # the visible text stays
    assert compact_section("see [Tresor](https://tresorberlin.com) or (<https://x.example/a>) now") == "see Tresor or now"
    assert trip.itinerary.count("http") == 24                     # the saved itinerary keeps its links


def test_an_overlong_day_is_cut_on_a_line_boundary():
    assert TODAY_SECTION_CHARS == 4000
    lines = ["**Sat Nov 14**"] + [f"line {i:03d} " + "x" * 90 for i in range(80)]
    section = compact_section("\n".join(lines))
    kept = section.splitlines()
    assert len(section) <= TODAY_SECTION_CHARS + 80
    assert kept[-1].startswith("(rest of this day left out")
    assert all(ln in lines for ln in kept[:-1])                   # every kept line is whole
    assert kept[:-1] == lines[:len(kept) - 1] and len(kept) > 30
    short = "**Sat Nov 14**\nMorning: walk."
    assert compact_section(short) == short


@pytest.mark.parametrize("question, expected", [
    ("what's the plan for tomorrow?", [date(2026, 11, 15)]),
    ("where's dinner tomorrow night", [date(2026, 11, 15)]),
    ("what are we doing tomorrow morning?", [date(2026, 11, 15)]),
    ("what about the day after tomorrow", [date(2026, 11, 16)]),
    ("anything booked for Tuesday?", [date(2026, 11, 17)]),
    ("what's on Nov 17", [date(2026, 11, 17)]),
    ("what's on 17 November?", [date(2026, 11, 17)]),
    ("and on 11/17?", [date(2026, 11, 17)]),
    ("what's planned for the 17th", [date(2026, 11, 17)]),
    ("what did we do yesterday", [date(2026, 11, 13)]),
    ("tomorrow or Tuesday for the museum?", [date(2026, 11, 15), date(2026, 11, 17)]),
    ("how late does the U-Bahn run tonight?", []),
    ("what's on today, Saturday?", []),
    ("grammar 5 and a summary 12", []),
])
def test_days_a_question_asks_about(question, expected):
    assert mentioned_days(question, berlin_trip(), date(2026, 11, 14)) == expected


def test_asking_about_tomorrow_adds_that_days_section_to_todays():
    trip = berlin_trip()
    for question in ("what's the plan for tomorrow?", "where's dinner tomorrow night",
                     "what are we doing tomorrow morning?"):
        block = trip_context(trip, today=date(2026, 11, 14), prompt=question)
        assert "saturday-marker" in block and "sunday-marker" in block, question
        assert "asks about Sun Nov 15" in block
        for other_day in ("Tresor", "tuesday-marker", "before-you-go-marker"):
            assert other_day not in block
    tuesday = trip_context(trip, today=date(2026, 11, 14), prompt="anything booked for Tuesday?")
    assert "saturday-marker" in tuesday and "tuesday-marker" in tuesday and "sunday-marker" not in tuesday
    gap = trip_context(trip, today=date(2026, 11, 15), prompt="and tomorrow?")     # Monday has no section
    assert "sunday-marker" in gap and "asks about Mon Nov 16: the itinerary has no section" in gap
    plain = trip_context(trip, today=date(2026, 11, 14), prompt="how late does the U-Bahn run?")
    assert plain == trip_context(trip, today=date(2026, 11, 14))


@pytest.mark.parametrize("heading", [
    "**Sat Nov 14**",
    "## Saturday, November 14th",
    "**Nov 14th**",
    "Saturday, 14 November",
    "### Sat 14th Nov",
    "Sat 11/14",
    "🗓️ **Sat Nov 14**",
    "- Sat Nov 14",
    "* **Sat, Nov 14** — Mitte & Kreuzberg",
    "Day 2: Museums and Mitte",
    "Day 2",
    "**Day 2 · Sat Nov 14 · Mitte**",
])
def test_day_headings_are_recognised_in_common_shapes(heading):
    trip = berlin_trip(itinerary=f"**Fri Nov 13**\nArrive.\n\n{heading}\nMorning: heading-day-marker.\n\n**Sun Nov 15**\nRest.\n")
    days = itinerary_days(trip, date(2026, 11, 14))
    assert [d for d, _ in days] == [date(2026, 11, 13), date(2026, 11, 14), date(2026, 11, 15)]
    assert "heading-day-marker" in days[1][1]


@pytest.mark.parametrize("sentence", [
    "Monday Nov 16 the museums are closed.",
    "Sat Nov 14 is the big club night",
    "Sat Nov 14: we sleep in and take it easy.",
    "Day 2 is the long one, pace yourself.",
    "11/14 was the original date",
    "Morning: Topography of Terror",
    "May 5 people join us",
])
def test_a_body_sentence_that_starts_with_a_date_is_not_a_heading(sentence):
    trip = berlin_trip(itinerary=f"**Fri Nov 13**\nArrive.\n{sentence}\nfriday-tail-marker\n\n**Sun Nov 15**\nRest.\n")
    days = itinerary_days(trip, date(2026, 11, 13))
    assert [d for d, _ in days] == [date(2026, 11, 13), date(2026, 11, 15)]
    assert sentence in days[0][1] and "friday-tail-marker" in days[0][1]


def test_an_itinerary_without_recognisable_days_is_sent_as_before_and_logged_once(caplog):
    loose = "Just wander around Kreuzberg and eat well. unparsed-marker\n" + "More ideas. " * 600
    trip = berlin_trip(itinerary=loose, updated_at=1234.5)
    trip_module._unparsed_logged.clear()
    with caplog.at_level("INFO", logger=trip_module.logger.name):
        first = trip_context(trip, today=date(2026, 11, 14))
        second = trip_context(trip, today=date(2026, 11, 14), prompt="and tomorrow?")
    assert first == second
    assert first.endswith("\nItinerary:\n" + loose[:5000]) and "unparsed-marker" in first
    assert first == trip_context(trip, today=date(2026, 11, 14), full=True)      # exactly the 1.2.0 block
    assert len([r for r in caplog.records if "No day sections recognised" in r.getMessage()]) == 1


def test_the_whole_itinerary_is_still_available_on_request():
    block = trip_context(berlin_trip(), today=date(2026, 11, 14), full=True)
    for part in ("Tresor", "saturday-marker", "sunday-marker", "tuesday-marker", "before-you-go-marker"):
        assert part in block
    assert berlin_trip().itinerary == ITINERARY                   # what /itinerary show posts is untouched


def test_today_is_the_date_where_the_traveler_is():
    late_utc = datetime(2026, 11, 13, 23, 30, tzinfo=timezone.utc)
    assert local_today("Europe/Berlin", now=late_utc) == date(2026, 11, 14)
    assert local_today("America/Los_Angeles", now=late_utc) == date(2026, 11, 13)
    assert local_today("Not/AZone", now=late_utc) == date(2026, 11, 13)
    assert local_today(None, now=late_utc) == date(2026, 11, 13)


async def drain():
    """Let the background check that ask() scheduled run to its end."""
    for _ in range(200):
        pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        if not pending:
            return
        await asyncio.wait(pending, timeout=5)


def ask_setup(tmp_path, monkeypatch, auto_evolve=False):
    storage = run(new_storage(tmp_path))
    llm = FakeLLM()
    agent = new_agent(storage, llm)
    state = SimpleNamespace(latitude=52.52, longitude=13.405, city="Berlin", region="Berlin", country_code="DE")
    weather = SimpleNamespace(timezone="Europe/Berlin")

    async def live_context(_user_id):
        return "=== LIVE CONTEXT ===", state, weather, None

    asked_zones = []

    def fixed_today(tz_name, now=None):
        asked_zones.append(tz_name)
        return date(2026, 11, 14)

    async def no_places(*_args, **_kwargs):
        return []

    agent.location_service = SimpleNamespace(find_nearby_places=no_places)      # no Google calls
    monkeypatch.setattr(agent, "build_live_context_block", live_context)
    if not auto_evolve:
        monkeypatch.setattr(agent, "_maybe_schedule_auto_evolve", lambda _uid: None)
    monkeypatch.setattr(agent.memory, "_maybe_summarize", lambda _uid: None)   # no background tasks
    monkeypatch.setattr(agent_module, "get_trip", lambda _uid: berlin_trip())
    monkeypatch.setattr(trip_module, "get_trip", lambda _uid: berlin_trip())
    monkeypatch.setattr(agent_module, "local_today", fixed_today)
    monkeypatch.setattr(agent_module, "get_setting", lambda _key, default=None: default)
    return agent, llm, asked_zones


def test_asking_about_tomorrow_in_chat_sends_both_days(tmp_path, monkeypatch):
    agent, llm, _ = ask_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(agent.trips, "should_check", lambda _uid, _prompt: False)
    run(agent.ask(UID, "where's dinner tomorrow night"))
    prompt = sent_prompt(llm)
    assert "saturday-marker" in prompt and "sunday-marker" in prompt
    for other_day in ("Tresor", "tuesday-marker", "before-you-go-marker"):
        assert other_day not in prompt


def test_the_real_tomorrow_questions_are_not_swallowed_by_the_trip_router_gate(tmp_path, monkeypatch):
    """should_check stays as it was: these go down the ordinary on-trip path (no routing call)."""
    agent, llm, _ = ask_setup(tmp_path, monkeypatch)
    for question in ("what's the plan for tomorrow?", "where's dinner tomorrow night",
                     "what are we doing tomorrow morning?"):
        assert agent.trips.should_check(UID, question) is False


def sent_prompt(llm) -> str:
    assert len(llm.chat_calls) == 1
    return texts(llm.chat_calls[0]["messages"])[-1]


def test_ordinary_chat_on_the_trip_sends_only_todays_section(tmp_path, monkeypatch):
    agent, llm, asked_zones = ask_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(agent.trips, "should_check", lambda _uid, _prompt: False)
    answer = run(agent.ask(UID, "how late does the U-Bahn run tonight?"))
    assert answer == "A plain answer."
    prompt = sent_prompt(llm)
    assert asked_zones == ["Europe/Berlin"]
    assert "=== SAVED TRIP ===" in prompt and "saturday-marker" in prompt
    for other_day in ("Tresor", "sunday-marker", "tuesday-marker", "before-you-go-marker"):
        assert other_day not in prompt
    assert llm.generate_calls == []                              # no reflection, no routing call


def test_an_explicit_trip_question_still_gets_the_whole_itinerary(tmp_path, monkeypatch):
    agent, llm, _ = ask_setup(tmp_path, monkeypatch)

    async def route(_uid, _prompt, _previous=""):
        return RouteDecision(intent="trip_question")

    monkeypatch.setattr(agent.trips, "should_check", lambda _uid, _prompt: True)
    monkeypatch.setattr(agent.trips, "route", route)
    run(agent.ask(UID, "what's on my itinerary for Tuesday?"))
    prompt = sent_prompt(llm)
    for part in ("Tresor", "saturday-marker", "sunday-marker", "tuesday-marker", "before-you-go-marker"):
        assert part in prompt
