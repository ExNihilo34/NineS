"""Proactive updates: things NineS posts in #nines without being asked.

Runs as one background loop (every 10 minutes) and, per traveler:
- notices when you leave home (more than AWAY_DISTANCE_MILES from home) and come back;
- while you're away: a morning brief (8-11 AM local) and an evening journal digest
  (7-11 PM local) that turns the day's GPS stops, notes and photos into a journal entry;
- when you come home after a trip: one wrap-up digest covering the whole time away;
- at home: a weekly digest on Sunday evening, only if you logged something;
- a nightly self-review (2-6 AM local) that runs the strategy reflection when there are new
  chat turns since the last one (GPS stops alone never trigger it), and a weekly code-change
  proposal on Monday night when errors were logged.

Everything is keyed by your phone's local time (from the weather service's timezone), and
"did I already do this today" lives in data/updates_state.json so restarts don't repeat posts.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING, Any, Awaitable, Callable
from zoneinfo import ZoneInfo

from services import live_config
from services.live_config import get_setting
from services.location import haversine_meters, meters_to_miles
from services.phone_photos import photo_footer, photo_lines
from services.trip import (
    active_trip_here,
    get_trip,
    heads_up_due,
    is_on_trip,
    list_trips,
    mark_reminded,
    trip_heads_up,
)

if TYPE_CHECKING:
    from config import Config
    from services.agent import TravelCompanionAgent
    from services.proposals import ProposalWriter
    from services.storage import CompanionStorage

logger = logging.getLogger("nines.updates")

TICK_SECONDS = 600
# A trip is only a trip if you were away this long; a long lunch across town is not.
MIN_TRIP_HOURS = 6
# The nightly review needs this many new answered questions to be worth a call, or fewer when
# there are also signals (👍/👎, ratings, visits). Since 1.3.0 it never runs without at least
# one new chat turn since the last reflection: GPS stops alone do not trigger it.
REVIEW_MIN_TURNS = 6

MORNING_PROMPT = (
    "Good morning. Write today's **Morning Brief** for the traveler, who is away from home. "
    "Keep it under 220 words, phone-friendly:\n"
    "1. One line on where they woke up and today's weather in °F (°C) with a clothing/umbrella call.\n"
    "2. Today's plan if a saved trip has one for today; otherwise two ideas suited to the weather, "
    "from the verified nearby list when available (with walking time and links as instructed).\n"
    "3. One practical heads-up for an American here today (payment, transit, a closure day, a scam to dodge).\n"
    "4. A one-line local phrase with phonetic pronunciation.\n"
    "No preamble, no sign-off."
)

TRAIL_PAD_S = 3600          # 2.11.0: trail points this far outside the period still name a photo's place

DIGEST_PROMPT = (
    "You are writing a **{kind}** entry for the traveler's own Travel Journal, in the first "
    "person as if they wrote it, from the telemetry below. Warm, specific, honest; no invented "
    "details, no places or facts that aren't in the data. Mention real timings loosely "
    "(\"late morning\", \"after dark\"), the neighborhoods and cities, what they noted and rated, "
    "the weather, miles covered, and one or two reflections. {length} Plain prose with at most "
    "two short paragraphs per day covered; Discord markdown is fine, no headings bigger than bold.\n\n"
    "Period: {start} to {end} (local time)\n"
    "Where they were (GPS trail, oldest first; neighborhood/city with the hour): {trail}\n"
    "Approximate distance covered: {miles} miles\n"
    "Confirmed stops (15+ minutes): {stops}\n"
    "Their own notes, ratings and photos: {notes}\n"
    "Photos and videos they took with the phone (local time @ place: how many; what one of them shows): {photos}\n"
    "Weather samples: {weather}\n\n"
    "Weave the phone's photos in where they fit (what they stopped to photograph, and where); describe "
    "a photo only from the line given for it, and never invent what is in the others."
)


def miles_from_home(lat: float, lon: float, cfg: "Config") -> float:
    return meters_to_miles(haversine_meters(lat, lon, cfg.home_lat, cfg.home_lon))


def home_is_set(cfg: "Config") -> bool:
    """False while HOME_LAT/HOME_LON are blank (both 0.0, the default)."""
    return bool(getattr(cfg, "home_lat", 0.0) or getattr(cfg, "home_lon", 0.0))


def is_away_from_home(lat: float | None, lon: float | None, cfg: "Config") -> bool:
    """True when the phone is further than AWAY_DISTANCE_MILES from home (HOME_LAT/HOME_LON).
    Always False while home is not set: measuring from 0,0 would make every place look "away"."""
    if lat is None or lon is None or (lat == 0.0 and lon == 0.0) or not home_is_set(cfg):
        return False
    return miles_from_home(lat, lon, cfg) >= cfg.away_distance_miles


# 2.3.0: where a location point came from when the phone sent it by itself ("location" = OwnTracks,
# "gps" = the location page or a Shortcut). Anything else was typed or shared by hand.
AUTOMATIC_SOURCES = frozenset({"location", "gps"})


def _span(seconds: float) -> str:
    """'5 hours', '2 days': how long, in round words."""
    hours = max(0.0, seconds) / 3600
    if hours < 1.5:
        return "about an hour"
    if hours < 48:
        return f"{int(round(hours))} hours"
    return f"{int(hours // 24)} days"


class UpdateScheduler:
    def __init__(
        self,
        agent: "TravelCompanionAgent",
        storage: "CompanionStorage",
        cfg: "Config",
        announce: Callable[[str], Awaitable[None]],
        proposals: "ProposalWriter | None" = None,
    ) -> None:
        self.agent = agent
        self.storage = storage
        self.cfg = cfg
        self.announce = announce
        self.proposals = proposals
        self._tz_cache: dict[int, tuple[float, str]] = {}
        self._heads_up_sent: set[tuple[str, int]] = set()      # (trip id, days before): posted this run
        self.last_tick_at: float | None = None
        self.last_error: str = ""
        # 2.11.0: the phone's own photos and videos (services/phone_photos.py), set by run.py; None = off.
        self.photos: Any = None
        self._digest_moments: list = []          # the moments the last digest used, for its preview pictures

    # --- the loop ------------------------------------------------------------
    async def run(self) -> None:
        await asyncio.sleep(90)  # let Discord connect first
        while True:
            try:
                await self.tick()
                self.last_error = ""
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.last_error = type(exc).__name__
                logger.exception("Proactive update tick failed")
            self.last_tick_at = time.time()
            await asyncio.sleep(TICK_SECONDS)

    def _user_ids(self) -> list[int]:
        ids = set(self.cfg.allowed_discord_user_ids)
        if self.cfg.discord_default_user_id:
            ids.add(self.cfg.discord_default_user_id)
        return sorted(ids)

    async def _timezone(self, uid: int, lat: float, lon: float) -> str:
        cached = self._tz_cache.get(uid)
        if cached and time.time() - cached[0] < 6 * 3600:
            return cached[1]
        tz = "America/Los_Angeles"
        try:
            w = await self.agent.weather_currency.get_local_weather(lat, lon)
            if w and w.timezone:
                tz = w.timezone
        except Exception:
            logger.debug("Timezone lookup failed; using %s", tz, exc_info=True)
        self._tz_cache[uid] = (time.time(), tz)
        return tz

    async def tick(self) -> None:
        all_state = live_config.load_state()
        changed = False
        for uid in self._user_ids():
            st: dict[str, Any] = all_state.setdefault(str(uid), {})
            before = dict(st)
            try:
                await self._tick_user(uid, st)
            except Exception:
                logger.exception("Proactive updates for %s failed", uid)
            if st != before:
                changed = True
        if changed:
            live_config.save_state(all_state)

    async def _tick_user(self, uid: int, st: dict[str, Any]) -> None:
        state = await self.storage.get_user_state(uid)
        has_fix = bool(state and (state.latitude != 0.0 or state.longitude != 0.0))
        # 1.6.0: countdown heads-ups for saved trips. They need no GPS fix (the phone may be off for days
        # before a trip), so they come before the check for one.
        if get_setting("proactive_updates", True) and get_setting("trip_reminders", True):
            try:
                await self._trip_heads_up(uid, state if has_fix else None)
            except Exception:
                logger.exception("Trip heads-up for %s failed", uid)
        if not has_fix:
            return
        now = time.time()
        tz = await self._timezone(uid, state.latitude, state.longitude)
        local = datetime.now(ZoneInfo(tz))
        day, hour = local.strftime("%Y-%m-%d"), local.hour
        week = local.strftime("%G-W%V")
        updates_on = bool(get_setting("proactive_updates", True))

        # --- leaving / coming home ------------------------------------------
        away = is_away_from_home(state.latitude, state.longitude, self.cfg)
        if away and not st.get("away"):
            st["away"], st["away_since"] = True, now
            logger.info("User %s is away from home (%s, %s)", uid, state.city, state.country)
            if updates_on:
                await self.announce(
                    f"🧳 Looks like you're out of town ({state.neighborhood or state.city}, "
                    f"{state.country}). I'll post a morning brief and keep a journal digest "
                    "of each day until you're back. `/settings set proactive_updates off` to stop."
                )
        elif not away and st.get("away"):
            st["away"] = False
            since = float(st.get("away_since") or now)
            if updates_on and now - since >= MIN_TRIP_HOURS * 3600:
                await self.post_digest(uid, since, now, kind="trip")
                st["last_digest_ts"] = now

        # --- 2.3.0: the phone went quiet / is back --------------------------------
        try:
            await self._phone_quiet_check(uid, st, now, local)
        except Exception:
            logger.exception("Quiet-phone check for %s failed", uid)

        if not updates_on:
            return

        # --- morning brief ---------------------------------------------------
        trip = get_trip(uid)
        on_trip = is_on_trip(trip, state.latitude, state.longitude, today=local.date()) or (
            active_trip_here(uid, state.latitude, state.longitude, today=local.date()) is not None)
        if 8 <= hour < 11 and st.get("morning_day") != day and (away or on_trip):
            st["morning_day"] = day
            await self.post_morning_brief(uid, state.neighborhood or state.city, state.city)

        # --- evening digest while away ---------------------------------------
        if 19 <= hour < 23 and st.get("digest_day") != day and away:
            st["digest_day"] = day
            since = max(float(st.get("last_digest_ts") or 0), float(st.get("away_since") or 0), now - 24 * 3600)
            if await self.post_digest(uid, since, now, kind="day"):
                st["last_digest_ts"] = now

        # --- weekly digest at home (only if there is something to tell) -----
        if not away and local.weekday() == 6 and 19 <= hour < 23 and st.get("digest_week") != week:
            st["digest_week"] = week
            if await self.post_digest(uid, now - 7 * 86400, now, kind="week"):
                st["last_digest_ts"] = now

        # --- nightly self-review ---------------------------------------------
        if 2 <= hour < 6 and st.get("review_day") != day:
            st["review_day"] = day
            await self.nightly_review(uid)

        # --- weekly code-change proposal -------------------------------------
        if (
            self.proposals is not None and local.weekday() == 0 and 3 <= hour < 6
            and st.get("proposal_week") != week and get_setting("auto_proposals", True)
        ):
            st["proposal_week"] = week
            if self.proposals.has_recent_errors():
                result = await self.proposals.write(focus="errors seen in the last week")
                if result:
                    path, summary = result
                    await self.announce(
                        f"🧾 **Weekly code-change proposal drafted** (`{path.name}`):\n{summary}\n"
                        "I never change my own code; review it with Claude Code when you have a minute."
                    )

    # --- 2.3.0: a heads-up when the phone stops reporting ----------------------
    async def _phone_quiet_check(self, uid: int, st: dict[str, Any], now: float, local: datetime) -> None:
        """One note when the phone has sent no location for `phone_quiet_hours` (default 48; 0 = never), and one
        when it is back. Only for phones that report by themselves (OwnTracks or the location page): after a
        manual check-in nobody expects more points. Said in the daytime only, and the mark is saved by the
        caller before anything else can post, so a restart never repeats the note."""
        hours = get_setting("phone_quiet_hours", live_config.PHONE_QUIET_HOURS_DEFAULT)
        try:
            hours = float(hours)
        except (TypeError, ValueError):
            hours = float(live_config.PHONE_QUIET_HOURS_DEFAULT)
        point = await self.storage.last_point_info(uid)
        if not point:
            return
        last = float(point["recorded_at"])
        told = st.get("phone_quiet_told")
        if told is not None and last > float(told) + 1:
            st.pop("phone_quiet_told", None)
            who = f" ({point['device']})" if point.get("device") else ""
            await self.announce(f"📶 Your phone{who} is sending its location again. "
                                f"It had been quiet for {_span(last - float(told))}.")
            return
        if told is not None or hours <= 0 or point.get("source") not in AUTOMATIC_SOURCES:
            return
        if now - last < hours * 3600 or not (9 <= local.hour < 21):
            return
        st["phone_quiet_told"] = last
        when = datetime.fromtimestamp(last, local.tzinfo).strftime("%a %b %d, %I:%M %p").replace(" 0", " ")
        await self.announce(
            f"📵 **I haven't heard from your phone since {when}** ({_span(now - last)}).\n"
            "If that's a surprise: open the location app once, and check that it may use your location "
            "**Always** (not only while the app is open).\n"
            "-# `/tracker` shows the setup · `/health` shows the link · "
            "`/settings set phone_quiet_hours 0` turns this note off"
        )

    # --- 1.6.0: countdown heads-ups ------------------------------------------
    async def _trip_heads_up(self, uid: int, state: Any) -> None:
        """Post one "14 / 7 / 1 days to go" note for a saved trip that has reached that point (between
        9 AM and 9 PM where the phone is; the computer's own clock without a GPS fix, the same clock the
        trip store counts days with). The milestone is ticked off BEFORE the note is posted and remembered
        in memory too, so a file that cannot be written can never turn into a note every ten minutes.
        At most one trip per tick."""
        tz = None
        if state is not None:
            try:
                tz = await self._timezone(uid, state.latitude, state.longitude)
            except Exception:
                pass
        local = datetime.now(ZoneInfo(tz)) if tz else datetime.now()
        if not 9 <= local.hour <= 20:
            return
        today = local.date()
        for trip in list_trips(uid, include_past=False, today=today):
            due = [t for t in heads_up_due(trip, today) if (trip.id, t) not in self._heads_up_sent]
            if not due:
                continue
            self._heads_up_sent.update((trip.id, t) for t in due)
            if not mark_reminded(uid, trip.id, due):
                logger.warning("Trip heads-up for %s not posted: it could not be marked as sent", trip.id)
                return
            ctx = forecast = None
            try:
                ctx, forecast = await self.agent.trips.trip_facts(trip)
            except Exception:
                logger.debug("No money or weather facts for the heads-up", exc_info=True)
            days = trip.days_until(today)
            await self.announce(trip_heads_up(trip, days if days is not None else min(due), ctx, forecast))
            logger.info("Posted the %s-day heads-up for trip %s", "/".join(map(str, due)), trip.id)
            return

    # --- 1.6.0: a journal digest for a place visited earlier -------------------
    async def visit_window(self, uid: int, place: Any) -> tuple[float, float] | None:
        """When the traveler was last at the place (from the GPS log and stops), padded by two hours.
        None when there is no visit on record."""
        visits = await self.storage.get_visits_near(uid, place.lat, place.lon, place.history_radius())
        if not visits:
            entries = await self.storage.get_journal_entries_near(uid, place.lat, place.lon, place.history_radius(), limit=200)
            if not entries:
                return None
            newest = entries[0].created_at                    # notes only (the GPS log was cleared): that day
            near = [e.created_at for e in entries if newest - e.created_at <= 36 * 3600]
            return min(near) - 7200, max(near) + 7200
        latest = visits[0]
        return float(latest["first_ts"]) - 7200, float(latest["last_ts"]) + 7200

    async def place_digest(self, uid: int, place: Any, days: int | None = None) -> str:
        """The text to post for "write my journal digest for Munich": the digest of the last visit there
        (or of the last `days` days spent there), or a plain line saying why there is none."""
        now = time.time()
        if days:
            since, until = now - days * 86400, now
        else:
            window = await self.visit_window(uid, place)
            if window is None:
                return (f"📓 I have nothing on record for **{place.label}** (no GPS points, stops or journal "
                        "notes there), so there is no digest to write. `/log` with `place:` adds a note for a "
                        "place after the fact.")
            since, until = window
        kind = "day" if until - since <= 36 * 3600 else "trip"
        text = await self.build_digest(uid, since, until, kind=kind, place=place)
        if not text:
            return (f"📓 I couldn't write a digest for **{place.label}**: nothing happened there in that time, "
                    "or the AI is offline right now.")
        pad = 0 if days else 7200                             # a visit window is padded by two hours
        first, last = datetime.fromtimestamp(since + pad), datetime.fromtimestamp(until - pad)
        span = f"{first:%b} {first.day}" if first.date() >= last.date() else f"{first:%b} {first.day} – {last:%b} {last.day}"
        return (f"📓 **Journal digest — {place.label}** ({span}, {last.year})\n{text}\n\n"
                "*(Saved to your Travel Journal.)*")

    # --- the posts -----------------------------------------------------------
    async def post_morning_brief(self, uid: int, place: str, city: str) -> None:
        text = await self.agent.ask(
            uid, MORNING_PROMPT, include_nearby_category=["cafe", "attraction"], remember=False
        )
        await self.announce(f"☀️ **Morning Brief — {place}, {city}**\n{text}")

    async def build_digest(self, uid: int, since_ts: float, until_ts: float, kind: str = "day",
                           place: Any = None) -> str | None:
        """Write a journal digest for the period, save it as a journal entry, and return it.
        None when nothing happened (no stops, notes or movement) or the AI is offline.
        1.6.0: with `place` (a PlaceFocus) only what happened at that place counts, and the entry is
        filed there and dated at the end of the period instead of here and now."""
        client = self.agent._client
        if client is None:
            return None
        trail = [h for h in await self.storage.get_history_since(uid, since_ts) if h["recorded_at"] <= until_ts]
        if place is None:
            stops = [s for s in await self.storage.get_stops_since(uid, since_ts) if s.arrived_at <= until_ts]
            entries = [
                e for e in await self.storage.get_journal_entries(uid, since_ts=since_ts, limit=80)
                if e.entry_type != "digest" and e.created_at <= until_ts
            ]
        else:
            reach = place.history_radius()
            stops = [s for s in await self.storage.get_stops_near(uid, place.lat, place.lon, reach, limit=200)
                     if since_ts <= s.arrived_at <= until_ts]
            stops.reverse()                                   # oldest first, like get_stops_since
            entries = [e for e in await self.storage.get_journal_entries_near(uid, place.lat, place.lon, reach, limit=200)
                       if since_ts <= e.created_at <= until_ts]
            trail = [h for h in trail
                     if haversine_meters(place.lat, place.lon, h["latitude"], h["longitude"]) <= reach]
        moments = await self._photo_moments(uid, since_ts, until_ts, place, kind)
        miles = 0.0
        for a, b in zip(trail, trail[1:]):
            miles += meters_to_miles(haversine_meters(a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
        if not stops and not entries and miles < 0.5 and not moments:
            return None

        state = await self.storage.get_user_state(uid)
        if place is None:
            tz = await self._timezone(uid, state.latitude, state.longitude) if state else "America/Los_Angeles"
        else:
            # The place's own time zone; never through _timezone(), which remembers one zone per traveler.
            tz = "America/Los_Angeles"
            try:
                there = await self.agent.weather_currency.get_local_weather(place.lat, place.lon)
                tz = getattr(there, "timezone", None) or tz
            except Exception:
                logger.debug("No time zone for the place; using Pacific time", exc_info=True)
        try:
            zone = ZoneInfo(tz)
        except Exception:
            zone = ZoneInfo("America/Los_Angeles")

        def local(ts: float) -> str:
            return datetime.fromtimestamp(ts, zone).strftime("%a %b %d, %I %p").replace(" 0", " ")

        # The GPS trail, thinned to one line per place change.
        trail_lines: list[str] = []
        last_key = ""
        for h in trail:
            key = f"{h.get('neighborhood') or ''}|{h.get('city') or ''}"
            if key != last_key and key.strip("|"):
                trail_lines.append(f"{h.get('neighborhood') or h.get('city')}, {h.get('city')} ({local(h['recorded_at'])})")
                last_key = key
        stop_lines = [
            f"{s.neighborhood or s.city}, {s.city} — arrived {local(s.arrived_at)}, stayed {int(round(s.duration_minutes))} min"
            for s in stops
        ]
        note_lines = [
            f"{local(e.created_at)} @ {e.title}: {e.body[:300]}"
            + (f" (rated {e.rating}/5)" if e.rating else "")
            + (" [photo]" if e.media_url else "")
            for e in entries
        ]
        weather = sorted({e.weather_summary for e in entries if e.weather_summary})
        kind_label = {"day": "day-in-the-life", "trip": "trip wrap-up", "week": "week-at-home"}.get(kind, kind)
        length = (
            "Cover the whole trip in 250-450 words." if kind == "trip"
            else "Keep it to 120-220 words."
        )
        prompt = DIGEST_PROMPT.format(
            kind=kind_label, length=length, start=local(since_ts), end=local(until_ts),
            trail="; ".join(trail_lines[:40]) or "no GPS trail",
            miles=f"{miles:.1f}", stops="; ".join(stop_lines[:30]) or "none",
            notes="\n".join(note_lines[:40]) or "none", weather=", ".join(weather[:6]) or "n/a",
            photos=photo_lines(moments, local),
        )
        self._digest_moments = moments
        text = (await client.generate(
            prompt, system=self.agent.system_prompt(), long_form=(kind == "trip"),
            effort=None if kind == "trip" else "medium",
        )).strip()
        if not text:
            return None
        title = {"day": "Day digest", "trip": "Trip wrap-up", "week": "Week at home"}.get(kind, "Digest")
        if place is not None:
            await self.storage.add_journal_entry(
                user_id=uid, entry_type="digest", title=f"{title} — {place.label}", body=text,
                latitude=place.lat, longitude=place.lon, neighborhood=place.neighborhood,
                city=place.city or place.label, country=place.country, country_code=place.country_code,
                weather_summary=weather[-1] if weather else "", created_at=min(until_ts, time.time()),
            )
            return text
        city = state.city if state else ""
        await self.storage.add_journal_entry(
            user_id=uid, entry_type="digest", title=f"{title} — {city}".strip(" —"), body=text,
            latitude=state.latitude if state else 0.0, longitude=state.longitude if state else 0.0,
            neighborhood=state.neighborhood if state else "", city=city,
            country=state.country if state else "", country_code=state.country_code if state else "",
            weather_summary=weather[-1] if weather else "",
        )
        return text

    async def post_digest(self, uid: int, since_ts: float, until_ts: float, kind: str = "day") -> bool:
        text = await self.build_digest(uid, since_ts, until_ts, kind)
        if not text:
            return False
        state = await self.storage.get_user_state(uid)
        where = f" — {state.city}" if state and state.city else ""
        head = {"day": "📓 **Journal digest", "trip": "🧳 **Trip wrap-up", "week": "📓 **This week at home"}.get(kind, "📓 **Digest")
        body = f"{head}{where}**\n{text}\n\n*(Saved to your Travel Journal. `/journal action:export` for the keepsake book.)*"
        files = await self._digest_previews()
        if files:
            # 2.11.0: a few of the phone's own photos from the period ride along with the digest.
            body += f"\n📸 *{photo_footer(self._digest_moments)}*"
            await self.announce(body, files=files)
        else:
            await self.announce(body)
        return True

    # --- 2.11.0: the phone's photos and videos -------------------------------------
    async def _photo_moments(self, uid: int, since_ts: float, until_ts: float, place: Any, kind: str) -> list:
        """The period's photo moments, tied to NineS's own GPS trail. [] when photos are off."""
        if self.photos is None:
            return []
        full_trail = [h for h in await self.storage.get_history_since(uid, since_ts - TRAIL_PAD_S)
                      if h["recorded_at"] <= until_ts + TRAIL_PAD_S]
        keep = None
        if place is not None:
            reach = place.history_radius()
            here = [h for h in full_trail if haversine_meters(place.lat, place.lon, h["latitude"], h["longitude"]) <= reach]

            def at_place(shot: Any) -> bool:
                if shot.lat is not None:
                    return haversine_meters(place.lat, place.lon, shot.lat, shot.lon) <= reach
                return any(abs(float(h["recorded_at"]) - shot.ts) <= 1800 for h in here)
            keep = at_place
        try:
            return await self.photos.moments(since_ts, until_ts, full_trail,
                                             max_captions=8 if kind == "trip" else 5, place_filter=keep)
        except Exception:
            logger.exception("Phone photos skipped for this digest")
            return []

    async def _digest_previews(self) -> list:
        if self.photos is None or not self._digest_moments:
            return []
        try:
            return await self.photos.previews_for(self._digest_moments, limit=4)
        except Exception:
            logger.exception("No preview pictures for the digest")
            return []

    async def nightly_review(self, uid: int) -> None:
        """Reflect on the day's chats and reactions if there is anything new; tidy memory."""
        try:
            await self.agent.memory.summarize(uid)
        except Exception:
            logger.debug("Nightly memory summary skipped", exc_info=True)
        if await self.review_due(uid):
            await self.agent.evolve_strategy(uid)

    async def review_due(self, uid: int) -> bool:
        """Whether tonight's reflection (a Sonnet call) is worth making: only when the traveler
        has chatted since the last one. The count comes from the database (turns newer than the
        last reflected turn id), so it survives restarts."""
        new_turns = await self.storage.count_chat_turns_since_reflection(uid)
        if new_turns <= 0:
            logger.info("Nightly self-review for %s skipped: no new chat turns since the last one", uid)
            return False
        prof = await self.storage.get_strategy_profile(uid)
        signals = prof.signal_count_since_reflection
        if signals > 0 or new_turns >= REVIEW_MIN_TURNS:
            logger.info("Nightly self-review for %s (%d signals, %d new turns)", uid, signals, new_turns)
            return True
        return False
