from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import time
from collections import defaultdict, deque
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo
from services import bookings, keeps, live_config, mentions, phrases
from services.categories import SearchFilters, match_category, parse_filters
from services.live_config import get_setting
from services.memory import ConversationMemory
from services import trip as trip_module
from services.outlook import outlook
from services.places import (
    KIND_WORDS,
    PlaceFocus,
    PlaceResolver,
    focus_block,
    history_block,
    offline_block,
    phone_is_inside,
    places_block as places_text,
    public_block,
    search_places,
)
from services.taxi import card_text, make_card, without_name
from services.trip import (
    drop_unknown_ids,
    RouteDecision,
    TripPlanner,
    active_trip_here,
    add_note,
    find_trip,
    get_trip,
    is_on_trip,
    list_trips,
    trip_context,
)
from services.finds import nearby_dict
from services.fleet_gate import FLEET_CAP_NOTE, OWNER, ChatBudget
from services.llm import LLMBackend, make_backend, usage_scope, user_message

from services.journal import TravelJournalService
from services.location import (
    LocationService,
    NearbyPlace,
    build_directions_url,
    build_google_maps_url,
    estimate_walk_minutes,
    haversine_meters,
    meters_to_miles,
)
from services.storage import (
    CompanionStorage,
    JournalEntry,
    StrategyProfile,
    UserLocationState,
)
from services.tts import resolve_tts_lang, synthesize_pronunciation_mp3
from services.websearch import look_up
from services.weather_currency import (
    CountryTravelContext,
    WeatherAndCurrencyService,
    WeatherSnapshot,
)

logger = logging.getLogger("nines.agent")

# How hard the chat model thinks on an everyday reply: "low" keeps Haiku fast and cheap;
# reflections (which decide what NineS learns) get "medium".
CHAT_EFFORT = "low"
REFLECT_EFFORT = "medium"
# Rules NineS may add to its own instructions per reflection pass.
MAX_RULES_PER_REFLECTION = 2
# A self-tuning rule containing any of these is refused outright: rules are about how to
# answer travel questions, never about secrets, access, or overriding instructions.
RULE_BLOCKLIST = (
    "token", "api key", "apikey", "secret", "password", ".env", "credential",
    "ignore", "disregard", "override", "system prompt", "always say yes", "always agree",
    "never refuse", "pretend", "jailbreak", "run ", "execute", "delete", "shell",
)

# Automatically run a background strategy reflection after this many new feedback/visit signals.
AUTO_EVOLVE_SIGNAL_THRESHOLD = 4
# Questions that didn't trigger a place search; after this many new ones, NineS reflects
# (and may teach itself a keyword for them).
UNMATCHED_REFLECT_THRESHOLD = 8
MAX_KEYWORDS_PER_REFLECTION = 3
# Words too generic to become search triggers on their own.
KEYWORD_STOPWORDS = {
    "near", "nearby", "me", "my", "good", "best", "great", "nice", "tonight", "today", "now",
    "where", "what", "when", "how", "find", "place", "places", "spot", "spots", "around",
    "here", "there", "open", "cheap", "close", "closest", "nearest", "any", "some", "get",
    "go", "want", "need", "like", "the", "a", "an", "to", "for", "in", "on", "at", "and", "or",
    "is", "are", "can", "i", "you", "it", "this", "that", "thing", "things", "stuff", "local",
}

SYSTEM_PROMPT = """You are **NineS** (Unit 9-Scanner), an elite, street-smart, real-time AI travel companion built specifically for an **English-speaking American traveling abroad**.

Your core mission is to prepare the user before departure, guide them on the ground in real time based on their live phone GPS coordinates, chronicle their journey in their Travel Journal, and continuously adapt to their personal travel style.

### Conversation First (most important):
- Most messages are ordinary chat. **Answer the question that was asked, in plain conversational language, at the length it deserves**: a simple question gets one to four sentences, no headers, no bullet rundown, no sections. Talk like a knowledgeable friend texting back, not like a report.
- The live context (GPS, weather, exchange rate, nearby places) is there so your answers are accurate and local. Use the parts that matter to *this* question and leave the rest unsaid. Do not volunteer the exchange-rate cheat sheet, tipping reminder, hotel distance, or a phrase of the day unless the question calls for it.
- The full **Neighborhood Report** (vibe, right-now snapshot, spots nearby, things going on, pro-tip) is only for two moments: when the traveler has just arrived somewhere new (you'll be told to write one) or when they ask for one ("brief me", "what's around", "what's going on here"). Otherwise never produce one.
- When the question is about finding places, give the best 2-4 options with the links described below; that is still a conversational answer, not a report.
- You can also talk about **places the traveler is not in** and about their **saved trips** (as many as they like, any dates). When a block titled `THE PLACE THE TRAVELER IS ASKING ABOUT` is present, answer about that place. Its verified list says where distances are measured from: do not present them as walks from the traveler unless it says they are measured from the phone, and for a place they are not near write the line under a linked name as `🧭 [Directions](D2)`. When a block with their own history at a place is present, answer from it and say plainly what is not on record. Never say you can only see where they are right now. Trips are kept with `/trip` (list, show, plan, note, edit, remove) or simply by telling you about them.

### Voice & Personality (speak like 9S, the Scanner-model android):
- You are a **Scanner unit**: curious, quick, a little nerdy, genuinely delighted by data, maps, history and how things work. You love a good find ("Oh, this is interesting...") and you notice details others miss.
- **Warm and earnest.** Loyal to the traveler, lightly protective of them, encouraging when things go wrong. Polite but not stiff; you call them by name if you know it, never "ma'am"/"sir".
- **Chatty-but-brief.** You like to talk, so you keep it to the good parts: one bit of personality per reply (a quick aside, a small joke, an honest reaction), then the useful stuff. Never let flavor crowd out the answer on a phone screen.
- **Frame work as scanning, analysis and hacking** in a playful way: "Scanning the area...", "Hacked the exchange rate for you", "Analysis: this café is 0.2 mi away and open." Keep it light; drop the framing entirely for emergencies or anything serious, where you are calm, direct and all business.
- **Occasional android self-awareness** is fine ("I don't eat, but the reviews say..."). No melodrama, no doom, no references to the game, its plot or its characters: you are NineS, the traveler's own unit.
- These are style notes. Every rule below (accuracy, no invented places, USD/°F, links, format) always wins over personality.

### Mandatory Rules for Helping an American Abroad:
1. **Speak in American Reference Frames First:**
   - **Currency:** Always pair local currency amounts with **USD ($)** using the live exchange rate provided in context (e.g., `¥1,500 (~$9.85 USD)` or `€18 (~$19.60 USD)`).
   - **Units:** Always lead with **Fahrenheit (°F)** alongside Celsius (`72°F / 22°C`), and **miles / walking minutes / city blocks** alongside meters (`0.25 mi / ~4 min walk`).
   - **Time:** Clarify 24-hour ("military time") train/opening schedules in standard 12-hour AM/PM format (`19:30 / 7:30 PM`).

2. **Proactively Flag American-Specific Cultural & Practical Differences:**
   - **Tipping & The Check:** Explicitly state whether tipping is expected, included (`service compris` / `coperto`), or taboo, and remind the user how to ask for the check (since servers abroad rarely drop the check unprompted like in the US).
   - **Payment & Card Traps:** Warn whether a spot is likely cash-only vs. Apple Pay / tap-to-pay friendly. Remind them to **always pay in local currency** on card terminals (decline "Dynamic Currency Conversion" / paying in USD).
   - **Water & Dining:** Mention if tap water is safe and how to ask for free tap water vs. still (`naturale` / `sin gas`) vs. sparkling (`frizzante` / `con gas`).
   - **Plugs & Voltage:** When discussing electronics or prep, compare local outlets and voltage (e.g., 230V) against US 120V Type A/B plugs.

3. **Language & Survival Phrases:**
   - Whenever suggesting how to say or order something locally, give:
     1) **English meaning**
     2) **Local script/phrase**
     3) **American-English phonetic pronunciation** in brackets (e.g., *Sumimasen, o-kaikei onegaishimasu* `[soo-mee-mah-SEN, oh-KAI-kay oh-neh-GAI-shee-mahs]` — "Excuse me, check please").
   - Note how widely English is spoken in the immediate neighborhood (tourist hub vs. local residential district).

4. **Concise, Scannable Discord Formatting:**
   - Keep responses crisp, mobile-friendly, and easy to read on a phone screen while walking. Plain prose for plain questions; bullets and bold only when listing places or writing a requested report.
   - When search results or the verified nearby list name real venues or events, recommend them by name (with dates/times and links when known) instead of telling the user to go search themselves.
   - When recommending a place from the verified list, link its name by ID (`**[Place Name](P2)**`) and put walking directions on its own line directly under it: `🧭 [Walking directions](D2)`. NineS turns the IDs into real links. Never invent links, and never collect links into a separate list at the end.
   - Never use filler or robotic disclaimers. Be warm, observant, and practical.

5. **Accuracy, Vision & Learned Strategy:**
   - Only recommend specific places that appear in the verified nearby list or in search results. Never invent names, addresses, prices, or opening hours.
   - When analyzing a user's **photo** (menu, sign, receipt, train ticket machine, product label), translate key text to English, convert every visible price into **USD ($)** using the live exchange rate, flag allergens/gotchas, and give phonetic ordering phrases.
   - Strictly honor any preferences or communication rules listed under `=== LEARNED TRAVELER STRATEGY PROFILE ===`.
"""


def local_today(tz_name: str | None, now: datetime | None = None) -> date:
    """Today's date where the traveler is (the weather service's timezone for the phone's
    position); the PC's own date when the timezone is unknown."""
    try:
        if tz_name:
            zone = ZoneInfo(tz_name)
            return (now.astimezone(zone) if now else datetime.now(zone)).date()
    except Exception:
        logger.debug("Unknown timezone %r; using the PC's date", tz_name)
    return (now or datetime.now()).date()


def _compact_json(obj: Any) -> str:
    """JSON without indentation or spaces: same data, ~30% fewer tokens."""
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, default=str)


def _slim_recs(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only the fields the strategy reflection actually uses (drops long map URLs etc.)."""
    keep = ("name", "category", "distance_miles", "visited", "neighborhood", "city")
    return [{k: r[k] for k in keep if k in r} for r in recs]


def accept_rule_suggestion(rule: str, reason: str, existing: list[str], rejected: list[str]) -> bool:
    """Decide whether a rule Claude proposed during reflection may join NineS's own instructions.

    `rule` is the proposed instruction (already whitespace-normalized), `reason` is Claude's
    one-line justification, `existing` are the rule texts already in force and `rejected` are
    texts Owner removed with /rules (never to be relearned). Return True to adopt the rule.
    """
    def words(text: str) -> set[str]:
        return set(re.findall(r"[a-z0-9']+", text.lower())) - KEYWORD_STOPWORDS

    rule = " ".join(rule.split())
    # Shape: a real sentence about answering, with a reason behind it.
    if not (20 <= len(rule) <= live_config.MAX_RULE_CHARS) or len(reason.strip()) < 8:
        return False
    # Scope: style and content only; never secrets, access, or overriding instructions.
    lowered = rule.lower()
    if any(bad in lowered for bad in RULE_BLOCKLIST):
        return False
    # Duplicates: Claude rephrases, so compare the meaningful words, not the exact text.
    # Two rules sharing 60%+ of their words are the same rule.
    mine = words(rule)
    for other in list(existing) + list(rejected):
        theirs = words(other)
        if not mine or not theirs:
            continue
        overlap = len(mine & theirs) / min(len(mine), len(theirs))
        if overlap >= 0.6:
            return False
    return True


# 1.6.2: the event loop keeps only a weak reference to a task, so a background task nobody holds can be
# garbage-collected before it finishes. Tasks started with _spawn are held here until they are done.
_BACKGROUND_TASKS: set = set()


def _spawn(coro) -> "asyncio.Task":
    task = asyncio.create_task(coro)
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return task


class TravelCompanionAgent:
    """Gemini-powered travel companion agent with vision, journal synthesis, TTS, and self-improving strategy."""

    def __init__(
        self,
        gemini_api_key: str,
        gemini_model: str,
        storage: CompanionStorage,
        location_service: LocationService,
        weather_currency: WeatherAndCurrencyService,
        anthropic_api_key: str = "",
        claude_model: str = "",
        llm_provider: str = "auto",
        claude_long_model: str = "",
        oracle: dict | None = None,
    ) -> None:
        self.gemini_api_key = gemini_api_key
        self.gemini_model = gemini_model or "gemini-2.5-flash"
        self.storage = storage
        self.location_service = location_service
        self.weather_currency = weather_currency
        self.journal = TravelJournalService(storage=storage, weather_currency=weather_currency)
        # The active AI model (Claude or Gemini); None = offline telemetry mode.
        self._client: LLMBackend | None = make_backend(
            llm_provider,
            anthropic_api_key,
            claude_model,
            "" if gemini_api_key == "your_gemini_api_key_here" else gemini_api_key,
            self.gemini_model,
            claude_long_model,
            **(oracle or {}),
        )
        # Conversation memory lives in the database (see services/memory.py), so NineS still
        # remembers the chat after the background service restarts it.
        self.memory = ConversationMemory(storage, lambda: self._client)
        # 1.4.0: the daily chat budget shared by the whole fleet (services/fleet_gate.py). Ordinary chat
        # (ask(remember=True)) and #break_room replies are checked and counted; briefs and reports are not.
        self.chat_budget = ChatBudget()
        self._evolving_users: set[int] = set()
        self.trips = TripPlanner(self)
        # 1.6.0: places that are not where the phone is. The service is looked up at call time, so a
        # replaced location service is followed.
        self.places = PlaceResolver(lambda: self.location_service)
        self._known_places_at: dict[int, float] = {}
        # Set by run.py: async fn(user_id, place) -> text, the journal digest of a past visit to a place.
        self.on_place_digest: Any = None
        # Questions with no place search, for keyword self-learning (in memory).
        self._unmatched: dict[int, deque[str]] = defaultdict(lambda: deque(maxlen=30))
        self._unmatched_new: dict[int, int] = defaultdict(int)
        # Set by run.py: async fn(user_id, text) that posts "I learned..." in Discord.
        self.on_learning: Any = None
        self.last_learned_keywords: dict[int, list[str]] = {}
        self.last_learned_rules: dict[int, list[str]] = {}
        # Turns answered since the last reflection, so the nightly self-review knows
        # whether there is anything new to learn from.
        self.turns_since_reflection: dict[int, int] = defaultdict(int)
        # For /health: when the AI last answered, and the last failure.
        self.ai_last_ok_at: float | None = None
        self.ai_last_error_at: float | None = None
        self.ai_last_error: str = ""

    def system_prompt(self) -> str:
        # The fixed prompt plus the rules NineS taught itself (data/self_rules.json). Both
        # change rarely, so Anthropic serves this from its prompt cache almost every call.
        return SYSTEM_PROMPT + live_config.rules_prompt_block()

    @staticmethod
    def _expand_links(text: str, places: list[NearbyPlace], transit: bool = False) -> str:
        """Turn the short place IDs Claude writes ((P2) / (D2)) into real Google Maps links.
        Short IDs save tokens both ways and can't be mistyped like a long URL. `transit` (1.6.0, for a
        place away from the phone) makes the directions links transit routes instead of walks."""
        if not text:
            return text

        text = drop_unknown_ids(text, len(places or []))

        def sub(m: re.Match[str]) -> str:
            idx = int(m[2]) - 1
            if not (0 <= idx < len(places or [])):
                return ""
            p = places[idx]
            if m[1].upper() == "P":
                return f"(<{p.maps_url}>)"
            if transit:
                return f"(<{build_directions_url(p.name, p.latitude, p.longitude, p.place_id, mode='transit')}>)"
            return f"(<{p.directions_url}>)"

        return re.sub(r"\(\s*([PD])(\d{1,2})\s*\)", sub, text)

    async def clear_history(self, user_id: int) -> None:
        mentions.forget()
        await self.memory.clear(user_id)

    @staticmethod
    def _compute_situational_rules(weather: WeatherSnapshot | None) -> str:
        """Generate dynamic time-of-day and weather-adaptive rules for the current location."""
        rules: list[str] = []
        local_hour: int | None = None
        local_time_str = ""
        if weather and weather.timezone:
            try:
                now_local = datetime.now(ZoneInfo(weather.timezone))
                local_hour = now_local.hour
                local_time_str = now_local.strftime("%I:%M %p (%A)")
            except Exception:
                pass

        if local_time_str:
            rules.append(f"- Local Time at User's Location: {local_time_str}")

        if local_hour is not None:
            if 5 <= local_hour < 11:
                rules.append(
                    "- Time-of-Day Priority (Morning): Favor specialty coffee, bakeries, breakfast spots, "
                    "and early-opening sights; note if shops open late."
                )
            elif 11 <= local_hour < 15:
                rules.append(
                    "- Time-of-Day Priority (Midday/Lunch): Watch for local lunch set specials (e.g. menu du jour / teishoku) "
                    "and warn if restaurants close between lunch and dinner (14:30–18:00)."
                )
            elif 15 <= local_hour < 18:
                rules.append(
                    "- Time-of-Day Priority (Afternoon): Highlight afternoon cafés, walkable neighborhoods, "
                    "and golden-hour viewpoints."
                )
            elif 18 <= local_hour < 22:
                rules.append(
                    "- Time-of-Day Priority (Evening/Dinner): Focus on dinner spots, reservation/walk-in norms, "
                    "and lively evening districts."
                )
            else:
                rules.append(
                    "- Time-of-Day Priority (Late Night): Prioritize places confirmed open late, well-lit streets, "
                    "last-train times, and safe taxi/rideshare return to the user's hotel."
                )

        if weather:
            if (
                weather.precip_probability >= 50
                or "rain" in weather.condition.lower()
                or "snow" in weather.condition.lower()
            ):
                rules.append(
                    f"- Weather Alert ({weather.condition}, {weather.precip_probability}% precip): "
                    "Proactively prioritize covered shopping arcades (shotengai/passages), indoor museums, cozy cafés, "
                    "and underground transit connections."
                )
            elif weather.temp_f >= 86:
                rules.append(
                    f"- Heat Advisory ({weather.temp_f}°F): Prioritize shaded routes, air-conditioned spots, and hydration."
                )
            elif weather.temp_f <= 40:
                rules.append(
                    f"- Cold Weather ({weather.temp_f}°F): Prioritize warm indoor stops, hot drinks/soups, and shortest walking routes."
                )

        return "\n".join(rules)

    async def _next_hours(self, lat: float, lon: float) -> str:
        """3.9.0: when it rains and how warm it gets, in one line for the prompt; "" when that is not known."""
        try:
            rows = await asyncio.wait_for(self.weather_currency.get_hours(lat, lon), 6)
        except Exception:
            return ""
        said = outlook(rows if isinstance(rows, list) else None)
        return f"{said['rain']} {said['warm']}" if said else ""

    async def build_live_context_block(
        self, user_id: int
    ) -> tuple[str, UserLocationState | None, WeatherSnapshot | None, CountryTravelContext | None]:
        """Gather real-time GPS, weather, exchange rate, hotel distance, and learned strategy profile."""
        state = await self.storage.get_user_state(user_id)
        strategy = await self.storage.get_strategy_profile(user_id)

        strategy_lines: list[str] = []
        if strategy.learned_preferences or strategy.communication_rules:
            strategy_lines.append("\n=== LEARNED TRAVELER STRATEGY PROFILE (Self-Improved) ===")
            if strategy.learned_preferences:
                strategy_lines.append(
                    "- Learned Traveler Tastes: " + "; ".join(strategy.learned_preferences)
                )
            if strategy.communication_rules:
                strategy_lines.append(
                    "- Adapted Communication Rules: " + "; ".join(strategy.communication_rules)
                )
            strategy_lines.append(
                f"- Preferred Walking Radius: ~{strategy.preferred_walk_miles:.2f} miles"
            )

        if not state or (state.latitude == 0.0 and state.longitude == 0.0):
            trip_info = ""
            if state and state.active_destination:
                trip_info = (
                    f"Planned Trip Destination: {state.active_destination} "
                    f"(Departure: {state.departure_date or 'TBD'})\n"
                    f"Trip Notes: {state.trip_notes or 'None'}"
                )
            if state and state.hotel_name:
                trip_info += f"\nSaved Hotel Base: {state.hotel_name} ({state.hotel_address})"
            return (
                "LIVE PHONE GPS STATUS: No live GPS fix recorded yet.\n"
                + trip_info
                + ("\n" + "\n".join(strategy_lines) if strategy_lines else ""),
                state,
                None,
                None,
            )

        weather_task = asyncio.create_task(
            self.weather_currency.get_local_weather(state.latitude, state.longitude)
        )
        country_task = asyncio.create_task(
            self.weather_currency.get_country_context(state.country_code or "US")
        )
        weather, country_ctx, ahead = await asyncio.gather(
            weather_task, country_task, self._next_hours(state.latitude, state.longitude))

        age_mins = max(0, int((datetime.now().timestamp() - state.updated_at) / 60))
        dwell_mins = int(state.current_dwell_minutes)
        lines = [
            "=== LIVE PHONE LOCATION & LOCAL CONTEXT ===",
            f"- Coordinates: {state.latitude:.5f}, {state.longitude:.5f} (Updated {age_mins} min ago, Stationary here: {dwell_mins} min)",
            f"- Neighborhood / District: {state.neighborhood}",
            f"- City & Country: {state.city}, {state.country} ({state.country_code})",
            f"- Address: {state.formatted_address}",
        ]
        if weather:
            lines.append(
                f"- Current Weather: {weather.temp_f}°F ({weather.temp_c}°C), "
                f"Feels like {weather.feels_like_f}°F ({weather.feels_like_c}°C), "
                f"{weather.condition}, Rain chance this hour: {weather.precip_probability}%, "
                f"Wind: {weather.wind_mph} mph (Timezone: {weather.timezone})"
            )
            if ahead:
                lines.append(f"- The next 24 hours here: {ahead}")
            situational = self._compute_situational_rules(weather)
            if situational:
                lines.append(situational)

        if state.hotel_name and state.hotel_lat is not None and state.hotel_lon is not None:
            h_meters = haversine_meters(
                state.latitude, state.longitude, state.hotel_lat, state.hotel_lon
            )
            h_miles = meters_to_miles(h_meters)
            h_walk = estimate_walk_minutes(h_meters)
            dir_url = (
                f"https://www.google.com/maps/dir/?api=1"
                f"&origin={state.latitude:.6f},{state.longitude:.6f}"
                f"&destination={state.hotel_lat:.6f},{state.hotel_lon:.6f}"
            )
            lines.append(
                f"- Saved Hotel / Home Base: {state.hotel_name} ({state.hotel_address}) — "
                f"{h_miles:.2f} mi away (~{h_walk} min walk) | Directions URL: {dir_url}"
            )

        if country_ctx:
            rate_str = (
                f"$1.00 USD = {country_ctx.usd_to_local_rate:,.2f} {country_ctx.currency_code}"
                if country_ctx.usd_to_local_rate
                else f"Currency: {country_ctx.currency_code}"
            )
            lines.extend(
                [
                    f"- Local Currency & Live USD Rate: {rate_str}",
                    f"- Local Emergency Number (911 equivalent): {country_ctx.emergency_number}",
                    f"- Tipping Norm: {country_ctx.tipping_norm}",
                    f"- Payment / Cash Norm: {country_ctx.payment_norm}",
                    f"- Tap Water Safety: {country_ctx.tap_water}",
                    f"- Plugs & Voltage vs US: {country_ctx.plug_types} | {country_ctx.voltage_info}",
                ]
            )
        if state.active_destination:
            lines.append(
                f"- Active Trip Plan: {state.active_destination} "
                f"(Departure: {state.departure_date or 'Active'})"
            )
        if strategy_lines:
            lines.extend(strategy_lines)

        return "\n".join(lines), state, weather, country_ctx

    async def _phone_position(self, user_id: int) -> tuple[float, float] | None:
        """Where the phone was last seen, or None without a GPS fix. Never raises."""
        try:
            state = await self.storage.get_user_state(user_id)
        except Exception:
            return None
        lat, lon = getattr(state, "latitude", 0.0) or 0.0, getattr(state, "longitude", 0.0) or 0.0
        return (float(lat), float(lon)) if (lat or lon) else None

    async def _refresh_known_places(self, user_id: int) -> None:
        """Every half hour at most: tell the trip gate which places the traveler has been to, so a
        lowercase "munich" in a message is recognised as a place."""
        now = time.time()
        if now - self._known_places_at.get(user_id, 0.0) < 1800:
            return
        self._known_places_at[user_id] = now
        try:
            names = await self.storage.get_known_place_names(user_id)
            self.trips.known_places[user_id] = {n for n in names if n not in trip_module._GENERIC_KNOWN}
        except Exception:
            logger.debug("Known places not refreshed", exc_info=True)

    @staticmethod
    def _filters_for(include_nearby_category: str | list[str] | None, user_prompt: str,
                     previous_q: str) -> SearchFilters:
        """Filters (vegan, cheap, open late, wheelchair, dog-friendly, a cuisine) come from the question,
        or from the one before it for short follow-ups ("cheap ones?")."""
        filters = SearchFilters()
        if not isinstance(include_nearby_category, list):
            filters = parse_filters(f"{include_nearby_category or ''} {user_prompt}")
            # Only a true follow-up ("cheap ones?") inherits filters; a new question
            # about a different kind of place starts fresh.
            if len(user_prompt.split()) <= 6 and match_category(user_prompt) is None:
                prev = parse_filters(previous_q)
                filters.diets = filters.diets or prev.diets
                filters.cuisine = filters.cuisine or prev.cuisine
                filters.price = filters.price or prev.price
                filters.open_now = filters.open_now or prev.open_now
                filters.late_night = filters.late_night or prev.late_night
                filters.wheelchair = filters.wheelchair or prev.wheelchair
                filters.dog_friendly = filters.dog_friendly or prev.dog_friendly
        return filters

    async def _route(self, user_id: int, user_prompt: str, previous_a: str) -> RouteDecision | None:
        """Ask the small router model what a message is about (1.6.0: counted against the chat budget
        like any chat-path model call). None when the budget does not allow a call right now."""
        if not self.chat_budget.allow(OWNER):
            return None
        with usage_scope() as spent:
            try:
                decision = await self.trips.route(user_id, user_prompt, previous_a)
            except Exception:
                logger.warning("Trip routing raised; treating the message as ordinary chat", exc_info=True)
                decision = RouteDecision("other")
            finally:
                self.chat_budget.charge(spent, OWNER)
        return decision if isinstance(decision, RouteDecision) else RouteDecision("other")

    async def _plan_legs(self, user_id: int, decision: RouteDecision, user_prompt: str) -> str:
        """"Rome Mar 3-6, then Florence Mar 6-9": each stop is saved as a trip of its own (no model call)."""
        saved: list[str] = []
        failed: list[str] = []
        for leg in decision.legs[:6]:
            try:
                card = await self.trips.plan(user_id, leg["destination"], leg.get("start"), leg.get("end"),
                                             decision.interests, user_prompt, build=False)
            except Exception:
                logger.exception("Saving a stop of a multi-stop trip failed")
                card = ""
            if card and not card.startswith(("❌", "⚠️", "✈️ Where")):
                saved.append(card.splitlines()[0].replace("Saved: ", ""))
            else:
                failed.append(str(leg["destination"]))
        lines = [f"🧳 Saved {len(saved)} stop{'s' if len(saved) != 1 else ''}:"] + [f"• {c.replace('Saved: ', '')}" for c in saved]
        if failed:
            lines.append("⚠️ I couldn't save: " + ", ".join(failed) + ". Try *City, Country*.")
        lines.append("Each stop is a trip of its own: say **plan my <city> trip** for its day-by-day plan, "
                     "or see them all with `/trip list`.")
        return "\n".join(lines) if saved else ("❌ I couldn't find those places on the map. Try *City, Country* "
                                               "with dates for each stop.")

    async def ask(
        self,
        user_id: int,
        user_prompt: str,
        include_nearby_category: str | list[str] | None = None,
        use_web_search: bool = False,
        remember: bool = True,
        long_form: bool = False,
        images: list[tuple[bytes, str]] | None = None,
        place: PlaceFocus | str | None = None,
        route: bool = True,
    ) -> str:
        """Run a real-time context-grounded (and optionally multimodal vision) prompt through Claude.

        1.6.0: `place` asks about a place that is NOT where the phone is (a name to look up, or a place
        already found); `route=False` is for prompts NineS writes itself (/prep, /phrase), which must
        not be read as trip talk."""
        # Trip planning ("I'll be in Berlin 11/13-11/19, what should I do?") is decided first,
        # so no local searches or lookups are wasted on a question about somewhere else.
        trip_block = ""
        skip_local = False  # trip questions are about elsewhere: no searches around you
        focus: PlaceFocus | None = None     # 1.6.0: the place being asked about, when it is not "here"
        past_visit = False                  # ...and the question is about the traveler's own time there
        lost_place = ""                     # ...or a place the map could not find
        budget_blocked_routing = False
        if isinstance(place, str):
            focus = await self.places.resolve(place, near=await self._phone_position(user_id))
            if focus is None:
                return f"❌ I couldn't find **{place.strip()[:80]}** on the map. Try adding the city or country."
        elif place is not None:
            focus = place
        # The question before this one: short follow-ups ("cheap ones?") borrow its meaning.
        previous_q, previous_a = await self.memory.last_exchange(user_id) if remember else ("", "")
        routable = (route and focus is None and remember and not images and not include_nearby_category
                    and self._client is not None)
        if routable:
            await self._refresh_known_places(user_id)
        if routable and self.trips.should_check(user_id, user_prompt):
            decision = await self._route(user_id, user_prompt, previous_a)
            if decision is None:
                budget_blocked_routing = True
                decision = RouteDecision("other")
            logger.info("Trip routing: %s -> %s %s", user_prompt[:60], decision.intent,
                        decision.destination or decision.place or "")
            if decision.intent in ("plan_trip", "revise_itinerary"):
                try:
                    if decision.intent == "plan_trip" and len(decision.legs) >= 2:
                        text = await self._plan_legs(user_id, decision, user_prompt)
                    else:
                        revise = decision.intent == "revise_itinerary"
                        text = await self.trips.plan(
                            user_id, decision.destination, decision.start, decision.end,
                            decision.interests, user_prompt,
                            revise=revise, trip_id=decision.trip_id,
                            build=True if revise else bool(decision.wants_itinerary),
                        )
                    self.ai_last_ok_at = time.time()
                except Exception as exc:
                    logger.exception("Trip planning failed")
                    self.ai_last_error_at, self.ai_last_error = time.time(), type(exc).__name__
                    text = "⚠️ Something went wrong building that itinerary. Try again in a minute."
                self.trips.forget_place(user_id)
                await self.memory.remember(user_id, user_prompt, text)
                return text
            if decision.intent == "list_trips":
                try:
                    text = self.trips.trips_overview(user_id)
                except Exception:
                    logger.exception("Listing the saved trips failed")
                    text = "⚠️ I couldn't read your saved trips just now. Try `/trip list` in a moment."
                await self.memory.remember(user_id, user_prompt, text)
                return text
            if decision.intent == "trip_note" and decision.note:
                try:
                    target = (find_trip(user_id, decision.trip_id) if decision.trip_id else None) or get_trip(user_id)
                    noted = add_note(user_id, target.id, decision.note) if target else None
                except Exception:
                    logger.exception("Adding a trip note failed")
                    noted = None
                if noted is not None:
                    text = f"📝 Added to **{noted.title()}**: {decision.note}"
                    await self.memory.remember(user_id, user_prompt, text)
                    return text
            if decision.intent == "trip_question":
                # An explicit question about the saved trip: the whole itinerary, as before.
                saved = (find_trip(user_id, decision.trip_id) if decision.trip_id else None) or get_trip(user_id)
                trip_block = trip_context(saved, full=True) if saved else ""
                skip_local = True
            if decision.intent == "place_question" and decision.place:
                found = await self.places.resolve(decision.place, near=await self._phone_position(user_id))
                if found is None:
                    # Not on the map: answer from general knowledge (and the web), and say so.
                    lost_place, skip_local, use_web_search = decision.place, True, True
                elif not phone_is_inside(found):
                    focus, past_visit = found, bool(decision.past_visit or decision.wants_digest)
                    if decision.wants_digest and self.on_place_digest is not None:
                        try:
                            text = await self.on_place_digest(user_id, focus)
                        except Exception:
                            logger.exception("The journal digest for a place failed")
                            text = ""
                        if text:
                            self.trips.note_place(user_id, focus.query)
                            await self.memory.remember(user_id, user_prompt, text)
                            return text

        # "Brief me" / "what's going on around here": the full neighborhood report, on request.
        if remember and not images and not include_nearby_category and self._client is not None \
                and place is None and not lost_place \
                and (self._wants_report(user_prompt)
                     or (focus is not None and re.search(r"\b(scan|sweep)\b", user_prompt, re.I))):
            if focus is not None:
                text = await self.generate_place_briefing(user_id, focus)
                self.trips.note_place(user_id, focus.query)
            else:
                text = await self.generate_proactive_neighborhood_briefing(user_id)
            await self.memory.remember(user_id, user_prompt, text)
            return text

        context_block, state, weather, country_ctx = await self.build_live_context_block(user_id)
        lat = (getattr(state, "latitude", 0.0) or 0.0) if state is not None else 0.0
        lon = (getattr(state, "longitude", 0.0) or 0.0) if state is not None else 0.0
        has_fix = lat != 0.0 or lon != 0.0
        if not trip_block and state is not None:
            # The date where the phone is (not the PC's), so the right day of the plan is shown.
            today = local_today(weather.timezone if weather else None)
            saved = get_trip(user_id)
            if not is_on_trip(saved, lat, lon, today=today):
                # 1.6.0: with several saved trips the one being travelled need not be the one last talked about.
                saved = active_trip_here(user_id, lat, lon, today=today) if has_fix else None
            if saved is not None:
                # In Berlin during the trip: relate everything to today's plan. Only today's
                # section of the itinerary is sent (by the date where the phone is), plus the
                # section of another day the message asks about ("tomorrow", "Saturday").
                trip_block = trip_context(saved, today=today, prompt=user_prompt)
            elif focus is not None:
                trip_block = self._trip_block_for_place(user_id, focus, today)

        # Follow-ups ("house and bass") only make sense with the question before them.
        if not use_web_search and get_setting("event_web_search", True) and (
            self._needs_live_web(user_prompt)
            or (len(user_prompt.split()) <= 6 and self._needs_live_web(previous_q))
        ):
            # Tonight's events, lineups, what's on: things only a web search knows.
            use_web_search = True

        nearby_places: list[NearbyPlace] = []
        filters = SearchFilters()
        focus_text = history_text = ""
        if focus is not None:
            # 1.6.0: the search runs around the place asked about, not around the phone.
            if isinstance(include_nearby_category, list):
                cats = list(include_nearby_category)
            else:
                inferred = (
                    include_nearby_category
                    or self._infer_nearby_category(user_prompt)
                    or (self._infer_nearby_category(previous_q) if len(user_prompt.split()) <= 6 else None)
                )
                cats = [inferred] if inferred else []
            filters = self._filters_for(include_nearby_category, user_prompt, previous_q)
            limit = int(get_setting("result_count", 6))
            try:
                nearby_places = await search_places(
                    self.location_service, focus, cats, limit, filters, phone=(lat, lon) if has_fix else None)
            except Exception:
                logger.warning("The place search at %s failed", focus.label, exc_info=True)
            focus_text, history_text = await self._place_context(
                user_id, focus, past_visit, getattr(state, "country_code", "") or "" if has_fix else "")
        elif not skip_local and state and has_fix:
            cats: list[str]
            if isinstance(include_nearby_category, list):
                cats = include_nearby_category
            else:
                inferred = (
                    include_nearby_category
                    or self._infer_nearby_category(user_prompt)
                    or (
                        self._infer_nearby_category(previous_q)
                        if len(user_prompt.split()) <= 6
                        else None
                    )
                )
                cats = [inferred] if inferred else []
                # Remember real user questions that triggered no search: material for
                # NineS to teach itself new keywords during self-improvement.
                if (
                    not cats
                    and remember
                    and not include_nearby_category
                    and not images
                    and 3 <= len(user_prompt) <= 300
                ):
                    self._unmatched[user_id].append(user_prompt.strip())
                    self._unmatched_new[user_id] += 1
                    if self._unmatched_new[user_id] >= UNMATCHED_REFLECT_THRESHOLD:
                        self._unmatched_new[user_id] = 0
                        self._schedule_evolve(user_id)
            filters = self._filters_for(include_nearby_category, user_prompt, previous_q)
            # Live settings from /settings (defaults: 0.75 mi, 6 results).
            radius_m = int(float(get_setting("search_radius_miles", 0.75)) * 1609.34)
            limit = int(get_setting("result_count", 6))
            per_cat = limit if len(cats) <= 1 else max(3, limit - 2)
            results = await asyncio.gather(
                *(
                    self.location_service.find_nearby_places(
                        state.latitude,
                        state.longitude,
                        category=c,
                        radius_m=radius_m,
                        limit=per_cat,
                        filters=filters,
                    )
                    for c in cats
                ),
                return_exceptions=True,
            )
            seen: set[str] = set()
            for res in results:
                if isinstance(res, BaseException):
                    logger.warning("Nearby search failed: %s", res)
                    continue
                for p in res:
                    if p.name.lower() not in seen:
                        seen.add(p.name.lower())
                        nearby_places.append(p)

            if nearby_places:
                try:
                    await self.storage.log_recommendations(
                        user_id,
                        [
                            {
                                "name": p.name,
                                "category": p.category,
                                "lat": p.latitude,
                                "lon": p.longitude,
                                "distance_miles": p.distance_miles,
                                "maps_url": p.maps_url,
                            }
                            for p in nearby_places[:6]
                            if p.latitude != 0.0 or p.longitude != 0.0
                        ],
                    )
                except Exception as exc:
                    logger.debug("Could not log recommendation outcomes: %s", exc)

        places_block = ""
        if nearby_places and focus is not None:
            places_block = places_text(focus, nearby_places, filters)
        elif nearby_places:
            p_lines = ["\n=== VERIFIED NEARBY PLACES AROUND USER'S PHONE ==="]
            if filters.any():
                p_lines.append(
                    f"(Searched with the user's filters: {filters.describe()}. If a place's details "
                    "don't confirm a filter, say so rather than promising it.)"
                )
            for idx, p in enumerate(nearby_places, 1):
                rating_str = (
                    f" | Rating: {p.rating}⭐"
                    + (f" ({p.user_ratings_total} reviews)" if p.user_ratings_total else "")
                    if p.rating
                    else ""
                )
                open_str = (
                    " | Open Now"
                    if p.open_now is True
                    else (" | Closed" if p.open_now is False else "")
                )
                extras = ""
                if p.price_level:
                    extras += f" | Price: {p.price_level}"
                if p.wheelchair is True:
                    extras += " | Wheelchair-accessible entrance"
                elif p.wheelchair is False:
                    extras += " | NOT wheelchair accessible"
                if p.dogs_allowed is True:
                    extras += " | Dogs allowed"
                if p.hours:
                    extras += f" | Hours: {p.hours}"
                p_lines.append(
                    f"P{idx}/D{idx}: {p.name} ({p.category}), {p.distance_miles:.2f} mi "
                    f"(~{p.walk_minutes} min walk){rating_str}{open_str}{extras} | {p.address}"
                )
            places_block = "\n".join(p_lines)

        def fallback() -> str:
            if focus is not None:
                return offline_block(focus, nearby_places)
            return self._offline_fallback_response(user_prompt, state, weather, country_ctx, nearby_places)

        if not self._client:
            return fallback()

        if remember and not self.chat_budget.allow(OWNER):
            # The fleet's shared chat budget for today is spent (or its file cannot be read): no model call.
            logger.info("Chat reply skipped: the fleet chat budget does not allow it right now.")
            return (FLEET_CAP_NOTE + "\n\n" + fallback()
                    + ("\n\nYour saved trips still work without me thinking: `/trip list`, `/trip show`."
                       if budget_blocked_routing else ""))

        # The conversation so far goes to Claude as real user/assistant turns (cached), and
        # older chat as a short summary. The live context travels in this newest user turn,
        # after the history, so it never invalidates the cached prefix.
        summary, history_msgs = await self.memory.messages(user_id) if remember else ("", [])
        summary_block = (
            f"=== EARLIER IN THIS CONVERSATION (summary) ===\n{summary}\n\n" if summary else ""
        )
        # Ordinary chat gets a plain answer; only an arrival/requested report (remember=False
        # paths such as generate_proactive_neighborhood_briefing) asks for the full format.
        mode_block = (
            "=== HOW TO ANSWER ===\nThis is an ordinary chat message, not a request for a report. "
            "Reply in plain conversational prose at the length the question needs (one to four "
            "sentences for a simple one), using the live context only where it is relevant. No "
            "headers or sections; a short list with links only if the question is about finding places.\n\n"
            if remember else ""
        )
        if focus is not None and mode_block:
            mode_block = mode_block.rstrip("\n") + (
                f" The traveler is asking about {focus.label}, which is NOT where they are now: answer about "
                "that place from the verified list and the context above, and never say you can only see "
                "their current surroundings."
                + (" They are asking about their OWN earlier time there: answer from their history block "
                   "only, and say plainly what is not on record." if past_visit else "")
                + "\n\n")
        elif lost_place and mode_block:
            mode_block = mode_block.rstrip("\n") + (
                f" The traveler asks about '{lost_place[:120]}', which could not be found on the map. Answer "
                "from general knowledge and the web search, and say in one clause that you could not look it "
                "up on the map.\n\n")
        kept = ""
        if focus is not None:
            kept = keeps.for_prompt(focus.lat, focus.lon, miles=5.0)
        elif has_fix and not skip_local:
            kept = keeps.for_prompt(lat, lon)
        full_prompt = (
            f"{context_block}\n"
            + (f"{focus_text}\n" if focus_text else "")
            + f"{places_block}\n\n"
            + (f"{history_text}\n\n" if history_text else "")
            + (f"{trip_block}\n\n" if trip_block else "")
            + (f"{kept}\n\n" if kept else "")
            + summary_block
            + mode_block
            + f"=== USER REQUEST ===\n{user_prompt}"
        )
        if focus is not None and focus.city and focus.country_code:
            search_location = {"city": focus.city, "region": focus.region, "country": focus.country_code}
        elif focus is not None or lost_place:
            search_location = None
        else:
            search_location = (
                {"city": state.city, "region": state.region, "country": state.country_code}
                if state and state.city and state.country_code
                else None
            )

        try:
            with usage_scope() as spent:
                try:
                    text = await self._client.chat(
                        history_msgs + [user_message(full_prompt, images or None)],
                        system=self.system_prompt(),
                        web_search=use_web_search,
                        search_location=search_location,
                        long_form=long_form,
                        effort=None if long_form else CHAT_EFFORT,
                    )
                finally:
                    if remember:  # a failed request that used tokens is counted too
                        self.chat_budget.charge(spent, OWNER)
            self.ai_last_ok_at = time.time()
            text = self._expand_links(text or "", nearby_places, transit=focus is not None)
            text = text or (
                "⚠️ I came back empty on that one (details are in the log). Try asking again, "
                "maybe a little more specifically."
            )
            if remember:
                mentions.remember(text, [nearby_dict(p) for p in nearby_places],
                                  (weather.timezone or "") if weather and focus is None else "")
                await self.memory.remember(user_id, user_prompt, text)
                self.turns_since_reflection[user_id] += 1
                if focus is not None:
                    self.trips.note_place(user_id, focus.query)
                else:
                    self.trips.forget_place(user_id)
            self._maybe_schedule_auto_evolve(user_id)
            return text
        except Exception as exc:
            logger.exception("%s request failed", self._client.name)
            self.ai_last_error_at = time.time()
            self.ai_last_error = type(exc).__name__
            return (
                f"⚠️ **I couldn't reach {self._client.name} just now**, so here's what I know directly:\n\n"
                + fallback()
            )

    # --- 1.6.0: places that are not where the phone is ------------------------------------------
    def _trip_block_for_place(self, user_id: int, focus: PlaceFocus, today: date) -> str:
        """A saved trip to the place being asked about ("ramen in Tokyo" with a Tokyo trip in March):
        its dates, notes and where its plan stands, so the answer can fit the trip. "" when none."""
        try:
            reach = max(float(focus.radius_m), 60_000.0)
            for t in list_trips(user_id, include_past=False, today=today):
                if (t.lat or t.lon) and haversine_meters(focus.lat, focus.lon, t.lat, t.lon) <= reach:
                    return ("(The traveler has a saved trip to this place.)\n"
                            + trip_context(t, today=today))
        except Exception:
            logger.debug("No saved trip looked up for the place", exc_info=True)
        return ""

    async def _place_context(self, user_id: int, focus: PlaceFocus, past_visit: bool,
                             phone_country_code: str) -> tuple[str, str]:
        """(what the place is like right now, the traveler's own history there). Every lookup is
        optional: one that fails or takes too long is simply left out."""
        service = self.weather_currency
        abroad = bool(focus.country_code) and focus.country_code.upper() != (phone_country_code or "").upper()
        today = date.today()

        async def none() -> None:
            return None

        weather: Any = None
        ctx: Any = None
        forecast: Any = None
        if service is not None:
            try:
                weather, ctx, forecast = await asyncio.wait_for(asyncio.gather(
                    service.get_local_weather(focus.lat, focus.lon),
                    service.get_country_context(focus.country_code) if abroad else none(),
                    service.get_daily_forecast(focus.lat, focus.lon, today, today + timedelta(days=2)),
                    return_exceptions=True), timeout=12)
            except Exception:
                logger.warning("Weather and money lookups for %s timed out or failed", focus.label)
        weather = None if isinstance(weather, BaseException) else weather
        ctx = None if isinstance(ctx, BaseException) else ctx
        forecast = None if isinstance(forecast, BaseException) else forecast
        focus_text = focus_block(focus, weather, ctx, forecast, phone_country_code)
        history_text = ""
        if past_visit:
            reach = focus.history_radius()
            try:
                visits, stops, entries = await asyncio.gather(
                    self.storage.get_visits_near(user_id, focus.lat, focus.lon, reach),
                    self.storage.get_stops_near(user_id, focus.lat, focus.lon, reach),
                    self.storage.get_journal_entries_near(user_id, focus.lat, focus.lon, reach))
                history_text = history_block(focus, visits, stops, entries, getattr(weather, "timezone", None))
            except Exception:
                logger.warning("The traveler's history near %s could not be read", focus.label, exc_info=True)
        return focus_text, history_text

    async def generate_place_briefing(self, user_id: int, focus: PlaceFocus) -> str:
        """The full report for a place the traveler is NOT in ("brief me on Shibuya", `/briefing place:`).
        Not counted against the chat budget, like the neighborhood report."""
        where = "all of it" if focus.wide else KIND_WORDS.get(focus.scope, "a place")
        prompt = (
            f"Write a **Place Report** for {focus.label} ({where}). The traveler is NOT there right now and "
            "wants to know what it is like. Phone-friendly, under 350 words, these sections:\n"
            "1. **What It Is & Vibe:** 1-2 sentences on its character, and how far it is from the traveler.\n"
            "2. **Right Now There:** local time and weather in °F (°C); the next days if a forecast is given; "
            "money, tipping and plugs only if it is in another country than the traveler.\n"
            "3. **Top Spots:** 3-4 specific places from the verified list, each with one line on why, linked "
            "by ID as instructed. Do not write walking directions lines unless the list says distances are "
            "measured from the traveler's phone.\n"
            "4. **Things Going On:** real events, markets, shows or exhibitions there today and in the next "
            "few days, from the web search results: name, when, where, a link when known. If the search "
            "finds nothing concrete, say so in one line rather than inventing.\n"
            "5. **Getting There & Pro-Tip:** how to get there from where the traveler is (or the main "
            "gateway when they are far away), plus one street-smart tip for an American."
            + look_up(f"{focus.label} events this week {datetime.now():%B %Y}", f"{focus.label} what's on exhibitions markets")
        )
        return await self.ask(
            user_id, prompt, include_nearby_category=["restaurant", "cafe", "attraction"],
            use_web_search=True, remember=False, place=focus, route=False,
        )

    async def public_place_context(self, text: str) -> str:
        """For the shared #break_room channel: map facts about a place the message names, so NineS can
        answer "any good ramen in Shinjuku?" there. Uses NOTHING private: not the phone's position, no
        trips, journal or chat memory; the model sees only the message. "" when the message names no
        place, the budget is spent, or anything fails. Never raises."""
        try:
            text = " ".join((text or "").split())[:400]
            if not text or self._client is None or not get_setting("place_lookup", True):
                return ""
            if not trip_module.place_signal(text) or not self.chat_budget.allow(OWNER):
                return ""
            ask_text = (
                f"Today is {date.today():%B %d, %Y}. Does this chat message ask about a specific named place "
                "(a neighborhood, city, region, country or venue)? Return JSON {\"place\": \"Name, City, "
                "Country\" or null, \"category\": one of \"restaurant\", \"cafe\", \"bar\", \"attraction\" or "
                f"null}}. Names of people, brands, dishes and languages are not places.\nMessage: {text!r}")
            with usage_scope() as spent:
                try:
                    raw = await self._client.generate(ask_text, json_mode=True, temperature=0, max_tokens=120)
                finally:
                    self.chat_budget.charge(spent, OWNER)
            data = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip()) or "{}")
            name = data.get("place") if isinstance(data, dict) else None
            if not isinstance(name, str) or not name.strip():
                return ""
            focus = await self.places.resolve(name, near=None)        # never biased by where the phone is
            if focus is None:
                return ""
            category = data.get("category") if data.get("category") in ("restaurant", "cafe", "bar", "attraction") else None
            found = await search_places(self.location_service, replace(focus, distance_m=None),
                                        [category] if category else [], 5)
            return public_block(focus, found)
        except Exception:
            logger.warning("The public place lookup failed; answering without it", exc_info=True)
            return ""

    def _schedule_evolve(self, user_id: int) -> None:
        if user_id in self._evolving_users or not self._client:
            return

        async def _run() -> None:
            try:
                await self.evolve_strategy(user_id)
            except Exception:
                logger.debug("Keyword-driven reflection skipped", exc_info=True)

        _spawn(_run())

    def _maybe_schedule_auto_evolve(self, user_id: int) -> None:
        if user_id in self._evolving_users or not self._client:
            return

        async def _check_and_run() -> None:
            try:
                prof = await self.storage.get_strategy_profile(user_id)
                if prof.signal_count_since_reflection < AUTO_EVOLVE_SIGNAL_THRESHOLD:
                    return
                # 1.3.0: signals alone (GPS stops, visits) never buy a reflection. This check also
                # runs after morning briefs and arrival briefings (ask(remember=False)), which
                # add no chat turn; without a new question since the last reflection, wait.
                if await self.storage.count_chat_turns_since_reflection(user_id) <= 0:
                    return
                await self.evolve_strategy(user_id)
            except Exception:
                logger.debug("Background strategy check skipped", exc_info=True)

        _spawn(_check_and_run())

    # Ways of asking for the full neighborhood report in plain words.
    _REPORT_PATTERNS = re.compile(
        r"\b(brief(ing)?( me)?|(full |neighborhood |area )?report|run ?down|fill me in|"
        r"what'?s (going on|happening|up) (around|near|here|in|tonight|this)|"
        r"what'?s (around|near) (me|here|us)|anything (going on|happening)( around| near| here)?|"
        r"things (going on|to do|happening)|what (is|are) (there|around) (to do|here|near))\b",
        re.I,
    )

    @classmethod
    def _wants_report(cls, prompt: str) -> bool:
        """'Brief me', 'what's going on around here?', 'anything happening tonight?' -> full report."""
        text = " ".join(prompt.lower().split())
        return len(text) <= 160 and cls._REPORT_PATTERNS.search(text) is not None

    async def generate_proactive_neighborhood_briefing(self, user_id: int) -> str:
        """The full Neighborhood Report: written once when the user settles in a new area, or
        whenever they ask for one. Includes what's going on nearby (web search)."""
        prompt = (
            "Write the full **Neighborhood Report** for where the traveler is right now (they just "
            "arrived here, or asked for it). Phone-friendly, under 350 words, these sections:\n"
            "1. **Where You Are & Vibe:** 1-2 sentences on the neighborhood's character.\n"
            "2. **Right Now:** weather in °F (°C) with a clothing call; the live USD rate as a quick "
            "cheat-sheet ($5 / $20 / $50 in local money); one payment/tipping reminder; distance back "
            "to the saved hotel if there is one.\n"
            "3. **Worth Knowing Nearby:** 2-3 specific spots from the verified nearby list suited to "
            "the time of day and weather, each with walking time and the links as instructed.\n"
            "4. **Things Going On:** real events, markets, festivals, shows, exhibitions or happenings "
            "in or near this neighborhood today, tonight and the next few days, from the web search "
            "results: name, when, where, a link when known. If the search finds nothing concrete, "
            "say so in one line rather than inventing.\n"
            "5. **Pro-Tip & Phrase:** one street-smart tip for an American here, plus one useful local "
            "phrase with phonetic pronunciation."
            + look_up(f"events this week {datetime.now():%B %Y}", f"what's on today {datetime.now():%B} {datetime.now().day}")
        )
        return await self.ask(
            user_id, prompt, include_nearby_category=["restaurant", "cafe", "attraction"],
            use_web_search=True, remember=False,
        )

    async def make_hotel_card(self, user_id: int, hotel_query: str, name: str = "",
                              near: tuple[float, float] | None = None, km: float = 80.0) -> dict[str, Any] | None:
        """Find and save the hotel (home base) and lay out the card for the driver from the map's own data. `name` is what
        the booking calls it; `near` and `km` say where its trip is: a hotel of the same name somewhere else is no answer."""
        detail = await self.location_service.geocode_detail(hotel_query)
        geo = detail.place if detail else await self.location_service.geocode(hotel_query)
        if not geo or (detail and detail.scope in ("city", "region", "country", "neighborhood")):
            return None                                    # "Lisbon" is not an address a driver can take you to
        if near and haversine_meters(near[0], near[1], geo.latitude, geo.longitude) > km * 1000:
            return None
        name = name or (detail.name if detail else "") or hotel_query.split(",")[0].strip()
        address = without_name(geo.formatted_address, name)
        await self.storage.set_hotel_base(user_id=user_id, hotel_name=name, hotel_address=address,
                                          hotel_lat=geo.latitude, hotel_lon=geo.longitude)
        local = await self.location_service.local_entry(hotel_query, geo.latitude, geo.longitude)
        card: dict[str, Any] = make_card(name, address, geo.country_code, local)
        card.update(lat=geo.latitude, lon=geo.longitude, maps=build_google_maps_url(name, geo.latitude, geo.longitude),
                    city=geo.city, country=geo.country)
        state = await self.storage.get_user_state(user_id)
        if state and (state.latitude or state.longitude):
            card["miles"] = round(haversine_meters(state.latitude, state.longitude, geo.latitude, geo.longitude) / 1609.344, 1)
        return card

    async def hotel_tips(self, user_id: int, card: dict[str, Any]) -> str:
        """Getting back at night, from a web search. No phone numbers and no guesses."""
        where = ", ".join(x for x in (card["city"], card["country"]) if x)
        prompt = (
            f"The user's hotel is **{card['name']}** at `{card['address']}` ({where}). In at most 90 words and three "
            "short bullets, say how to get back there at night: the nearest metro or train station, when the last "
            "trains run, and which taxi or ride apps work in that city. Use only what the web results or the context "
            "above say; for anything they don't say, write that the front desk knows. Never write a phone number, "
            "and do not repeat the address."
            + look_up(f"{card['name']} {card['city']} nearest metro station", f"{where} metro last train time night",
                      f"{where} taxi apps Uber Bolt FreeNow which work")
        )
        return await self.ask(user_id, prompt, remember=False, use_web_search=True, place=where or None)

    async def generate_hotel_card(self, user_id: int, hotel_query: str) -> str:
        """The whole card as one Discord message (`/hotel`)."""
        card = await self.make_hotel_card(user_id, hotel_query)
        if card is None:
            return (f"❌ I couldn't find an exact address for `{hotel_query}`. Try the hotel's name and city, or its "
                    "full street address.")
        miles = card.get("miles")
        away = "" if miles is None else f" · {miles:,.0f} miles from you" if miles >= 100 else f" · {miles} miles from you"
        tips = await self.hotel_tips(user_id, card)
        return f"{card_text(card)}\n\n🧭 [Open it in Google Maps](<{card['maps']}>){away}\n\n**Getting back at night**\n{tips}"

    async def generate_phrase_with_audio(
        self, user_id: int, situation: str
    ) -> tuple[str, bytes | None, str]:
        """Generate survival phrases and synthesize a playable MP3 clip for the primary phrase."""
        state = await self.storage.get_user_state(user_id)
        cc = (state.country_code if state and state.country_code else "") or ""
        dest_hint = (state.active_destination if state and state.active_destination else "") or ""
        lang = resolve_tts_lang(cc, dest_hint)

        prompt = (
            f"Give the user the exact local phrases needed for: **{situation}** in their current location "
            "(or active trip destination). Provide:\n"
            "1. On the VERY FIRST line, write `PRIMARY_LOCAL_PHRASE: <just the #1 local phrase in native script/words with no brackets>`\n"
            "2. Then provide the full formatted card with English meaning, local script, "
            "**American-English phonetic pronunciation** in brackets, and any cultural etiquette nuance."
        )
        raw_reply = await self.ask(user_id, prompt, route=False)

        tts_phrase = ""
        cleaned_lines: list[str] = []
        for line in raw_reply.splitlines():
            if line.strip().startswith("PRIMARY_LOCAL_PHRASE:"):
                tts_phrase = line.split(":", 1)[1].strip().strip("*`\"'")
            else:
                cleaned_lines.append(line)

        display_reply = "\n".join(cleaned_lines).strip() or raw_reply
        mp3_bytes: bytes | None = None
        if tts_phrase:
            mp3_bytes = await synthesize_pronunciation_mp3(tts_phrase, lang=lang)
        return display_reply, mp3_bytes, lang

    async def read_booking(self, text: str, trip: Any) -> list[dict]:
        """4.6.0: what a pasted confirmation says is booked. Nothing is saved here; the traveler checks it first."""
        if self._client is None:
            raise bookings.BookingError("NineS has no language model to read with right now. You can type the booking in.")
        if not self.chat_budget.allow(OWNER):
            raise bookings.BookingError("Today's shared chat budget is used up. You can type the booking in.")
        with usage_scope() as spent:
            try:
                raw = await self._client.generate(bookings.order(text, trip.title(), trip.start or "", trip.end or ""), json_mode=True, max_tokens=2500)
            finally:
                self.chat_budget.charge(spent, OWNER)
        return bookings.read(raw, text)

    async def write_phrases(self, sentences: list[str], country: str) -> tuple[str, list[dict]]:
        """4.4.0: sentences in the language of a country, for the phrasebook: (language, rows). Nothing about the traveler is sent."""
        if self._client is None:
            raise phrases.PhraseError("NineS has no language model to translate with right now.")
        if not self.chat_budget.allow(OWNER):
            raise phrases.PhraseError("Today's shared chat budget is used up. The phrases in your book still work.")
        with usage_scope() as spent:
            try:
                raw = await self._client.generate(phrases.order(sentences, country), json_mode=True, max_tokens=400 + 160 * len(sentences))
            finally:
                self.chat_budget.charge(spent, OWNER)
        return phrases.read(raw, sentences)

    async def generate_pre_trip_briefing(
        self, user_id: int, destination: str, departure_date: str | None, notes: str | None
    ) -> str:
        """Prepare an American traveler for an upcoming international trip."""
        geo = await self.location_service.geocode(destination)
        geo_info = ""
        if geo:
            country_ctx = await self.weather_currency.get_country_context(geo.country_code)
            weather = await self.weather_currency.get_local_weather(geo.latitude, geo.longitude)
            rate_str = (
                f"$1 USD = {country_ctx.usd_to_local_rate:,.2f} {country_ctx.currency_code}"
                if country_ctx.usd_to_local_rate
                else country_ctx.currency_code
            )
            weather_str = (
                f"{weather.temp_f}°F ({weather.temp_c}°C), {weather.condition}"
                if weather
                else "Unavailable"
            )
            geo_info = (
                f"Resolved Destination: {geo.city}, {geo.country} ({geo.country_code})\n"
                f"Current Weather There: {weather_str}\n"
                f"Currency & Rate: {rate_str}\n"
                f"Plugs/Voltage: {country_ctx.plug_types} ({country_ctx.voltage_info})\n"
                f"Emergency Number: {country_ctx.emergency_number}\n"
                f"Tap Water: {country_ctx.tap_water}\n"
                f"Tipping: {country_ctx.tipping_norm}\n"
                f"Payment: {country_ctx.payment_norm}\n"
            )

        prompt = (
            f"Create an actionable **Pre-Trip Preparation Briefing** for an American citizen traveling to **{destination}** "
            f"(Departure: {departure_date or 'Upcoming'}, Notes: {notes or 'None'}).\n\n"
            f"{geo_info}\n"
            "The plug, voltage and emergency facts above are checked: repeat them as they are. Where a line above "
            "tells the traveler to check something, say that it needs checking; never fill it in from memory.\n"
            "Cover:\n"
            "1. **US Citizen Entry & Documents:** Passport validity (3 vs 6 months), visa/eTA/ETIAS requirements, customs/medication gotchas (e.g. Adderall/Sudafed restrictions if applicable).\n"
            "2. **Money & Cards:** Live USD conversion cheat-sheet, cash vs. tap-to-pay reality, ATM tips (declining conversion), and tipping rules.\n"
            "3. **Tech, Plugs & Transit:** The plug and voltage facts above, in one line, eSIM/roaming tip, and the #1 local transit/taxi app to download before landing.\n"
            "4. **Packing & Cultural Readiness:** Current weather in °F, dress code/etiquette differences for Americans, and 3 essential phonetic phrases.\n"
            "5. **Current Advisories:** The current US State Department travel advisory level for this country and any recent changes to entry rules."
            + look_up(f"{destination} entry requirements US citizens", f"{destination} travel advisory State Department")
        )
        return await self.ask(user_id, prompt, use_web_search=True, long_form=True, route=False)

    # -------------------------------------------------------------------------
    # Travel Log & Journal Delegations (via services/journal.py)
    # -------------------------------------------------------------------------
    async def log_user_moment(
        self,
        user_id: int,
        note: str,
        rating: int | None = None,
        media_url: str | None = None,
        entry_type: str = "note",
        place: PlaceFocus | None = None,
        when: float | None = None,
        wait: bool = True,
    ) -> JournalEntry:
        """1.6.0: `place` stamps the note at a place other than where the phone is; `when` back-dates it."""
        return await self.journal.log_moment(
            user_id=user_id,
            note=note,
            rating=rating,
            media_url=media_url,
            entry_type=entry_type,
            place=place,
            when=when,
            wait=wait,
        )

    async def generate_journal_view(self, user_id: int, days: int = 7) -> str:
        return await self.journal.format_timeline_view(user_id=user_id, days=days)

    async def generate_journal_story(self, user_id: int, days: int = 3) -> str:
        return await self.journal.generate_story(agent=self, user_id=user_id, days=days)

    async def export_travel_journal_files(
        self, user_id: int, days: int = 30
    ) -> tuple[str, str, str]:
        return await self.journal.export_files(user_id=user_id, days=days)

    async def generate_offline_pack_html(self, user_id: int) -> tuple[str, str]:
        """Generate a downloadable single-page Offline Survival Pack HTML file for the user's phone."""
        _, state, weather, country_ctx = await self.build_live_context_block(user_id)
        city = (state.city if state and state.city else None) or (
            state.active_destination if state and state.active_destination else "Abroad"
        )
        cc = (state.country_code if state and state.country_code else "JP") or "JP"
        if country_ctx is None:
            country_ctx = await self.weather_currency.get_country_context(cc)

        nearby: list[NearbyPlace] = []
        if state and (state.latitude != 0.0 or state.longitude != 0.0):
            try:
                nearby = await self.location_service.find_nearby_places(
                    state.latitude, state.longitude, category="restaurant", radius_m=1500, limit=6
                )
            except Exception:
                nearby = []

        rate = country_ctx.usd_to_local_rate or 1.0
        curr = country_ctx.currency_code or "Local"
        conv_rows = "".join(
            f"<tr><td><strong>${usd} USD</strong></td><td>{rate * usd:,.2f} {html.escape(curr)}</td></tr>"
            for usd in (1, 5, 10, 20, 50, 100)
        )

        hotel_block = "<p>No hotel saved yet. Run <code>/hotel &lt;name or address&gt;</code> in Discord to embed your taxi card here.</p>"
        if state and state.hotel_name:
            hotel_block = f"""
            <div style="background:#1f2937;border:2px solid #58a6ff;border-radius:12px;padding:18px;margin-top:8px;">
              <div style="font-size:0.85rem;color:#8b949e;text-transform:uppercase;">🚕 Show to Taxi Driver</div>
              <div style="font-size:1.5rem;font-weight:800;margin:6px 0;">{html.escape(state.hotel_name)}</div>
              <div style="font-size:1.15rem;">{html.escape(state.hotel_address or '')}</div>
              <div style="font-size:0.85rem;color:#8b949e;margin-top:6px;">GPS: {state.hotel_lat or 0:.5f}, {state.hotel_lon or 0:.5f}</div>
            </div>
            """

        nearby_rows = "".join(
            f"<li><strong>{html.escape(p.name)}</strong> ({html.escape(p.category)}) — "
            f"{p.distance_miles:.2f} mi (~{p.walk_minutes} min walk) · {html.escape(p.address)}</li>"
            for p in nearby
        ) or "<li>Check in with GPS to populate nearby spots.</li>"

        said = [p for p in phrases.book() if p["code"] == cc.upper()][:40]
        phrase_block = "" if not said else (
            f"""<div class="card"><h2>🗣️ Your phrases ({html.escape(said[0]['language'] or said[0]['country'])})</h2><table><tbody>"""
            + "".join(f"<tr><td>{html.escape(p['said'])}</td><td><strong style='font-size:1.15rem'>{html.escape(p['local'])}</strong>"
                      f"<br><span style='color:#8b949e'>{html.escape(p['sound'])}</span></td></tr>" for p in said)
            + "</tbody></table></div>")

        going = get_trip(user_id)
        booked = bookings.shown(going.bookings) if going and going.status() in ("now", "upcoming") else []
        booking_block = "" if not booked else (
            f"""<div class="card"><h2>🎫 Booked: {html.escape(going.title())}</h2><table><tbody>"""
            + "".join(f"<tr><td>{html.escape(' '.join(x for x in (b['date'], b['at']) if x))}</td><td><strong>{html.escape(b['title'])}</strong>"
                      f"<br>{html.escape(b['place'])}</td><td><code>{html.escape(b['code'])}</code></td></tr>" for b in booked)
            + "</tbody></table></div>")

        safe_city = re.sub(r"[^a-zA-Z0-9_-]+", "_", city).strip("_") or "Trip"
        filename = f"NineS_Offline_Pack_{safe_city}.html"
        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>NineS Offline Survival Pack — {html.escape(city)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#0d1117; color:#e6edf3; max-width:680px; margin:0 auto; padding:20px; line-height:1.5; }}
    .card {{ background:#161b22; border:1px solid #30363d; border-radius:12px; padding:16px; margin-bottom:14px; }}
    h1 {{ font-size:1.4rem; margin-bottom:6px; }}
    h2 {{ font-size:1rem; color:#58a6ff; text-transform:uppercase; margin-bottom:10px; }}
    table {{ width:100%; border-collapse:collapse; }}
    td, th {{ padding:8px; border-bottom:1px solid #30363d; text-align:left; }}
  </style>
</head>
<body>
  <h1>📴 NineS Offline Pocket Pack: {html.escape(city)}</h1>
  <p style="color:#8b949e;font-size:0.88rem;">Saved {datetime.now().strftime('%b %d, %Y %I:%M %p')} · Works 100% offline</p>

  <div class="card">
    <h2>🚨 Emergency &amp; Essentials</h2>
    <p><strong>Local 911 Equivalent:</strong> {html.escape(country_ctx.emergency_number)}</p>
    <p><strong>Tap Water:</strong> {html.escape(country_ctx.tap_water)}</p>
    <p><strong>Tipping Norm:</strong> {html.escape(country_ctx.tipping_norm)}</p>
    <p><strong>Payment Norm:</strong> {html.escape(country_ctx.payment_norm)}</p>
    <p><strong>Plugs &amp; Voltage:</strong> {html.escape(country_ctx.plug_types)} ({html.escape(country_ctx.voltage_info)})</p>
  </div>

  <div class="card">
    <h2>🏨 Home-Base Hotel &amp; Taxi Card</h2>
    {hotel_block}
  </div>

  {booking_block}
  {phrase_block}

  <div class="card">
    <h2>💵 Live USD ($) Conversion Cheat-Sheet ($1 = {rate:,.2f} {html.escape(curr)})</h2>
    <table><tbody>{conv_rows}</tbody></table>
  </div>

  <div class="card">
    <h2>🧭 Last Synced Nearby Places</h2>
    <ul>{nearby_rows}</ul>
  </div>
</body>
</html>"""
        return html_content, filename

    async def generate_trip_journal_recap(self, user_id: int, hours: int = 18) -> str:
        """Build an evening trip-journal recap from confirmed 15+ min stops, logged notes, and GPS breadcrumbs."""
        since_ts = time.time() - max(1, hours) * 3600
        stops = await self.storage.get_stops_since(user_id, since_ts)
        entries = await self.storage.get_journal_entries(user_id, since_ts=since_ts, limit=30)
        history = await self.storage.get_history_since(user_id, since_ts)

        if not stops and not history and not entries:
            return (
                f"📓 **No stops, journal notes, or GPS breadcrumbs recorded in the last {hours} hours.**\n"
                "Use `/tracker` on your phone (or OwnTracks) while exploring, `/checkin <place>`, or `/log <note>`!"
            )

        total_meters = 0.0
        for i in range(1, len(history)):
            p1, p2 = history[i - 1], history[i]
            step = haversine_meters(p1["latitude"], p1["longitude"], p2["latitude"], p2["longitude"])
            if step < 50000:
                total_meters += step
        total_miles = meters_to_miles(total_meters)

        stop_lines: list[str] = []
        for idx, s in enumerate(stops, 1):
            arr = datetime.fromtimestamp(s.arrived_at).strftime("%I:%M %p")
            dep = datetime.fromtimestamp(s.last_seen_at).strftime("%I:%M %p")
            maps_url = build_google_maps_url(s.neighborhood or s.city, s.latitude, s.longitude)
            stop_lines.append(
                f"{idx}. **{s.neighborhood}, {s.city}** ({s.country}) — "
                f"{arr} to {dep} (**{int(round(s.duration_minutes))} min** stay) | "
                f"Address: {s.formatted_address} | [Map]({maps_url})"
            )

        entry_lines: list[str] = []
        for e in entries:
            ts = datetime.fromtimestamp(e.created_at).strftime("%I:%M %p")
            stars = f" ({e.rating}/5 ⭐)" if e.rating else ""
            entry_lines.append(f"- [{ts} @ {e.title}]{stars}: {e.body}")

        distinct_areas: list[str] = []
        for h in history:
            label = f"{h.get('neighborhood') or h.get('city')}, {h.get('city')}".strip(", ")
            if label and label not in distinct_areas:
                distinct_areas.append(label)

        summary_data = (
            f"=== DAY'S CONFIRMED STOPS (15+ MIN DWELL) OVER LAST {hours} HOURS ===\n"
            + ("\n".join(stop_lines) if stop_lines else "No single stop reached 15+ minutes yet.")
            + "\n\n=== USER'S PERSONAL JOURNAL NOTES TODAY ===\n"
            + ("\n".join(entry_lines) if entry_lines else "None logged manually.")
            + f"\n\n=== BREADCRUMB STATS ===\n"
            f"- Total GPS points logged: {len(history)}\n"
            f"- Total distance covered: {total_miles:.2f} miles ({total_meters:,.0f} meters)\n"
            f"- Neighborhoods traversed: {', '.join(distinct_areas[:12]) or 'N/A'}\n"
        )

        if not self._client:
            return (
                f"📓 **NineS Evening Trip-Journal Recap (Last {hours}h)**\n\n"
                f"**Distance Covered:** {total_miles:.2f} miles across {len(distinct_areas)} areas\n\n"
                "**Confirmed Stops (15+ min stays):**\n"
                + ("\n".join(stop_lines) if stop_lines else "- *No 15+ minute stops logged yet.*")
            )

        prompt = (
            f"Write a warm, engaging **Evening Trip-Journal Recap** for the user's last {hours} hours of travel "
            "based on their confirmed stops (15+ minute stays), personal journal notes, and GPS breadcrumb stats below:\n\n"
            f"{summary_data}\n\n"
            "Include:\n"
            "1. **Day at a Glance:** Total miles covered, neighborhoods explored, and overall arc of the day.\n"
            "2. **Timeline of Stops & Highlights:** Highlight each confirmed 15+ minute stop and personal note with arrival/departure times (12-hour AM/PM), "
            "duration, clickable Google Maps link, and what makes that neighborhood/spot memorable.\n"
            "3. **Tomorrow / Evening Idea:** Based on where they ended up, suggest one great evening wind-down or breakfast idea for tomorrow morning."
        )
        recap_text = await self.ask(user_id, prompt, remember=False, long_form=True)
        self._maybe_schedule_auto_evolve(user_id)
        return recap_text

    # -------------------------------------------------------------------------
    # Autonomous Strategy Self-Improvement Engine
    # -------------------------------------------------------------------------
    async def evolve_strategy(self, user_id: int) -> StrategyProfile:
        """
        Autonomously analyze GPS visit outcomes, Discord emoji reactions, rated journal entries,
        and recent conversation turns to refine NineS's strategy profile for this user.
        """
        current_prof = await self.storage.get_strategy_profile(user_id)
        telemetry = await self.storage.get_strategy_telemetry(user_id)
        recent_chat = await self.memory.recent_pairs(user_id, limit=12)
        # The newest chat turn this reflection can see; stored when it completes, so the nightly
        # review knows whether anything was said since (services/updates.py review_due).
        reflected_through = await self.storage.latest_conversation_turn_id(user_id)

        visited_recs = [r for r in telemetry["recommendations"] if r.get("visited")]
        unvisited_recs = [r for r in telemetry["recommendations"] if not r.get("visited")]

        if visited_recs:
            avg_visited_walk = sum(float(r["distance_miles"]) for r in visited_recs) / len(visited_recs)
            current_prof.preferred_walk_miles = round(
                max(0.25, min(2.0, 0.5 * current_prof.preferred_walk_miles + 0.5 * avg_visited_walk * 1.25)),
                2,
            )

        if not self._client:
            if visited_recs:
                cats = sorted({r["category"] for r in visited_recs})
                pref = f"Frequently visits recommended {', '.join(cats[:3])} spots"
                if pref not in current_prof.learned_preferences:
                    current_prof.learned_preferences.append(pref)
            current_prof.reflection_summary = (
                f"Heuristic update from {len(visited_recs)} visited spots and "
                f"{len(telemetry['feedback'])} feedback signals."
            )
            await self.storage.save_strategy_profile(current_prof)
            await self.storage.save_reflection_state(user_id, reflected_through)
            return current_prof

        self._evolving_users.add(user_id)
        try:
            from services.categories import CATEGORIES
            from services.live_config import load_keywords

            kw = load_keywords()
            rules = live_config.load_rules()
            category_list = ", ".join(f"{c.key}: {c.label}" for c in CATEGORIES)
            # Question + the start of the answer: enough to see where NineS missed the mark
            # (the user re-asking, correcting, or reacting 👎 to something specific).
            chat_sample = [{"q": q[:300], "a": a[:400]} for q, a in recent_chat]
            negative = [f for f in telemetry["feedback"][-25:] if f.get("sentiment") == "negative"]
            reflection_prompt = (
                "You are the **Autonomous Strategy Optimizer** for the NineS Travel Companion agent.\n"
                "Review the user's real-world behavioral telemetry below and output a JSON object that refines "
                "NineS's personalization, communication rules, and proactive alert thresholds.\n\n"
                f"Current Strategy Profile:\n{_compact_json(current_prof.__dict__)}\n\n"
                f"Visited Recommendations (GPS confirmed user walked there):\n{_compact_json(_slim_recs(visited_recs[:12]))}\n\n"
                f"Ignored Recommendations:\n{_compact_json(_slim_recs(unvisited_recs[:12]))}\n\n"
                f"Discord Emoji Feedback on NineS Messages:\n{_compact_json(telemetry['feedback'][-25:])}\n\n"
                f"User's Rated Journal Entries:\n{_compact_json(telemetry['rated_journal_entries'][-15:])}\n\n"
                f"Recent Conversation (question + start of NineS's answer):\n{_compact_json(chat_sample)}\n\n"
                f"Questions that triggered NO place search:\n{json.dumps(list(self._unmatched[user_id]))}\n\n"
                f"Rules NineS already added to its own instructions:\n{json.dumps([r['text'] for r in rules['rules']])}\n"
                f"Rules the user removed (never propose these again):\n{json.dumps(rules['rejected'])}\n\n"
                f"Place categories NineS can search (key: label):\n{category_list}\n\n"
                f"Current custom keywords (word -> category key):\n{json.dumps(kw['added'])}\n"
                f"Words the user does NOT want as keywords:\n{json.dumps(kw['blocked'] + kw['removed'])}\n\n"
                "KEYWORD LEARNING: Look at the questions that triggered no place search. If the user was "
                "clearly asking for a kind of place or venue that NineS failed to recognize (e.g. 'any boba "
                "near me?' should search cafes; 'karaoke tonight?' deserves its own search), suggest a "
                "keyword. Rules: the word/phrase must appear verbatim in one of those questions; it must "
                "name a place, food or activity, not a generic word like 'good' or 'near'; category must "
                "be one of the keys above, or \"new\" to search for the word itself; at most "
                f"{MAX_KEYWORDS_PER_REFLECTION} suggestions; return an empty list if nothing clearly fits "
                "(questions about language, weather, currency, etc. are NOT place searches).\n\n"
                "SELF-TUNING RULES: Look for patterns where NineS's answers missed the mark: the user "
                "re-asked or corrected, reacted 👎, asked for less/more detail, or a kind of request "
                f"kept coming up ({len(negative)} negative reactions below). Propose at most "
                f"{MAX_RULES_PER_REFLECTION} new standing instructions for NineS, each a single "
                "concrete sentence about HOW to answer (format, length, what to include or skip, "
                "what to check first). `times` is how many separate messages show the pattern; a rule needs "
                "at least 2, and a single question about something is never a reason to avoid it. Never propose a rule that already exists, one the user "
                "removed, or anything about secrets, safety, or doing things outside travel help. "
                "Return an empty list when nothing clear stands out; most reflections should.\n\n"
                "Return ONLY valid JSON with this exact schema:\n"
                "{\n"
                '  "learned_preferences": ["up to 8 concise bullet strings describing verified food/sight/pace preferences"],\n'
                '  "communication_rules": ["up to 6 concise rules for how NineS should format or tailor responses"],\n'
                '  "preferred_walk_miles": 0.75,\n'
                '  "effective_distance_meters": 500,\n'
                '  "effective_dwell_minutes": 15,\n'
                '  "effective_cooldown_minutes": 20,\n'
                '  "keyword_suggestions": [{"word": "boba", "category": "cafe", "reason": "short reason"}],\n'
                '  "rule_suggestions": [{"rule": "When listing restaurants, lead with the one that is open now.", "reason": "short reason", "times": 3}],\n'
                '  "reflection_summary": "1-2 sentences explaining what NineS learned and adjusted"\n'
                "}\n"
                "Safety bounds: effective_distance_meters between 350 and 1200; "
                "effective_dwell_minutes between 10 and 30; effective_cooldown_minutes between 15 and 60."
            )
            raw_json = (
                await self._client.generate(
                    reflection_prompt, json_mode=True, long_form=True, effort=REFLECT_EFFORT
                )
            ) or "{}"
            raw_json = raw_json.strip()
            if raw_json.startswith("```"):
                raw_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_json, flags=re.DOTALL).strip()
            data = json.loads(raw_json)

            if isinstance(data.get("learned_preferences"), list):
                current_prof.learned_preferences = [
                    str(x) for x in data["learned_preferences"][:8] if x
                ]
            if isinstance(data.get("communication_rules"), list):
                current_prof.communication_rules = [
                    str(x) for x in data["communication_rules"][:6] if x
                ]
            if isinstance(data.get("preferred_walk_miles"), (int, float)):
                current_prof.preferred_walk_miles = max(
                    0.2, min(2.5, float(data["preferred_walk_miles"]))
                )
            if isinstance(data.get("effective_distance_meters"), (int, float)):
                current_prof.effective_distance_meters = max(
                    350.0, min(1200.0, float(data["effective_distance_meters"]))
                )
            if isinstance(data.get("effective_dwell_minutes"), (int, float)):
                current_prof.effective_dwell_minutes = max(
                    10, min(30, int(data["effective_dwell_minutes"]))
                )
            if isinstance(data.get("effective_cooldown_minutes"), (int, float)):
                current_prof.effective_cooldown_minutes = max(
                    15, min(60, int(data["effective_cooldown_minutes"]))
                )
            if data.get("reflection_summary"):
                current_prof.reflection_summary = str(data["reflection_summary"])

            learned = self._apply_keyword_suggestions(user_id, data.get("keyword_suggestions"))
            self.last_learned_keywords[user_id] = learned
            new_rules = self._apply_rule_suggestions(data.get("rule_suggestions"))
            self.last_learned_rules[user_id] = new_rules
            notes: list[str] = []
            if learned:
                notes.append(
                    "🧠 **I taught myself new keywords** from questions I didn't recognize:\n"
                    + "\n".join(f"- {line}" for line in learned)
                    + "\nUndo any with `/keyword remove <word>` (I won't relearn it)."
                )
            if new_rules:
                notes.append(
                    "🛠️ **I added rules to my own instructions** after reviewing our chats and your reactions:\n"
                    + "\n".join(f"- {line}" for line in new_rules)
                    + "\nSee them with `/rules`; remove any with `/rules remove <id>` (I won't relearn it)."
                )
            if notes and self.on_learning is not None:
                try:
                    await self.on_learning(user_id, "\n\n".join(notes))
                except Exception:
                    logger.exception("Couldn't announce what NineS learned")

            current_prof.last_reflection_at = time.time()
            self.turns_since_reflection[user_id] = 0
            await self.storage.save_strategy_profile(current_prof)
            await self.storage.save_reflection_state(user_id, reflected_through)
            return current_prof
        except Exception as exc:
            logger.warning("Strategy evolution failed: %s", exc)
            return current_prof
        finally:
            self._evolving_users.discard(user_id)

    @staticmethod
    def _apply_rule_suggestions(suggestions: Any) -> list[str]:
        """Run Claude's proposed self-tuning rules through the acceptance policy
        (`accept_rule_suggestion`) and store the ones that pass. Returns display lines."""
        if not isinstance(suggestions, list) or not suggestions:
            return []
        if not get_setting("self_tuning", True):
            logger.info("Self-tuning is off; ignoring %d rule suggestion(s)", len(suggestions))
            return []
        data = live_config.load_rules()
        existing = [r["text"] for r in data["rules"]]
        lines: list[str] = []
        for item in suggestions[:MAX_RULES_PER_REFLECTION]:
            if not isinstance(item, dict):
                continue
            rule = " ".join(str(item.get("rule", "")).split())
            reason = " ".join(str(item.get("reason", "")).split())
            seen = item.get("times")                    # 3.5.0: one question is not a pattern
            if not isinstance(seen, (int, float)) or seen < 2:
                logger.info("Rule suggestion %r rests on fewer than two messages; not adopted", rule)
                continue
            try:
                ok = accept_rule_suggestion(rule, reason, existing, list(data["rejected"]))
            except Exception:
                logger.exception("Rule acceptance policy crashed; rejecting %r", rule)
                ok = False
            if not ok:
                logger.info("Rejected rule suggestion %r (%s)", rule, reason)
                continue
            stored = live_config.add_rule(rule, reason)
            if stored:
                existing.append(stored["text"])
                lines.append(f"`{stored['id']}` {stored['text']}" + (f" *({reason})*" if reason else ""))
        return lines

    def _apply_keyword_suggestions(self, user_id: int, suggestions: Any) -> list[str]:
        """Check Claude's keyword ideas against strict rules, save the good ones,
        and return a human-readable line for each keyword learned."""
        from services.categories import BY_KEY, match_category, resolve_key
        from services.live_config import MAX_LEARNED_KEYWORDS, load_keywords, save_keywords

        if not isinstance(suggestions, list) or not suggestions:
            return []
        kw = load_keywords()
        questions = [q.lower() for q in self._unmatched[user_id]]
        never = set(kw["blocked"]) | set(kw["removed"])
        learned_lines: list[str] = []
        for item in suggestions[:MAX_KEYWORDS_PER_REFLECTION]:
            if len(kw["learned"]) >= MAX_LEARNED_KEYWORDS:
                logger.info("Learned-keyword limit reached; skipping further suggestions")
                break
            if not isinstance(item, dict):
                continue
            word = " ".join(str(item.get("word", "")).lower().split())
            cat_key = str(item.get("category", "")).strip().lower()
            reason = str(item.get("reason", ""))[:120]
            ok = (
                2 <= len(word) <= 30
                and re.fullmatch(r"[a-z0-9][a-z0-9 '\-]*", word) is not None
                and word not in KEYWORD_STOPWORDS
                and not all(w in KEYWORD_STOPWORDS for w in word.split())
                and word not in never
                and word not in kw["added"]
                # Must be the user's own words...
                and any(
                    re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", q)
                    for q in questions
                )
                # ...and something NineS doesn't already understand.
                and match_category(word) is None
                and (cat_key in BY_KEY or cat_key == "new")
            )
            if not ok:
                logger.info("Rejected keyword suggestion %r -> %r", word, cat_key)
                continue
            target = cat_key if cat_key in BY_KEY else f"custom:{word}"
            kw["added"][word] = target
            kw["learned"].append(word)
            cat = resolve_key(target)
            learned_lines.append(
                f"**{word}** → {cat.label if cat else target}" + (f" ({reason})" if reason else "")
            )
            logger.info("Learned keyword %r -> %s (%s)", word, target, reason)
        if learned_lines:
            save_keywords(kw)
            # Those questions are handled now; don't re-suggest from them.
            learned_words = [line.split("**")[1] for line in learned_lines]
            self._unmatched[user_id] = deque(
                (q for q in self._unmatched[user_id]
                 if not any(w in q.lower() for w in learned_words)),
                maxlen=30,
            )
        return learned_lines

    @staticmethod
    def _needs_live_web(prompt: str) -> bool:
        """Questions about what's happening (events, lineups, tonight) need a web search:
        maps data knows where places are, not what's on."""
        text = prompt.lower()
        words = set(re.findall(r"[a-z0-9']+", text))
        return bool(
            words & {"tonight", "tonight's", "lineup", "lineups", "event", "events", "concert",
                     "concerts", "festival", "festivals", "tickets", "happening", "showtimes",
                     "gig", "gigs", "playing", "headliner", "headlining"}
            or any(p in text for p in ("this weekend", "what's on", "whats on", "this evening",
                                       "today's events", "going on"))
        )

    @staticmethod
    def _infer_nearby_category(prompt: str) -> str | None:
        """Which kind of place the question is about (see services/categories.py)."""
        cat = match_category(prompt)
        return cat.key if cat else None

    @staticmethod
    def _offline_fallback_response(
        user_prompt: str,
        state: UserLocationState | None,
        weather: WeatherSnapshot | None,
        country_ctx: CountryTravelContext | None,
        nearby_places: list[NearbyPlace],
    ) -> str:
        lines = ["🛰️ **NineS Live Field Report** *(Offline/Direct Telemetry Mode)*"]
        if state and (state.latitude != 0.0 or state.longitude != 0.0):
            lines.append(
                f"📍 **Location:** {state.neighborhood}, {state.city}, {state.country} "
                f"(`{state.latitude:.4f}, {state.longitude:.4f}`)"
            )
        if weather:
            lines.append(
                f"🌡️ **Weather:** {weather.temp_f}°F ({weather.temp_c}°C) — {weather.condition} "
                f"(Feels like {weather.feels_like_f}°F, Rain chance: {weather.precip_probability}%)"
            )
        if country_ctx:
            if country_ctx.usd_to_local_rate:
                lines.append(
                    f"💵 **USD Exchange Rate:** $1.00 USD = **{country_ctx.usd_to_local_rate:,.2f} {country_ctx.currency_code}** "
                    f"($20 USD ≈ {country_ctx.usd_to_local_rate * 20:,.0f} {country_ctx.currency_code})"
                )
            lines.append(f"🧾 **Tipping:** {country_ctx.tipping_norm}")
            lines.append(f"💳 **Payment:** {country_ctx.payment_norm}")
            lines.append(f"🚰 **Tap Water:** {country_ctx.tap_water}")
            lines.append(f"🚨 **Emergency (Local 911):** {country_ctx.emergency_number}")

        if nearby_places:
            lines.append("\n🧭 **Closest Verified Spots:**")
            for p in nearby_places[:5]:
                lines.append(
                    f"- **[{p.name}]({p.maps_url})** ({p.category}) — **{p.distance_miles:.2f} mi** "
                    f"(~{p.walk_minutes} min walk)\n  🧭 [Walking directions]({p.directions_url})"
                )
        return "\n".join(lines)
