from __future__ import annotations

import asyncio
import json
import math
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from bot import TravelCompanionBot, split_discord_message
from config import Config, load_config
from services.agent import TravelCompanionAgent
from services.journal import TravelJournalService
from services.location import (
    GeoPlace,
    LocationService,
    NearbyPlace,
    extract_coordinates_from_text,
    haversine_meters,
)
from services.storage import CompanionStorage
from services.tts import resolve_tts_lang
from services.weather_currency import WeatherAndCurrencyService, WeatherSnapshot
from web.server import create_tracker_app


class DebugReport:
    def __init__(self) -> None:
        self.passed: list[str] = []
        self.failed: list[tuple[str, str]] = []

    def check(self, name: str, condition: bool, detail: str = "") -> None:
        if condition:
            self.passed.append(name)
            print(f"  [PASS] {name}")
        else:
            self.failed.append((name, detail))
            print(f"  [FAIL] {name} -> {detail}")


async def run_debug_suite() -> int:
    report = DebugReport()
    start_ts = time.time()
    print("=" * 76)
    print("🛰️  NineS AUTONOMOUS DEBUGGING, FUZZING & STRESS-TEST SESSION")
    print("=" * 76)

    # -------------------------------------------------------------------------
    # PHASE 1: Configuration & Security Validation
    # -------------------------------------------------------------------------
    print("\n[Phase 1] Configuration & Security Invariants")
    try:
        cfg = load_config()
        report.check(
            "Config loads real .env credentials",
            bool(cfg.discord_bot_token and (cfg.anthropic_api_key or cfg.gemini_api_key) and cfg.discord_default_user_id),
            "Missing token/key/user_id",
        )
        report.check(
            "Tracker secret token >= 24 chars",
            len(cfg.tracker_secret_token) >= 24,
            f"Length was {len(cfg.tracker_secret_token)}",
        )
        report.check(
            "Owner Discord ID locked in allowed_discord_user_ids",
            cfg.discord_default_user_id in cfg.allowed_discord_user_ids,
        )
    except Exception as exc:
        report.check("Config load", False, str(exc))

    # bot.py appends each reply's timing to <AGENT_DIR>/logs/metrics.jsonl. The fake replies below must
    # never land in the real file, so point it at the temp folder for the whole session.
    with tempfile.TemporaryDirectory() as tmp_dir, patch("bot.AGENT_DIR", Path(tmp_dir)):
        db_path = Path(tmp_dir) / "debug_stress.db"
        storage = CompanionStorage(db_path)
        await storage.init_db()
        uid = 900000000000000006

        # ---------------------------------------------------------------------
        # PHASE 2: High-Concurrency SQLite WAL Stress Test (60 simultaneous writes)
        # ---------------------------------------------------------------------
        print("\n[Phase 2] High-Concurrency SQLite WAL Stress Test (60 simultaneous writes)")
        try:
            async def _hammer_location(i: int) -> Any:
                return await storage.upsert_location(
                    user_id=uid,
                    latitude=35.6590 + (i * 0.00001),
                    longitude=139.7000 + (i * 0.00001),
                    neighborhood="Shibuya",
                    city="Tokyo",
                    region="Tokyo",
                    country="Japan",
                    country_code="JP",
                    formatted_address="Shibuya, Tokyo",
                    accuracy_m=8.5,
                    source="stress_test",
                )

            async def _hammer_journal(i: int) -> Any:
                return await storage.add_journal_entry(
                    user_id=uid,
                    entry_type="note",
                    title=f"Entry {i}",
                    body=f"Concurrent journal test {i}",
                    rating=(i % 5) + 1,
                )

            async def _hammer_feedback(i: int) -> Any:
                return await storage.log_feedback(
                    user_id=uid,
                    sentiment="positive" if i % 2 == 0 else "negative",
                    emoji="👍" if i % 2 == 0 else "👎",
                    message_excerpt=f"Feedback {i}",
                )

            tasks = (
                [_hammer_location(i) for i in range(25)]
                + [_hammer_journal(i) for i in range(20)]
                + [_hammer_feedback(i) for i in range(15)]
            )
            results = await asyncio.gather(*tasks, return_exceptions=True)
            errors = [r for r in results if isinstance(r, BaseException)]
            report.check(
                "60 concurrent SQLite writes (location + journal + feedback) without lock errors",
                len(errors) == 0,
                f"{len(errors)} errors: {errors[:3]}",
            )
        except Exception:
            report.check("SQLite concurrency stress test", False, traceback.format_exc())

        # ---------------------------------------------------------------------
        # PHASE 3: Dwell / Stop Detection & Multi-Stop Timeline Accuracy
        # ---------------------------------------------------------------------
        print("\n[Phase 3] Dwell / Stop Detection & Multi-Stop Timeline Accuracy")
        try:
            uid_dwell = 999001
            s1 = await storage.upsert_location(
                uid_dwell, 35.7148, 139.7967, "Asakusa", "Tokyo", "Tokyo", "Japan", "JP",
                "2-3-1 Asakusa, Taito City, Tokyo", dwell_minutes_threshold=15, dwell_radius_meters=120.0
            )
            report.check("First ping at Asakusa does not prematurely create a 15-min stop", s1.active_stop_id is None)

            import aiosqlite
            async with aiosqlite.connect(db_path) as conn:
                await conn.execute(
                    "UPDATE user_state SET dwell_started_at = ? WHERE user_id = ?",
                    (time.time() - 20 * 60, uid_dwell),
                )
                await conn.commit()

            s2 = await storage.upsert_location(
                uid_dwell, 35.7150, 139.7968, "Asakusa", "Tokyo", "Tokyo", "Japan", "JP",
                "2-3-1 Asakusa, Taito City, Tokyo", dwell_minutes_threshold=15, dwell_radius_meters=120.0
            )
            report.check("Staying 20 min within 120m logs confirmed TripStop #1", s2.active_stop_id is not None)

            async with aiosqlite.connect(db_path) as conn:
                await conn.execute(
                    "UPDATE user_state SET dwell_started_at = ? WHERE user_id = ?",
                    (time.time() - 35 * 60, uid_dwell),
                )
                await conn.commit()

            s3 = await storage.upsert_location(
                uid_dwell, 35.7151, 139.7969, "Asakusa", "Tokyo", "Tokyo", "Japan", "JP",
                "2-3-1 Asakusa, Taito City, Tokyo", dwell_minutes_threshold=15, dwell_radius_meters=120.0
            )
            stops_now = await storage.get_stops_since(uid_dwell, time.time() - 7200)
            report.check(
                "Continued stay updates existing TripStop duration without duplicating rows",
                len(stops_now) == 1 and round(stops_now[0].duration_minutes) >= 35,
                f"Got {len(stops_now)} stops: {stops_now}",
            )

            s4 = await storage.upsert_location(
                uid_dwell, 35.6938, 139.7034, "Shinjuku", "Tokyo", "Tokyo", "Japan", "JP",
                "Shinjuku, Tokyo", dwell_minutes_threshold=15, dwell_radius_meters=120.0
            )
            report.check(
                "Moving outside dwell radius resets active_stop_id for next stop",
                s4.active_stop_id is None and round(s4.current_dwell_minutes) == 0,
            )
        except Exception:
            report.check("Dwell / Stop simulation", False, traceback.format_exc())

        # ---------------------------------------------------------------------
        # PHASE 4: FastAPI Webhook Fuzzing, GPS Jitter vs Transit Speed & Security
        # ---------------------------------------------------------------------
        print("\n[Phase 4] FastAPI /api/location Fuzzing, GPS Jitter vs Transit Speed & Security")
        loc_service = LocationService(None)
        wc_service = WeatherAndCurrencyService()
        proactive_calls: list[int] = []

        async def _fake_proactive(u: int) -> bool:
            proactive_calls.append(u)
            return True

        test_cfg = Config(
            discord_bot_token="fake",
            discord_default_user_id=uid,
            discord_alert_channel_id=None,
            allowed_discord_user_ids=frozenset({uid}),
            gemini_api_key="",
            gemini_model="gemini-2.5-flash",
            google_maps_api_key=None,
            tracker_host="127.0.0.1",
            tracker_port=8765,
            public_tracker_url="http://localhost:8765",
            tracker_secret_token="super_secret_token_for_testing_1234567890",
            proactive_distance_meters=500.0,
            proactive_cooldown_minutes=20,
            dwell_minutes=15,
            dwell_radius_meters=120.0,
            location_history_days=90,
            db_path=db_path,
        )

        with patch.object(
            loc_service,
            "reverse_geocode",
            AsyncMock(
                return_value=GeoPlace(
                    35.6595, 139.7004, "Shibuya", "Tokyo", "Tokyo", "Japan", "JP", "Shibuya, Tokyo"
                )
            ),
        ), patch.object(
            wc_service,
            "get_local_weather",
            AsyncMock(
                return_value=WeatherSnapshot(
                    68.0, 20.0, 67.0, 19.4, "Clear sky", 10, 5.2, "Asia/Tokyo"
                )
            ),
        ), patch.object(
            wc_service,
            "get_usd_exchange_rate",
            AsyncMock(return_value=152.40),
        ):
            app = create_tracker_app(test_cfg, storage, loc_service, wc_service, _fake_proactive)
            client = TestClient(app)

            r_html = client.get("/tracker")
            report.check(
                "GET /tracker returns 200 and does NOT leak tracker_secret_token in HTML",
                r_html.status_code == 200 and test_cfg.tracker_secret_token not in r_html.text,
            )

            r_unauth = client.post("/api/location", json={"lat": 35.6, "lon": 139.7, "token": "wrong"})
            report.check("Rejects bad token with HTTP 401", r_unauth.status_code == 401)

            r_forbidden = client.post(
                "/api/location",
                json={
                    "user_id": 111111111,
                    "lat": 35.6,
                    "lon": 139.7,
                    "token": test_cfg.tracker_secret_token,
                },
            )
            report.check("Rejects non-owner user_id with HTTP 403", r_forbidden.status_code == 403)

            for bad_payload in (
                {"lat": 95.0, "lon": 139.7},
                {"lat": 35.6, "lon": -195.0},
                {"lat": "not_a_number", "lon": 139.7},
                {"lat": None, "lon": None},
            ):
                bp = dict(bad_payload, token=test_cfg.tracker_secret_token, user_id=uid)
                r_bad = client.post("/api/location", json=bp)
                report.check(f"Rejects malformed coords {bad_payload} with HTTP 400", r_bad.status_code == 400)

            r_ot = client.post(
                f"/api/location?token={test_cfg.tracker_secret_token}&user_id={uid}",
                json={"_type": "lwt"},
            )
            report.check(
                "OwnTracks non-location packet (_type=lwt) returns 200 []",
                r_ot.status_code == 200 and r_ot.json() == [],
            )

            # Bug #2 Regression Test: 25m GPS jitter in <1 second MUST NOT falsely trigger in_transit
            client.post(
                "/api/location",
                json={"user_id": uid, "lat": 35.65950, "lon": 139.70040, "token": test_cfg.tracker_secret_token},
            )
            r_jitter = client.post(
                "/api/location",
                json={"user_id": uid, "lat": 35.65965, "lon": 139.70045, "token": test_cfg.tracker_secret_token},
            )
            report.check(
                "Regression Check (Bug #2): 20m GPS jitter in <1s does NOT falsely trigger in_transit",
                r_jitter.json().get("in_transit") is False,
                f"Got: {r_jitter.json()}",
            )

            # High-speed train jump (3.3 km in <1s) MUST trigger in_transit=True and suppress alert
            r_train = client.post(
                "/api/location",
                json={"user_id": uid, "lat": 35.6895, "lon": 139.7004, "token": test_cfg.tracker_secret_token},
            )
            report.check(
                "Detects high-speed train movement (>6 m/s & >=150m) as in_transit=True",
                r_train.json().get("in_transit") is True and r_train.json().get("briefing_sent") is False,
            )

        # ---------------------------------------------------------------------
        # PHASE 5: Coordinate Parsing, Message Splitting, XSS & Strategy JSON Fence Bug
        # ---------------------------------------------------------------------
        print("\n[Phase 5] Coordinate Extraction, Discord Message Splitting, XSS & Strategy Evolution")
        report.check(
            "Extracts coords from Google Maps @ URL",
            extract_coordinates_from_text("https://www.google.com/maps/place/Tokyo/@35.659512,139.700411,17z")
            == (35.659512, 139.700411),
        )
        report.check(
            "Extracts coords from Apple Maps URL",
            extract_coordinates_from_text("https://maps.apple.com/?ll=48.858370,2.294481&q=Pin")
            == (48.858370, 2.294481),
        )

        giant_no_newlines = "A" * 4500
        chunks = split_discord_message(giant_no_newlines, max_len=1950)
        report.check(
            "split_discord_message safely chunks 4500-char unbroken string under 1950 chars",
            len(chunks) == 3 and all(len(c) <= 1950 for c in chunks),
        )

        agent = TravelCompanionAgent("", "gemini-2.5-flash", storage, loc_service, wc_service)
        await agent.log_user_moment(
            uid,
            note='<script>alert("xss")</script> Great espresso!',
            rating=5,
            media_url='https://example.com/photo.jpg" onload="alert(1)',
        )
        _, html_export, _ = await agent.export_travel_journal_files(uid, days=7)
        report.check(
            "Journal HTML export escapes <script> and attribute injection payloads",
            "<script>alert" not in html_export and "&lt;script&gt;" in html_export,
        )

        # Bug #4 Regression Test: evolve_strategy handles ```json ... ``` markdown fences and clamps out-of-bounds thresholds
        fake_client = MagicMock()
        fenced_payload = (
            "```json\n"
            + json.dumps(
                {
                    "learned_preferences": ["Loves third-wave coffee", "Prefers quiet side-streets"],
                    "communication_rules": ["Keep briefings under 120 words"],
                    "preferred_walk_miles": 0.9,
                    "effective_distance_meters": 99999,  # out of bounds -> should clamp to 1200.0
                    "effective_dwell_minutes": 2,        # out of bounds -> should clamp to 10
                    "effective_cooldown_minutes": 5,     # out of bounds -> should clamp to 15
                    "reflection_summary": "Clamped thresholds and parsed fenced JSON.",
                }
            )
            + "\n```"
        )
        # NineS talks to Claude or Gemini through services/llm.py, so fake that layer.
        fake_client.name = "FakeLLM"
        fake_client.model = "fake"
        fake_client.generate = AsyncMock(return_value=fenced_payload)
        agent._client = fake_client

        evolved = await agent.evolve_strategy(uid)
        report.check(
            "Regression Check (Bug #4): evolve_strategy parses ```json fenced output and clamps safety bounds",
            evolved.effective_distance_meters == 1200.0
            and evolved.effective_dwell_minutes == 10
            and evolved.effective_cooldown_minutes == 15
            and "Loves third-wave coffee" in evolved.learned_preferences,
            f"Got profile: {evolved}",
        )

        # ---------------------------------------------------------------------
        # PHASE 6: Channel guard (NineS only answers in its own channel)
        # ---------------------------------------------------------------------
        print("\n[Phase 6] Channel Guard: replies only in #nines")
        try:
            import dataclasses

            import discord

            nines_id, other_id = 111000111000111000, 222000222000222000
            bot_cfg = dataclasses.replace(test_cfg, discord_alert_channel_id=nines_id)
            fake_agent = MagicMock()
            fake_agent.ask = AsyncMock(return_value="Hi from NineS")
            bot = TravelCompanionBot(bot_cfg, storage, loc_service, wc_service, fake_agent)
            bot.home_channel = MagicMock(id=nines_id)
            bot.process_commands = AsyncMock()

            def _fake_message(channel_id: int, content: str) -> MagicMock:
                msg = MagicMock()
                msg.author.bot = False
                msg.author.id = uid
                msg.type = discord.MessageType.default
                msg.channel = MagicMock(id=channel_id, parent_id=None)
                msg.content = content
                msg.attachments = []
                msg.reply = AsyncMock()
                msg.channel.send = AsyncMock()
                return msg

            for text in ("!help", "where should I eat?"):
                other = _fake_message(other_id, text)
                fake_agent.ask.reset_mock()
                bot.process_commands.reset_mock()
                await bot.on_message(other)
                report.check(
                    f"Message {text!r} in another channel gets no reply and runs no command",
                    not other.reply.called and not other.channel.send.called
                    and not fake_agent.ask.called and not bot.process_commands.called,
                )

            home = _fake_message(nines_id, "where should I eat?")
            await bot.on_message(home)
            report.check(
                "Message in the configured #nines channel still gets a reply",
                home.reply.await_count == 1 and home.reply.await_args.args[0] == "Hi from NineS",
                f"reply calls: {home.reply.await_args_list}",
            )

            def _ctx(channel: MagicMock) -> MagicMock:
                ctx = MagicMock()
                ctx.guild = MagicMock()
                ctx.channel = channel
                return ctx

            report.check(
                "Global command check (covers !help) blocks other channels, allows #nines and its threads",
                not await bot._only_in_nines(_ctx(MagicMock(id=other_id, parent_id=None)))
                and await bot._only_in_nines(_ctx(MagicMock(id=nines_id, parent_id=None)))
                and await bot._only_in_nines(_ctx(MagicMock(id=333, parent_id=nines_id))),
            )
            report.check(
                "Channel guard is registered as a global bot check",
                bot._only_in_nines in bot._checks,
            )

            def _interaction(
                channel_id: int, guild: bool = True,
                kind: discord.InteractionType = discord.InteractionType.application_command,
            ) -> MagicMock:
                inter = MagicMock()
                inter.user.id = uid
                inter.guild_id = 1 if guild else None
                inter.channel = MagicMock(id=channel_id, parent_id=None)
                inter.type = kind
                inter.response.send_message = AsyncMock()
                return inter

            other_slash = _interaction(other_id)
            other_auto = _interaction(other_id, kind=discord.InteractionType.autocomplete)
            report.check(
                "Slash command in another channel is refused (private note only, nothing posted there)",
                not await bot.tree.interaction_check(other_slash)
                and other_slash.response.send_message.await_args.kwargs.get("ephemeral") is True
                and not other_slash.channel.send.called,
            )
            report.check(
                "Autocomplete in another channel is refused without trying to send a message",
                not await bot.tree.interaction_check(other_auto)
                and not other_auto.response.send_message.called,
            )
            report.check(
                "Slash commands still work in #nines and in DMs",
                await bot.tree.interaction_check(_interaction(nines_id))
                and await bot.tree.interaction_check(_interaction(other_id, guild=False)),
            )
        except Exception:
            report.check("Channel guard", False, traceback.format_exc())

        # ---------------------------------------------------------------------
        # PHASE 7: Conversation memory, self-tuning rules, away detection, redaction
        # ---------------------------------------------------------------------
        print("\n[Phase 7] Conversation memory (persistent), self-tuning rules, proactive updates")
        try:
            from services.agent import accept_rule_suggestion
            from services.llm import ClaudeBackend
            from services.memory import RECENT_TURNS, SUMMARIZE_AFTER, ConversationMemory
            from services.proposals import redact
            from services.updates import is_away_from_home

            uid_mem = 424242
            fake_llm = MagicMock()
            fake_llm.name, fake_llm.model, fake_llm.long_model = "FakeLLM", "fake", "fake"
            fake_llm.generate = AsyncMock(return_value="- Traveler is in Tokyo until Friday; likes ramen.")
            memory = ConversationMemory(storage, lambda: fake_llm)
            for i in range(SUMMARIZE_AFTER // 2 + 1):
                await memory.remember(uid_mem, f"question {i}", f"answer {i}")
            summary, msgs = await memory.messages(uid_mem)
            roles = [m["role"] for m in msgs]
            report.check(
                "Memory sends real user/assistant turns, alternating, capped at the recent window",
                roles[0] == "user" and roles[-1] == "assistant" and len(msgs) <= RECENT_TURNS
                and all(a != b for a, b in zip(roles, roles[1:])),
                f"roles={roles}",
            )
            # remember() may already have folded in the background; either way the state must hold.
            await memory.summarize(uid_mem)
            summary, msgs2 = await memory.messages(uid_mem)
            report.check(
                "Older turns fold into a summary and leave the recent window intact",
                "Tokyo" in summary and len(msgs2) == RECENT_TURNS,
                f"summary={summary[:60]!r} turns={len(msgs2)}",
            )
            q, a = await memory.last_exchange(uid_mem)
            report.check("last_exchange returns the newest pair", q == f"question {SUMMARIZE_AFTER // 2}" and a.startswith("answer"))
            await memory.clear(uid_mem)
            _, msgs3 = await memory.messages(uid_mem)
            report.check("/reset clears turns and summary", not msgs3 and (await memory.describe(uid_mem))["summary"] == "")

            # Claude request shape: cache breakpoint on the last assistant turn, never on the live user turn.
            backend = ClaudeBackend.__new__(ClaudeBackend)
            prepared = backend._prepare_messages(
                [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"},
                 {"role": "user", "content": [{"type": "text", "text": "live context"}]}],
                json_mode=True,
            )
            report.check(
                "Prompt-cache breakpoint sits on the last assistant turn; JSON instruction lands on the user turn",
                prepared[1]["content"][0].get("cache_control") == {"type": "ephemeral"}
                and "cache_control" not in prepared[2]["content"][0]
                and "JSON object only" in prepared[2]["content"][0]["text"],
                str(prepared),
            )

            # Self-tuning rule policy (services/agent.py: accept_rule_suggestion).
            existing = ["Lead with the place that is open right now."]
            rejected = ["Always answer in under 20 words."]
            report.check("Rule policy rejects an empty rule", not accept_rule_suggestion("", "r", existing, rejected))
            report.check(
                "Rule policy rejects a rule already in force",
                not accept_rule_suggestion("Lead with the place that is open right now.", "r", existing, rejected),
            )
            report.check(
                "Rule policy rejects a rule the user removed",
                not accept_rule_suggestion("Always answer in under 20 words.", "r", existing, rejected),
            )
            report.check(
                "Rule policy accepts a clear, new formatting rule",
                accept_rule_suggestion(
                    "When listing restaurants, put the price level next to each name.",
                    "User asked about prices three times.", existing, rejected,
                ),
            )

            # Away-from-home detection (5 miles from home) and secret redaction.
            import dataclasses
            home_cfg = dataclasses.replace(test_cfg, home_lat=51.5072, home_lon=-0.1276)
            report.check(
                "Central London (the test home) counts as home; Tokyo and Brighton count as away",
                not is_away_from_home(51.5080, -0.1281, home_cfg)
                and is_away_from_home(35.6595, 139.7004, home_cfg)
                and is_away_from_home(50.8225, -0.1372, home_cfg),
            )
            no_home_cfg = dataclasses.replace(test_cfg, home_lat=0.0, home_lon=0.0)
            report.check(
                "With HOME_LAT/HOME_LON blank nowhere counts as away (no out-of-town posts)",
                not is_away_from_home(47.6062, -122.3321, no_home_cfg)
                and not is_away_from_home(35.6595, 139.7004, no_home_cfg),
            )
            scrubbed = redact("key sk-ant-api03-abcdefghijklmnop token=abc123def at 47.60621,-122.33207")
            report.check(
                "Proposal evidence redacts API keys, tokens and exact coordinates",
                "sk-ant" not in scrubbed and "abc123def" not in scrubbed and "47.60621" not in scrubbed,
                scrubbed,
            )

            # Plain questions stay plain; only report-shaped asks trigger the full report.
            wants = TravelCompanionAgent._wants_report
            report.check(
                "Report detector: 'brief me' / 'what's going on around here' / 'anything happening tonight?'",
                wants("brief me") and wants("What's going on around here?") and wants("anything happening tonight?")
                and wants("Can I get the full report on this neighborhood"),
            )
            report.check(
                "Report detector leaves plain questions alone",
                not wants("is the tap water safe here?") and not wants("how do I say thank you")
                and not wants("where's a good ramen place") and not wants("what time does the metro close"),
            )
            # One full report per neighborhood visited.
            uid_nb = 515151
            await storage.set_proactive_enabled(uid_nb, True)
            await storage.mark_proactive_notified(uid_nb, 35.66, 139.70, "Shibuya", "Tokyo")
            report.check(
                "Neighborhood already briefed is recognized (case-insensitive), another one is not",
                await storage.was_briefed_recently(uid_nb, "shibuya", "TOKYO", 20)
                and not await storage.was_briefed_recently(uid_nb, "Shinjuku", "Tokyo", 20)
                and not await storage.was_briefed_recently(uid_nb, "Shibuya", "Tokyo", 0),
            )
        except Exception:
            report.check("Phase 7 memory / rules / updates", False, traceback.format_exc())

        # ---------------------------------------------------------------------
        # PHASE 8: #agents, the channel shared with Owner, Zapp and Key (services/roundtable.py)
        # ---------------------------------------------------------------------
        print("\n[Phase 8] #agents roundtable: who answers, memory, daily message")
        try:
            import dataclasses
            import random

            import discord

            from services.roundtable import MAX_REPLIES_PER_DAY, Message as RtMessage, Roundtable, parse_peers

            peers = {"Zapp": 1001, "NineS": 1002, "Key": 1003}
            agents_id = 444000444000444000
            rt_dir = Path(tmp_dir) / "rt"
            tick = {"t": time.mktime((2026, 10, 28, 12, 0, 0, 0, 0, -1))}
            rt = Roundtable("NineS", agents_id, peers, uid, str(rt_dir), now=lambda: tick["t"], rng=random.Random(1))
            owner = lambda t: RtMessage(uid, "Owner", t)  # noqa: E731
            peer = lambda n, t: RtMessage(peers[n], n, t, is_bot=True)  # noqa: E731

            d_named = rt.decide(owner("NineS, where's good for dinner here?"))
            d_other = rt.decide(owner("<@1001> how's BTC?"))
            d_open = rt.decide(owner("I'm bored tonight"))
            d_cmd = rt.decide(owner("@NineS !help"))
            report.check(
                "Owner's messages: named agent answers, other agents stay quiet, unnamed may PASS, !cmd needs the name",
                (d_named.kind, d_named.must_answer) == ("answer", True) and d_other.kind == "ignore"
                and (d_open.kind, d_open.must_answer) == ("answer", False)
                and (d_cmd.kind, d_cmd.command) == ("command", "!help") and rt.decide(owner("!help")).kind == "ignore",
            )
            d_peer = rt.decide(peer("Zapp", "<@1002> is Owner travelling this week?"))
            for _ in range(MAX_REPLIES_PER_DAY):
                rt.record_peer_reply()
            report.check(
                "Other agents get a reply only when they @mention NineS, capped per day; strangers and unknown bots never",
                (d_peer.kind, d_peer.peer) == ("peer_reply", "Zapp")
                and rt.decide(peer("Zapp", "<@1002> again?")).kind == "ignore"
                and rt.decide(peer("Key", "hello all")).kind == "ignore"
                and rt.decide(RtMessage(999, "OtherBot", "<@1002> hi", is_bot=True)).kind == "ignore"
                and rt.decide(RtMessage(777, "Stranger", "NineS, hi")).kind == "ignore",
            )
            rt.remember_mine("<@1001> Yes, Lisbon until Friday.")
            transcript = rt.transcript()
            prompt = rt.prompt_for(owner("and the weather?"), d_open)
            report.check(
                "Channel memory keeps Owner's, the other agents' and NineS's own messages, and feeds every prompt",
                "Owner: NineS, where's good for dinner here?" in transcript and "Zapp: @NineS is Owner" in transcript
                and "NineS: @Zapp Yes, Lisbon" in transcript and "<@" not in transcript
                and "Recent conversation in #agents" in prompt and "exactly PASS" in prompt
                and prompt.endswith("New message from Owner:\nand the weather?"),
            )
            peers4 = dict(peers, Meowth=1004)
            rt4 = Roundtable("NineS", agents_id, peers4, uid, str(Path(tmp_dir) / "rt4"), now=lambda: tick["t"],
                             rng=random.Random(1))
            report.check(
                "Meowth (1.3.1): a peer NineS answers when named, its !orders is not NineS's, 'all three funds' names only Meowth",
                rt4.decide(RtMessage(1004, "Meowth", "<@1002> is the boss travelling?", is_bot=True)).kind == "peer_reply"
                and rt4.decide(owner("@Meowth !orders")).kind == "ignore"
                and rt4.names_in("Meowth, why are all three funds down?") == {"Meowth"}
                and rt4.names_in("Meowth !stop, sell all three, now") == {"Meowth"}
                and rt4.names_in("All four, good morning") == set(peers4),
            )
            start_at = rt._load()["start_at"]
            tick["t"] = start_at - 1
            not_yet = rt.start_due()
            tick["t"] = start_at + 1
            due = rt.start_due()
            rt.record_start()
            report.check(
                "Daily message to another agent: due once, from a random time of day, then not again until tomorrow",
                not not_yet and due and not rt.start_due()
                and rt.parse_start('{"to": "Key", "text": "Owner lands in Lisbon Friday."}') == ("Key", "Owner lands in Lisbon Friday.")
                and rt.parse_start("PASS") is None and rt.outgoing("Key", "hi") == "<@1003> hi",
            )

            # The bot end: #agents messages route to the roundtable, everything else is untouched.
            bot_cfg = dataclasses.replace(test_cfg, discord_alert_channel_id=111000111000111000,
                                          agents_channel_id=agents_id,
                                          agent_peers="Zapp=1001,NineS=1002,Key=1003")
            rt_agent = MagicMock()
            rt_agent._client.generate = AsyncMock(return_value="Try the tascas in Alfama.")
            rt_agent.system_prompt = MagicMock(return_value="You are NineS.")
            rt_bot = TravelCompanionBot(bot_cfg, storage, loc_service, wc_service, rt_agent)
            rt_bot.roundtable = Roundtable("NineS", agents_id, peers, uid, str(rt_dir / "bot"))
            rt_bot.process_commands = AsyncMock()

            def _agents_message(author_id: int, content: str, is_bot: bool = False) -> MagicMock:
                m = MagicMock()
                m.author.id, m.author.bot = author_id, is_bot
                m.author.display_name = "Zapp" if is_bot else "Owner"
                m.type = discord.MessageType.default
                m.channel = MagicMock(id=agents_id, parent_id=None)
                m.channel.send = AsyncMock()
                m.content, m.attachments, m.reply = content, [], AsyncMock()
                m.created_at.timestamp = MagicMock(return_value=tick["t"])
                return m

            named = _agents_message(uid, "NineS, where should I eat?")
            await rt_bot.on_message(named)
            from_zapp = _agents_message(1001, "<@1002> where is Owner?", is_bot=True)
            await rt_bot.on_message(from_zapp)
            for_key = _agents_message(uid, "Key, what's for dinner?")
            await rt_bot.on_message(for_key)
            rt_agent._client.generate = AsyncMock(return_value="PASS")
            open_msg = _agents_message(uid, "anyone up?")
            await rt_bot.on_message(open_msg)
            report.check(
                "In #agents NineS replies to Owner when named, @mentions an agent back, and stays silent otherwise",
                named.reply.await_args.args[0] == "Try the tascas in Alfama."
                and from_zapp.channel.send.await_args.args[0] == "<@1001> Try the tascas in Alfama."
                and not for_key.reply.called and not for_key.channel.send.called
                and not open_msg.reply.called and not open_msg.channel.send.called
                and not rt_bot.process_commands.called
                and "Owner: NineS, where should I eat?" in rt_bot.roundtable.transcript(),
            )
            report.check(
                "#agents counts as NineS's own channel for slash commands; other channels still don't",
                rt_bot.is_own_channel(MagicMock(id=agents_id, parent_id=None))
                and not rt_bot.is_own_channel(MagicMock(id=222, parent_id=None)),
            )
            report.check(
                "NineS logs in as online with a 'Watching the map' status",
                rt_bot.status is discord.Status.online
                and rt_bot.activity is not None
                and rt_bot.activity.type is discord.ActivityType.watching
                and rt_bot.activity.name == "the map",
            )
        except Exception:
            report.check("Phase 8 #agents roundtable", False, traceback.format_exc())

        await loc_service.close()
        await wc_service.close()

    elapsed = time.time() - start_ts
    print("\n" + "=" * 76)
    print(f"🏁 DEBUG SESSION SUMMARY: {len(report.passed)} PASSED, {len(report.failed)} FAILED ({elapsed:.2f}s)")
    print("=" * 76)
    return 0 if not report.failed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_debug_suite()))
