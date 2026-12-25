"""The desk link (3.0.0): how the native desktop program talks to the running NineS.

Two halves live here:

  * `Desk`      what the desktop can ask for, one small method per action. Answers are plain data (numbers,
                dates, names, text), never ready-made chat messages, so the desktop can draw them properly.
  * `DeskLink`  a second, tiny web server that carries those actions.

The link is deliberately NOT part of web/server.py. That server is reachable from the internet (the phone needs
it); this one listens on 127.0.0.1 only, on its own port, and answers nobody without the key that NineS writes
to `data/desk_link.json` at every start. It refuses requests that come from a web page (an Origin header) or
that were addressed to any other host name, so a web site open in a browser on this PC cannot use it either.
"""
from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import os
import re
import secrets
import socket
import time
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from services import bookings, checklist, checkup, finds, keeps, mentions, live_config, metrics, notices, phrases, plan_edit, recall, spending, story
from services import today as today_plan
from services.finds import nearby_dict
from services import trip as trips
from services.categories import CATEGORIES, match_category, parse_filters, resolve_key
from services.llm import live_text
from services.outlook import outlook
from services.phone_photos import why_not
from services.zones import Zones, mark, spot
from services.places import PlaceFocus
from services.shapes import (day_span, meters, draft_text, entry_dict, known, lookback, place_label, plan_parts, stop_dict, sun_times,
                             thin_trail, trail_miles, turn_dict, visited, without_jumps)
from services.tts import resolve_tts_lang, synthesize_pronunciation_mp3
from services.websearch import look_up

logger = logging.getLogger(__name__)

DEFAULT_PORT = 8767
LINK_FILE = "desk_link.json"
MAX_BODY = 24 * 1024 * 1024            # photos are sent inside the request
MAX_IMAGES = 4
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}


class DeskError(Exception):
    """A plain-word reason the desktop shows as it is."""


ACTIONS: dict[str, Callable[..., Awaitable[Any]]] = {}


def action(name: str) -> Callable[[Callable[..., Awaitable[Any]]], Callable[..., Awaitable[Any]]]:
    def keep(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        ACTIONS[name] = fn
        return fn
    return keep


# --- small helpers ------------------------------------------------------------------------------------
def _text(params: dict, key: str, limit: int = 500, need: str = "") -> str:
    value = " ".join(str(params.get(key) or "").split())[:limit]
    if need and not value:
        raise DeskError(need)
    return value


def _long_text(params: dict, key: str, limit: int, need: str = "") -> str:
    value = str(params.get(key) or "").strip()[:limit]
    if need and not value:
        raise DeskError(need)
    return value


def _point(params: dict) -> tuple[float, float]:
    try:
        lat, lon = float(params["lat"]), float(params["lon"])
    except (KeyError, TypeError, ValueError):
        raise DeskError("That place has no spot on the map.") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat, lon) == (0.0, 0.0):
        raise DeskError("That place has no spot on the map.")
    return lat, lon


def _int(params: dict, key: str, default: int, lo: int, hi: int) -> int:
    try:
        value = int(float(params.get(key, default)))
    except (TypeError, ValueError, OverflowError):
        value = default
    return max(lo, min(hi, value))


def open_first(places: list[dict]) -> list[dict]:
    """For "open now": what is known to be open, then what might be (no hours on the map). Never what is closed."""
    return [p for p in places if p["open"]] + [{**p, "hours": p["hours"] or "Hours not known"} for p in places if p["open"] is None]


NOT_A_PHARMACY = re.compile(r"massage|herb|acupunct|oriental|chinese med|homeopath|veterin|supplement|vitamin", re.I)


def in_need(places: list, kind: str) -> list:
    """For someone who is hurt: real hospitals (those known to take emergencies first, unless much farther) before
    clinics, real pharmacies before herb and massage shops."""
    def rank(p: Any) -> float:
        far = p.distance_miles + 0.5
        if kind == "hospital":
            clinic = "clinic" in p.category.lower() or "hospital" not in f"{p.category} {p.name}".lower()
            return far * ({True: 1, False: 4}.get(p.emergency_room, 1.7)) * (3 if clinic and not p.emergency_room else 1)
        return far * (8 if NOT_A_PHARMACY.search(p.name) else 1)
    return sorted(places, key=rank)[:4]


# --- the actions --------------------------------------------------------------------------------------
class Desk:
    def __init__(self, *, cfg: Any, storage: Any, agent: Any, location: Any, weather: Any, updates: Any = None,
                 proposals: Any = None, bot: Any = None, status_report: Any = None, version: str = "",
                 notes: Optional[dict] = None, restart: Optional[Callable[[], None]] = None) -> None:
        self.cfg, self.storage, self.agent = cfg, storage, agent
        self.location, self.weather = location, weather
        self.updates, self.proposals, self.bot = updates, proposals, bot
        self._drafts: dict[str, str] = {}
        self._jobs: dict[str, asyncio.Task] = {}
        self.status_report, self.version, self.notes = status_report, version, notes or {}
        self.restart = restart
        self.started_at = time.time()
        self._forecasts: dict[tuple, tuple[float, Any]] = {}
        self._briefing_file = Path(cfg.db_path).parent / "desk_briefing.json"
        self._by_hand: dict[str, tuple[str, str, dict]] = {}         # trip -> its plan before and after the last change by hand
        self.zones = Zones(Path(cfg.db_path).parent / "zones.json", self._zone_of)

    async def _zone_of(self, lat: float, lon: float) -> Optional[str]:
        snap = await self.weather.get_local_weather(lat, lon)
        return snap.timezone if snap else None

    @property
    def uid(self) -> int:
        uid = self.cfg.discord_default_user_id
        if not uid:
            raise DeskError("NineS doesn't know whose companion it is: DISCORD_DEFAULT_USER_ID is not set.")
        return int(uid)

    async def handle(self, name: str, params: dict) -> dict:
        fn = ACTIONS.get(name)
        if fn is None:
            return {"ok": False, "error": "This NineS doesn't know that request. Its two halves may be different "
                                          "versions: restart NineS and open the program again."}
        started = time.time()
        try:
            draft = str(params.pop("draft", "") or "")[:40]
            data = await (self._watched(draft, fn, params) if draft else fn(self, params))
            metrics.count("desk", name)
            return {"ok": True, "data": data, "took": round(time.time() - started, 2)}
        except (DeskError, phrases.PhraseError, bookings.BookingError, spending.SpendError) as exc:
            return {"ok": False, "error": str(exc)}
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Desk action %s failed", name)
            metrics.count("failed", f"desk {name}")
            return {"ok": False, "error": "Something went wrong inside NineS. The details are in its log. "
                                          "Trying again often helps."}

    # - answers while they are written (3.4.0) -
    async def _watched(self, draft: str, fn: Any, params: dict) -> dict:
        """Run an action whose text can be read while it is written (`draft`) and which can be stopped (`stop`)."""
        def sink(text: str) -> None:
            if draft in self._drafts:
                self._drafts[draft] = text
        self._drafts[draft] = ""
        with live_text(sink):
            task = self._jobs[draft] = asyncio.create_task(fn(self, params))
        try:
            return await task
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if task.cancelled() and not (current and current.cancelling()):
                raise DeskError("Stopped.") from None
            task.cancel()
            raise
        finally:
            self._drafts.pop(draft, None)
            self._jobs.pop(draft, None)

    @action("draft")
    async def draft(self, params: dict) -> dict:
        return {"text": draft_text(self._drafts.get(str(params.get("id") or ""), ""))}

    @action("stop")
    async def stop(self, params: dict) -> dict:
        task = self._jobs.get(str(params.get("id") or ""))
        return {"stopped": bool(task and task.cancel())}

    # - where, weather, money -
    async def _state(self) -> Any:
        return await self.storage.get_user_state(self.uid)

    @staticmethod
    def _has_fix(state: Any) -> bool:
        return bool(state and (state.latitude or state.longitude))

    async def _need_fix(self) -> Any:
        state = await self._state()
        if not self._has_fix(state):
            raise DeskError("I don't know where you are yet. Check in with a place name, or connect your phone "
                            "under Settings.")
        return state

    async def _weather(self, lat: float, lon: float, days: int = 6) -> dict:
        """Now and the coming days; {} when the weather service is quiet. The forecast is kept 30 minutes."""
        key = (round(lat, 2), round(lon, 2), days)
        hit = self._forecasts.get(key)

        async def forecast() -> Any:
            if hit and time.time() - hit[0] < 1800:
                return hit[1]
            today = date.today()
            got = await self.weather.get_daily_forecast(lat, lon, today, today + timedelta(days=days - 1))
            if got:
                if len(self._forecasts) > 100:
                    self._forecasts.clear()
                self._forecasts[key] = (time.time(), got)
            return got or (hit[1] if hit else None)
        now, daily, hours = await asyncio.gather(self.weather.get_local_weather(lat, lon), forecast(),
                                                 self.weather.get_hours(lat, lon), return_exceptions=True)
        out: dict = {}
        if now and not isinstance(now, BaseException):
            out["now"] = asdict(now)
        if isinstance(daily, list):
            out["days"] = daily
        if isinstance(hours, list) and hours:
            if "now" in out:                          # the first hour is what is measured now, not what was forecast for it
                hours = [{**hours[0], "temp": round(now.temp_f), "feels": round(now.feels_like_f), "condition": now.condition}, *hours[1:]]
            out["hours"], out["outlook"] = hours, outlook(hours)
        return out

    async def _country(self, code: str) -> dict:
        try:
            ctx = await self.weather.get_country_context(code or "US")
            return asdict(ctx)
        except Exception:
            logger.warning("Desk: country facts unavailable")
            return {}

    def _saved_briefing(self) -> Optional[dict]:
        try:
            got = json.loads(self._briefing_file.read_text(encoding="utf-8"))
            return got if isinstance(got, dict) and got.get("text") else None
        except (OSError, ValueError):
            return None

    def _keep_briefing(self, place: str, text: str) -> dict:
        kept = {"place": place, "text": text, "at": time.time()}
        try:
            tmp = self._briefing_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._briefing_file)
        except OSError:
            logger.warning("Desk: the briefing could not be kept")
        return kept

    async def _check(self) -> dict:
        if self.bot is not None:
            facts = await self.bot.health_facts()
        else:
            facts = {"version": self.version, "uptime_s": time.time() - self.started_at}
            if self.status_report is not None:
                report = await self.status_report()
                facts.update({k: report[k] for k in ("discord", "ai", "updates", "last_backup") if k in report})
            point = await self.storage.last_point_info(self.uid)
            facts["phone"] = ({"age_s": time.time() - float(point["recorded_at"]), "device": point.get("device"),
                               "source": point.get("source")} if point else {"age_s": None})
            facts["budget"] = await asyncio.to_thread(self.agent.chat_budget.snapshot)
        built = checkup.build(facts)
        names = {checkup.PROBLEM: "problem", checkup.WATCH: "watch"}
        return {"title": checkup.TITLES[built.level], "level": names.get(built.level, "ok"),
                "lines": [{"level": names.get(x.level, "ok"), "name": x.label, "text": x.text} for x in built.lines]}

    @action("ping")
    async def ping(self, params: dict) -> dict:
        return {"version": self.version, "up": time.time() - self.started_at}

    @action("overview")
    async def overview(self, params: dict) -> dict:
        state = await self._state()
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        out: dict = {"version": self.version, "owner": getattr(self.cfg, "owner_name", "") or "", "place": None,
                     "weather": {}, "money": {}, "hotel": None, "proactive": True}
        jobs: dict[str, Any] = {"check": self._check(),
                                "stops": self.storage.get_stops_since(self.uid, midnight),
                                "trail": self.storage.get_history_since(self.uid, midnight),
                                "entries": self._latest_entries(1),
                                "phone": self.storage.has_phone_points(self.uid)}
        if state is not None:
            out["proactive"] = bool(state.proactive_enabled)
            if state.hotel_name:
                out["hotel"] = {"name": state.hotel_name, "address": state.hotel_address or "",
                                "lat": state.hotel_lat, "lon": state.hotel_lon}
        if self._has_fix(state):
            out["place"] = {"name": place_label(state.neighborhood, state.city, state.country),
                            "neighborhood": known(state.neighborhood), "city": known(state.city),
                            "country": known(state.country), "code": state.country_code or "",
                            "address": state.formatted_address or "", "lat": state.latitude, "lon": state.longitude,
                            "accuracy": state.accuracy_m, "updated": state.updated_at,
                            "since": state.dwell_started_at,
                            "sun": sun_times(state.latitude, state.longitude, time.time())}
            jobs["weather"] = self._weather(state.latitude, state.longitude)
            jobs["money"] = self._country(state.country_code)
        done = dict(zip(jobs, await asyncio.gather(*jobs.values(), return_exceptions=True)))
        for key, value in done.items():
            if isinstance(value, BaseException):
                logger.warning("Desk overview: %s is missing (%s)", key, type(value).__name__)
                done[key] = None
        out["weather"], out["money"] = done.get("weather") or {}, done.get("money") or {}
        out["check"] = done["check"] or {"title": "NineS is running", "level": "watch", "lines": []}
        out["stops"] = [stop_dict(s) for s in done["stops"] or []]
        out["miles_today"] = trail_miles(thin_trail(done["trail"] or []))
        out["pings_today"] = len(done["trail"] or [])
        out["phone_known"] = bool(done["phone"])
        out["journal"] = (done["entries"] or [None])[0]
        focus = trips.get_trip(self.uid)
        out["trip"] = self._trip_row(focus, focus) if focus else None
        out["today"] = self._today(state, focus, done["stops"] or [], (out["weather"].get("now") or {}).get("timezone") or "")
        out["briefing"] = self._saved_briefing()
        out["news"] = notices.unread()
        return out

    def _today(self, state: Any, focus: Any, stops: list, zone: str = "") -> Optional[dict]:
        """Today's part of the plan of the trip you are on, or None."""
        if not zone and self._has_fix(state):
            zone = self.zones.known.get(spot({"lat": state.latitude, "lon": state.longitude}), "")
        day = today_plan.local_date(zone)
        on = [t for t in trips.list_trips(self.uid, include_past=True) if (t.itinerary.strip() or t.bookings) and t.start_date and t.start_date <= day <= (t.end_date or day)]
        on.sort(key=lambda t: focus is None or t.id != focus.id)
        for t in on:
            plan = today_plan.plan_of(day, self._plan_days(t), t.been, stops, bookings.shown(t.bookings))
            if plan:
                money = spending.summary(t.spent, t.budget, t.start_date, t.end_date, day) if t.spent or t.budget else None
                return {**plan, "id": t.id, "trip": t.title(), "spent": money and {k: money[k] for k in ("today", "each", "total", "budget")}}
        return None

    @action("notices")
    async def notices(self, params: dict) -> dict:
        """What NineS said by itself, newest first."""
        return {"notices": notices.latest()}

    @action("notices_seen")
    async def notices_seen(self, params: dict) -> dict:
        notices.mark_seen(min(float(params.get("until") or 0), time.time() + 1))
        return notices.unread()

    async def _latest_entries(self, count: int, days: int = 3650) -> list[dict]:
        rows = await self.storage.get_journal_entries(self.uid, since_ts=time.time() - days * 86400, limit=2000)
        return await self.zones.fill([entry_dict(e) for e in rows[::-1][:count]])

    @action("checkin")
    async def checkin(self, params: dict) -> dict:
        where = _text(params, "place", 200, "Type a place, an address or a landmark.")
        geo = await self.location.geocode(where)
        if not geo:
            raise DeskError(f"I couldn't find “{where}” on the map. Try adding the city or country.")
        await self.storage.upsert_location(
            user_id=self.uid, latitude=geo.latitude, longitude=geo.longitude, neighborhood=geo.neighborhood,
            city=geo.city, region=geo.region, country=geo.country, country_code=geo.country_code,
            formatted_address=geo.formatted_address, source="desktop_checkin",
            dwell_minutes_threshold=self.cfg.dwell_minutes, dwell_radius_meters=self.cfg.dwell_radius_meters)
        return {"place": place_label(geo.neighborhood, geo.city, geo.country), "lat": geo.latitude,
                "lon": geo.longitude}

    @action("briefing")
    async def briefing(self, params: dict) -> dict:
        where = _text(params, "place", 200)
        if where:
            focus = await self._find(where)
            return {"place": focus.label, "text": await self.agent.generate_place_briefing(self.uid, focus),
                    "at": time.time()}
        state = await self._need_fix()
        text = await self.agent.generate_proactive_neighborhood_briefing(self.uid)
        await self.storage.mark_proactive_notified(self.uid, state.latitude, state.longitude, state.neighborhood,
                                                   state.city)
        return self._keep_briefing(place_label(state.neighborhood, state.city, state.country), text)

    async def _find(self, where: str) -> Any:
        state = await self._state()
        near = (state.latitude, state.longitude) if self._has_fix(state) else None
        focus = await self.agent.places.resolve(where, near=near)
        if focus is None:
            raise DeskError(f"I couldn't find “{where}” on the map. Try adding the city or country.")
        return focus

    # - talking -
    @action("ask")
    async def ask(self, params: dict) -> dict:
        text = _long_text(params, "text", 6000)
        images: list[tuple[bytes, str]] = []
        for item in (params.get("images") or [])[:MAX_IMAGES]:
            kind = str((item or {}).get("type") or "")
            if kind not in IMAGE_TYPES:
                raise DeskError("I can look at JPEG, PNG, WebP and GIF pictures.")
            try:
                images.append((base64.b64decode(item.get("data") or "", validate=True), kind))
            except ValueError:
                raise DeskError("That picture could not be read.") from None
        if not text and not images:
            raise DeskError("Type a question first.")
        started = time.time()
        reply = await self.agent.ask(self.uid, text or "What is this, and what should I know about it?",
                                     images=images or None)
        metrics.timed("chats", time.time() - started)
        return {"text": reply, "at": time.time(), "places": mentions.of(reply)}

    @action("conversation")
    async def conversation(self, params: dict) -> dict:
        turns = await self.storage.get_conversation_turns(self.uid, limit=_int(params, "limit", 60, 1, 200))
        info = await self.agent.memory.describe(self.uid)
        named = mentions.book()
        return {"turns": [{**turn_dict(t["role"], t["content"], t["created_at"]), "places": mentions.of(t["content"], named) if t["role"] != "user" else []} for t in turns],
                "summary": info.get("summary") or ""}

    @action("forget")
    async def forget(self, params: dict) -> dict:
        await self.agent.clear_history(self.uid)
        return {}

    @action("recall")
    async def recall(self, params: dict) -> dict:
        """One search over everything the traveler has. Stays on this PC; no model is asked."""
        words = _text(params, "q", 120)
        talk, kept = await self.conversation({"limit": 200}), await self._kept()
        entries, stops = await self.storage.get_journal_entries(self.uid, since_ts=0, limit=2000), await self.storage.get_stops_since(self.uid, 0)
        journal = {"entries": mark([entry_dict(e) for e in entries], self.zones.known), "stops": mark([stop_dict(s) for s in stops], self.zones.known)}   # known zones only: nothing is asked while typing
        going = [{**self._trip_row(t, None), "days": self._plan_days(t), "costs": t.spent} for t in trips.list_trips(self.uid, include_past=True)]
        return {"hits": await asyncio.to_thread(recall.search, words, {**journal, **talk, "kept": kept["places"], "trips": going, "phrases": phrases.book()})}

    # - places -
    @action("categories")
    async def categories(self, params: dict) -> list:
        return [{"key": c.key, "label": c.label} for c in CATEGORIES]

    @action("nearby")
    async def nearby(self, params: dict) -> dict:
        """The verified places themselves, straight from the map services: no AI, so it is quick and free."""
        what = _text(params, "what", 80, "What are you looking for?")
        where = _text(params, "place", 200)
        filters = parse_filters(what)
        if params.get("open_now"):
            filters.open_now = True
        found = match_category(what)
        category = found.key if found else what
        limit = _int(params, "limit", 12, 3, 20)
        # Google leaves closed places out by itself. The free map can't, so more are fetched and sorted out here.
        fetch = limit if getattr(self.location, "google_maps_api_key", None) or not filters.open_now else 80
        radius = int(float(live_config.get_setting("search_radius_miles", 0.75)) * 1609.344)
        if params.get("miles"):
            radius = int(max(0.1, min(5.0, float(params["miles"]))) * 1609.344)
        if where:
            from services.places import search_places
            focus = await self._find(where)
            rows = await search_places(self.location, focus, [category], fetch, filters)
            center, label = (focus.lat, focus.lon), focus.label
        else:
            state = await self._state()
            if params.get("lat") is not None:                 # 5.7.0: the phone asks from where it is now
                center = _point(params)
                close = self._has_fix(state) and meters(*center, state.latitude, state.longitude) < 400
                label = place_label(state.neighborhood, state.city) if close else "where your phone was"
            else:
                state = await self._need_fix()
                center, label = (state.latitude, state.longitude), place_label(state.neighborhood, state.city)
            try:
                rows = await self.location.find_nearby_places(*center, category=category,
                                                              radius_m=radius, limit=fetch, filters=filters)
            except RuntimeError as exc:
                logger.warning("Desk: place search failed (%s)", exc)
                raise DeskError("The map services are busy right now. Try again in a minute.") from None
        clock = await self._clock(*center) if any(p.hours for p in rows) else None
        places = [{**nearby_dict(p, clock), "raw_hours": p.hours or ""} for p in rows]
        places = open_first(places)[:limit] if filters.open_now else places[:limit]
        raw = [p.pop("raw_hours") for p in places]
        out = {"what": found.label if found else what, "where": label, "lat": center[0], "lon": center[1], "places": places, "elsewhere": bool(where)}
        await asyncio.to_thread(finds.remember, out, what, where, bool(params.get("open_now")), raw, getattr(getattr(clock, "tzinfo", None), "key", ""))
        return {**out, "at": time.time()}

    @action("nearby_last")
    async def nearby_last(self, params: dict) -> dict:
        """The last answer to the same search, at once, while `nearby` asks the map services again. {} when there is none."""
        what, where = _text(params, "what", 80, "What are you looking for?"), _text(params, "place", 200)
        state = await self._state()
        here = (state.latitude, state.longitude) if self._has_fix(state) else None
        return finds.recall(what, where, bool(params.get("open_now")), here) or {}

    @action("finds")
    async def recent_finds(self, params: dict) -> dict:
        if params.get("forget"):
            await asyncio.to_thread(finds.forget)
        return {"recent": finds.recent()}

    # - kept places -
    async def _kept(self) -> dict:
        state = await self._state()
        here = (state.latitude, state.longitude) if self._has_fix(state) else None
        ahead = [(t.city or t.title(), t.lat, t.lon) for t in trips.list_trips(self.uid, include_past=False) if t.lat or t.lon]
        return {"places": keeps.grouped(here, ahead)}

    @action("keeps")
    async def keeps(self, params: dict) -> dict:
        return await self._kept()

    @action("keep")
    async def keep(self, params: dict) -> dict:
        row = self._keeping(keeps.keep, params.get("place") if isinstance(params.get("place"), dict) else {})
        return {"id": row["id"], "name": row["name"], **await self._kept()}

    @action("keep_change")
    async def keep_change(self, params: dict) -> dict:
        self._keeping(keeps.change, str(params.get("id") or ""), note=_text(params, "note", 300) if "note" in params else None,
                      been=bool(params["been"]) if "been" in params else None)
        return await self._kept()

    @action("keep_drop")
    async def keep_drop(self, params: dict) -> dict:
        row = self._keeping(keeps.drop, str(params.get("id") or ""))
        return {"name": row["name"], **await self._kept()}

    @action("keep_restore")
    async def keep_restore(self, params: dict) -> dict:
        row = self._keeping(keeps.restore)
        return {"name": row["name"], **await self._kept()}

    @staticmethod
    def _keeping(what: Any, *args: Any, **more: Any) -> dict:
        try:
            return what(*args, **more)
        except keeps.KeepError as exc:
            raise DeskError(str(exc)) from None

    @action("nearby_advice")
    async def nearby_advice(self, params: dict) -> dict:
        what = _text(params, "what", 80, "What are you looking for?")
        where = _text(params, "place", 200)
        # What the window shows: the pick has to come from there, with the hours as they are at this moment.
        shown = [" ".join(str(line).split())[:120] for line in (params.get("shown") or [])][:20]
        only = ("" if not shown else "\n\nThey are looking at this list right now. Recommend one to three places from it and no "
                "others; say so if a place's hours are not known: " + "; ".join(shown))
        if where:
            text = await self.agent.ask(
                self.uid, f"The user is looking for **{what}** in or near **{where}**, which is NOT where their phone "
                "is. Recommend the best options from the verified places list for that place, with clickable Google "
                "Maps links and one line on why each is worth it." + only, include_nearby_category=what, place=where)
        else:
            state = await self._need_fix()
            text = await self.agent.ask(
                self.uid, f"The user is looking for **{what}** near their current phone GPS location "
                f"({state.neighborhood}, {state.city}). Recommend the best options from the verified nearby places "
                "list, include walking distance in miles/minutes, clickable Google Maps links, and any "
                "American-specific payment/tipping/ordering tips." + only, include_nearby_category=what)
        return {"text": text, "at": time.time()}

    @action("map")
    async def map(self, params: dict) -> dict:
        days = _int(params, "days", 30, 1, 3650)
        since = time.time() - days * 86400
        history, stops, state = await asyncio.gather(
            self.storage.get_history_since(self.uid, since), self.storage.get_stops_since(self.uid, since),
            self._state())
        lines = await asyncio.to_thread(lambda: thin_trail(without_jumps(history)))
        return {"days": days, "lines": lines, "stops": await self.zones.fill([stop_dict(s) for s in stops]), "points": len(history),
                "miles": trail_miles(lines), "cities": visited(stops),
                "here": ([state.latitude, state.longitude] if self._has_fix(state) else None),
                "hotel": ([state.hotel_lat, state.hotel_lon] if state and state.hotel_lat else None)}

    @action("day_trail")
    async def day_trail(self, params: dict) -> dict:
        """Where the phone went on one day, midnight to midnight on the clock of that place."""
        try:
            start, end = day_span(_text(params, "date", 10), _text(params, "zone", 60))
        except ValueError:
            raise DeskError("I couldn't read that day.") from None
        history = [p for p in await self.storage.get_history_since(self.uid, start) if p["recorded_at"] < end]
        lines = await asyncio.to_thread(lambda: thin_trail(without_jumps(history)))
        return {"lines": lines, "miles": trail_miles(lines)}

    @action("lookback")
    async def lookback(self, params: dict) -> dict:
        days = _int(params, "days", 90, 7, 3650)
        since = time.time() - days * 86400
        history, stops, entries = await asyncio.gather(
            self.storage.get_history_since(self.uid, since), self.storage.get_stops_since(self.uid, since),
            self._latest_entries(500, days))
        return await asyncio.to_thread(lookback, history, stops, len(entries), days, time.time())

    # - trips -
    def _trip_row(self, t: Any, focus: Any) -> dict:
        now = self._trip_today(t)                          # the calendar there: at midnight the trip and this PC can be a day apart
        return {"id": t.id, "title": t.title(), "city": known(t.city), "country": known(t.country),
                "destination": t.destination, "lat": t.lat, "lon": t.lon, "start": t.start or "", "end": t.end or "",
                "dates": t.date_label(), "countdown": t.countdown(now), "status": t.status(now),
                "days_until": t.days_until(now), "focus": bool(focus is not None and focus.id == t.id),
                "interests": t.interests, "notes": t.notes, "planned": bool(t.itinerary.strip()),
                "can_undo": bool(t.previous_itinerary), "todo": t.todo, "bookings": bookings.shown(t.bookings), "ready": checklist.ready(t.todo)}

    def _need_trip(self, params: dict) -> Any:
        wanted = str(params.get("id") or "")
        found = next((t for t in trips.list_trips(self.uid) if t.id == wanted), None)
        if found is None:
            raise DeskError("That trip isn't saved any more.")
        return found

    @action("trips")
    async def trips(self, params: dict) -> dict:
        focus = trips.get_trip(self.uid)
        return {"trips": [self._trip_row(t, focus) for t in trips.list_trips(self.uid, include_past=True)]}

    @staticmethod
    def _plan_days(t: Any) -> list[dict]:
        return [{"date": d.isoformat(), "label": f"{d:%a %b} {d.day}", "text": text, **plan_parts(text)}
                for d, text in trips.itinerary_days(t)]

    @action("trip_been")
    async def trip_been(self, params: dict) -> dict:
        """Tick a stop of the plan, or take the tick away."""
        t = self._need_trip(params)
        day, name = trips.parse_date(_text(params, "date", 10)), _text(params, "name", 200, "Which place?")
        if day is None:
            raise DeskError("Which day of the plan?")
        trips.update_trip(self.uid, t.id, been={**t.been, today_plan.key(day, name): params.get("been") is not False})
        return {"id": t.id}

    # - the plan, changed by hand (5.5.0) -
    @action("trip_days")
    async def trip_days(self, params: dict) -> dict:
        """Every day of a trip with what is on it, to choose one from: the trip named, or the next one near a place."""
        if params.get("id"):
            t = self._need_trip(params)
        else:
            lat, lon = _point(params)
            near = [x for x in trips.list_trips(self.uid) if x.start_date and (x.lat or x.lon) and x.status(self._trip_today(x)) != "past"
                    and meters(lat, lon, x.lat, x.lon) / 1609.344 <= keeps.TRIP_MILES]
            if not near:
                raise DeskError("No coming trip with dates goes there. Save one under Trips first.")
            t = min(near, key=lambda x: x.start_date)
        if t.start_date is None:
            raise DeskError("Give the trip its dates first, then it has days to put things on.")
        planned = {d["date"]: d for d in self._plan_days(t)}
        end, days, day = t.end_date or max([t.start_date, *(d for d, _ in trips.itinerary_days(t))]), [], t.start_date
        while day <= end and len(days) < trips.MAX_TRIP_DAYS:
            row = planned.get(day.isoformat())
            days.append({"date": day.isoformat(), "label": f"{day:%a %b} {day.day}", "title": row["title"] if row else "",
                         "places": row["places"] if row else [], "past": day < self._trip_today(t)})
            day += timedelta(days=1)
        return {"id": t.id, "title": t.title(), "days": days}

    def _hand_change(self, t: Any, text: str, **more: Any) -> None:
        """Save a plan changed by hand, and remember the one before it for "Undo". The plan before the last rewrite is not touched."""
        before = t.itinerary
        if trips.update_trip(self.uid, t.id, itinerary=text, **more) is None:
            raise DeskError("That change could not be saved. Try again in a moment.")
        self._by_hand[t.id] = (before, text, {k: getattr(t, k) for k in more})

    def _edit_day(self, params: dict, key: str) -> date:
        day = trips.parse_date(_text(params, key, 10))
        if day is None:
            raise DeskError("Which day of the plan?")
        return day

    @action("trip_put")
    async def trip_put(self, params: dict) -> dict:
        """Put a place on a day of the plan. No model is asked."""
        t, day, when = self._need_trip(params), self._edit_day(params, "date"), str(params.get("when") or "")
        place = params.get("place") if isinstance(params.get("place"), dict) else {}
        name = _text(place, "name", 120, "Which place?")
        lat, lon = _point(place)
        planned = next((d for d in self._plan_days(t) if d["date"] == day.isoformat()), None)
        if planned and any(p["name"] == name for p in planned["places"]):
            raise DeskError(f"{name} is on that day already.")
        try:
            text = plan_edit.put(t, t.itinerary, day, when, plan_edit.pin(name, lat, lon), self._trip_today(t))
        except plan_edit.PlanError as exc:
            raise DeskError(str(exc)) from None
        row = trips.by_hand({"name": name, "lat": lat, "lon": lon, "category": str(place.get("category") or "")[:60], "address": str(place.get("address") or "")[:80]})
        self._hand_change(t, text, places=[row, *(p for p in t.places if p.get("name") != name)][:trips.MAX_PLACES])
        return {"id": t.id, "date": day.isoformat(), "said": f"{name} is on {day:%a %b} {day.day}, {when}"}

    @action("trip_move")
    async def trip_move(self, params: dict) -> dict:
        """Move a place of the plan to another day or time of day, with what was written about it."""
        t, day, to, when = self._need_trip(params), self._edit_day(params, "date"), self._edit_day(params, "to"), str(params.get("when") or "")
        name, now = _text(params, "name", 200, "Which place?"), self._trip_today(t)
        if to != day and any(p["name"] == name for d in self._plan_days(t) if d["date"] == to.isoformat() for p in d["places"]):
            raise DeskError(f"{name} is on that day already.")
        try:
            rest, words = plan_edit.cut(t, t.itinerary, day, name, now)
            text = plan_edit.put(t, rest, to, when, words, now)
        except plan_edit.PlanError as exc:
            raise DeskError(str(exc)) from None
        old, been = today_plan.key(day, name), dict(t.been)
        if old in been:
            been[today_plan.key(to, name)] = been.pop(old)
        self._hand_change(t, text, been=been)
        return {"id": t.id, "date": to.isoformat(), "said": f"{name} moved to {to:%a %b} {to.day}, {when}"}

    @action("trip_out")
    async def trip_out(self, params: dict) -> dict:
        """Take a place out of a day of the plan."""
        t, day, name = self._need_trip(params), self._edit_day(params, "date"), _text(params, "name", 200, "Which place?")
        try:
            text, _ = plan_edit.cut(t, t.itinerary, day, name, self._trip_today(t))
        except plan_edit.PlanError as exc:
            raise DeskError(str(exc)) from None
        self._hand_change(t, text)
        return {"id": t.id, "date": day.isoformat(), "said": f"{name} is out of the plan"}

    @action("trip_hand_undo")
    async def trip_hand_undo(self, params: dict) -> dict:
        """Take back the last change made by hand, as long as nothing else has changed the plan since."""
        t = self._need_trip(params)
        before, after, more = self._by_hand.get(t.id) or ("", None, {})
        if t.itinerary != after:
            raise DeskError("The plan has changed since then.")
        trips.update_trip(self.uid, t.id, itinerary=before, **more)
        self._by_hand.pop(t.id, None)
        return {"id": t.id}

    @action("trip_story")
    async def trip_story(self, params: dict) -> dict:
        """How a trip went so far, or went: counted and quoted from what is saved, no model asked."""
        t = self._need_trip(params)
        today = self._trip_today(t)
        if t.start_date is None or t.start_date > today:
            raise DeskError("This trip hasn't started yet.")
        zone = (await self.zones.fill([{"lat": t.lat, "lon": t.lon}]))[0]["zone"]
        since = day_span(t.start_date.isoformat(), zone)[0]
        history, stops, entries = await asyncio.gather(self.storage.get_history_since(self.uid, since), self.storage.get_stops_since(self.uid, since),
                                                       self.storage.get_journal_entries(self.uid, since_ts=since, limit=2000))
        told = await asyncio.to_thread(story.tell, t, zone, self._plan_days(t), history, stops, entries, today)
        return {**told, "title": t.title(), "dates": t.date_label()}

    @action("booking_read")
    async def booking_read(self, params: dict) -> dict:
        """Read a pasted confirmation. The result is shown for checking; `booking_save` keeps it."""
        t = self._need_trip(params)
        text = str(params.get("text") or "").strip()
        if len(text) < 12:
            raise DeskError("Paste the whole text of the confirmation.")
        found = await self.agent.read_booking(text[:bookings.LONGEST], t)
        if not found:
            raise DeskError("I found no booking in that text. You can fill it in by hand.")
        return {"bookings": bookings.shown(found)}

    @action("booking_save")
    async def booking_save(self, params: dict) -> dict:
        t = self._need_trip(params)
        rows, row = bookings.save(t.bookings, params.get("booking") if isinstance(params.get("booking"), dict) else {})
        trips.update_trip(self.uid, t.id, bookings=rows)
        return {"bookings": bookings.shown(rows), "id": row["id"]}

    @action("booking_remove")
    async def booking_remove(self, params: dict) -> dict:
        t = self._need_trip(params)
        rows = bookings.drop(t.bookings, str(params.get("booking") or ""))
        trips.update_trip(self.uid, t.id, bookings=rows)
        return {"bookings": bookings.shown(rows)}

    # What the trip costs. Amounts are read on this PC; only the day's exchange rate comes from outside.
    def _trip_today(self, t: Any) -> date:
        return today_plan.local_date(self.zones.known.get(spot({"lat": t.lat, "lon": t.lon}), ""))

    def _spent(self, t: Any) -> dict:
        return spending.shown(t.spent, t.budget, t.start_date, t.end_date, self._trip_today(t))

    async def _keep_spent(self, t: Any, raw: dict) -> dict:
        rate = await self.weather.get_usd_exchange_rate(str(raw.get("currency") or "")[:3])
        t = self._need_trip({"id": t.id})                  # read again: something may have been added meanwhile
        rows, row = spending.save(t.spent, raw, rate, self._trip_today(t).isoformat())
        return {**self._spent(trips.update_trip(self.uid, t.id, spent=rows)), "id": row["id"], "added": row}

    @action("spent_add")
    async def spent_add(self, params: dict) -> dict:
        """One line, as typed: "12.50 lunch"."""
        t = self._need_trip(params)
        local = (await self._country(t.country_code)).get("currency_code") if t.country_code else ""
        return await self._keep_spent(t, spending.read(_text(params, "text", 200, "Write what it cost, like: 12.50 lunch"), local or "USD"))

    @action("spent_save")
    async def spent_save(self, params: dict) -> dict:
        return await self._keep_spent(self._need_trip(params), params.get("cost") if isinstance(params.get("cost"), dict) else {})

    @action("spent_remove")
    async def spent_remove(self, params: dict) -> dict:
        t = self._need_trip(params)
        return self._spent(trips.update_trip(self.uid, t.id, spent=spending.drop(t.spent, str(params.get("cost") or ""))))

    @action("spent_budget")
    async def spent_budget(self, params: dict) -> dict:
        t = self._need_trip(params)
        return self._spent(trips.update_trip(self.uid, t.id, budget=spending.limit(params.get("budget"))))

    @action("spent_table")
    async def spent_table(self, params: dict) -> dict:
        t = self._need_trip(params)
        if not t.spent:
            raise DeskError("Nothing is written down yet.")
        return {"name": f"{t.id}-costs.csv", "text": spending.table(t.spent)}

    @action("trip_calendar")
    async def trip_calendar(self, params: dict) -> dict:
        """The trip as a file any calendar can open."""
        t = self._need_trip(params)
        if not t.start:
            raise DeskError("Give the trip its dates first. A calendar needs to know when.")
        return {"name": f"{t.id}.ics", "text": today_plan.calendar_file(t, t.title(), self._plan_days(t))}

    @action("trip")
    async def trip(self, params: dict) -> dict:
        t = self._need_trip(params)
        row = self._trip_row(t, trips.get_trip(self.uid))
        try:
            row["days"] = self._plan_days(t)
        except Exception:
            logger.warning("Desk: the day-by-day plan could not be cut into days")
            row["days"] = []
        row["itinerary"] = t.itinerary
        row["spent"] = self._spent(t)
        first, last = (row["days"][0]["text"], row["days"][-1]["text"]) if row["days"] else ("", "")
        row["before"] = t.itinerary.split(first, 1)[0].strip() if first else ""
        row["after"] = t.itinerary.split(last, 1)[-1].strip() if last else ""
        row["places"] = [{"name": str(p.get("name") or ""), "lat": p.get("lat") or p.get("latitude") or 0.0,
                          "lon": p.get("lon") or p.get("longitude") or 0.0, "maps": p.get("maps_url") or ""}
                         for p in t.places]
        row["kept"] = keeps.near(t.lat, t.lon, keeps.TRIP_MILES) if t.lat or t.lon else []
        row["money"] = await self._country(t.country_code) if t.country_code else {}
        s, e = t.start_date, t.end_date
        row["forecast"] = None
        if s and (t.lat or t.lon):
            row["forecast"] = await self.weather.get_daily_forecast(t.lat, t.lon, s, e or s)
        return row

    @action("trip_usual")
    async def trip_usual(self, params: dict) -> dict:
        """What the trip's dates were like in past years; {} when the forecast covers it or nobody knows."""
        t = self._need_trip(params)
        s = t.start_date
        if not s or not (t.lat or t.lon) or (s - date.today()).days <= 15:
            return {}
        return await self.weather.get_usual_weather(t.lat, t.lon, s, t.end_date) or {}

    @staticmethod
    def _dates(params: dict) -> tuple[Optional[date], Optional[date]]:
        first, last = _text(params, "start", 40), _text(params, "end", 40)
        s, e = trips.parse_date(first) if first else None, trips.parse_date(last) if last else None
        if (first and s is None) or (last and e is None):
            raise DeskError("I couldn't read those dates. Pick them from the calendar, or type them like 3/14.")
        if e and not s:
            raise DeskError("A trip with a last day needs a first day too.")
        if s and e and (e < s or (e - s).days >= trips.MAX_TRIP_DAYS):
            raise DeskError(f"The trip has to end after it starts and last at most {trips.MAX_TRIP_DAYS} days.")
        return s, e

    @action("trip_add")
    async def trip_add(self, params: dict) -> dict:
        where = _text(params, "destination", 120, "Where is the trip going?")
        s, e = self._dates(params)
        planner = self.agent.trips
        planner.last_saved.pop(self.uid, None)
        text = await planner.plan(self.uid, where, s, e, _text(params, "interests", 300) or None,
                                  f"Save a trip to {where}.", build=False)
        saved = planner.last_saved.get(self.uid)
        if not saved:
            raise DeskError(text.replace("*", "").replace("❌", "").strip())
        note = _text(params, "note", 300)
        if note:
            trips.add_note(self.uid, saved, note)
        return {"id": saved}

    @action("trip_edit")
    async def trip_edit(self, params: dict) -> dict:
        t = self._need_trip(params)
        changes: dict[str, Any] = {}
        where = _text(params, "destination", 120)
        if where and where.lower() not in (t.destination.lower(), t.city.lower(), t.title().lower()):
            geo = await self.location.geocode(where)
            if geo is None:
                raise DeskError(f"I couldn't find “{where}” on the map. Nothing was changed.")
            changes.update(destination=where, city=geo.city, country=geo.country, country_code=geo.country_code,
                           lat=geo.latitude, lon=geo.longitude, searched=[], places=[])
        if "start" in params or "end" in params:
            s, e = self._dates(params)
            new = (s.isoformat() if s else None, e.isoformat() if e else None)
            if new != (t.start, t.end):
                changes.update(start=new[0], end=new[1])
        if "interests" in params:
            changes["interests"] = _text(params, "interests", 300)
        if not changes:
            return {"id": t.id, "stale_plan": False}
        if trips.update_trip(self.uid, t.id, select=True, **changes) is None:
            raise DeskError("That change could not be saved. Try again in a moment.")
        return {"id": t.id, "stale_plan": bool(t.itinerary and ({"start", "end", "city"} & set(changes)))}

    @action("trip_plan")
    async def trip_plan(self, params: dict) -> dict:
        """Write the day-by-day plan, or change it. Takes about a minute."""
        t = self._need_trip(params)
        request = _text(params, "request", 500)
        before = t.itinerary
        text = await self.agent.trips.plan(self.uid, None, None, None, None,
                                           request or f"Plan my trip to {t.destination}.",
                                           revise=bool(request and t.itinerary), trip_id=t.id)
        now = trips.find_trip(self.uid, t.id)
        changed = bool(now and now.itinerary and now.itinerary != before)
        same = bool(now and now.itinerary and now.itinerary.strip() in text)           # written, and word for word what it was
        return {"id": t.id, "changed": changed, "message": "" if changed else "The new plan came out the same. Say what should be different." if same else text}

    @action("trip_thread")
    async def trip_thread(self, params: dict) -> dict:
        """Keep a copy of the plan in its own Discord thread, like `/itinerary save`."""
        t = self._need_trip(params)
        if not t.itinerary.strip():
            raise DeskError("There is no plan to save yet.")
        if self.bot is None or self.bot.home_channel is None:
            raise DeskError("NineS isn't connected to Discord right now.")
        try:
            title, url = await self.bot.save_plan_thread(self.uid, t)
        except Exception as exc:
            logger.warning("Desk: the plan could not be saved to a thread (%s)", type(exc).__name__)
            raise DeskError("Discord didn't let NineS make a thread. It needs the Create Public Threads permission in #nines.")
        return {"title": title, "url": url}

    @action("trip_undo")
    async def trip_undo(self, params: dict) -> dict:
        t = self._need_trip(params)
        if trips.restore_itinerary(self.uid, t.id) is None:
            raise DeskError("There is no earlier plan to go back to.")
        return {"id": t.id}

    @action("trip_note")
    async def trip_note(self, params: dict) -> dict:
        t = self._need_trip(params)
        if trips.add_note(self.uid, t.id, _text(params, "text", 300, "The note is empty.")) is None:
            raise DeskError("That note could not be saved.")
        return {"id": t.id}

    @action("trip_note_remove")
    async def trip_note_remove(self, params: dict) -> dict:
        t = self._need_trip(params)
        text = str(params.get("text") or "")
        if text not in t.notes:
            raise DeskError("That note is already gone.")
        notes = list(t.notes)
        notes.remove(text)
        trips.update_trip(self.uid, t.id, notes=notes)
        return {"id": t.id}

    @action("trip_todo")
    async def trip_todo(self, params: dict) -> dict:
        """The "get ready" list: "start" it, or "add", "tick", "untick" and "remove" one thing on it."""
        t = self._need_trip(params)
        what = _text(params, "do", 10)
        if what == "start":
            items = t.todo or checklist.starter(t.country_code)
        else:
            items = checklist.change(t.todo, what, _text(params, "text", checklist.MAX_CHARS, "What should go on the list?"),
                                     _int(params, "by", 1, 0, 365))
            if items is None:
                raise DeskError("That is already on the list." if what == "add" and len(t.todo) < checklist.MAX_ITEMS
                                else "The list is full." if what == "add" else "That is no longer on the list.")
        trips.update_trip(self.uid, t.id, todo=items)
        return {"todo": items, "ready": checklist.ready(items)}

    @action("trip_use")
    async def trip_use(self, params: dict) -> dict:
        t = self._need_trip(params)
        trips.select_trip(self.uid, t.id)
        return {"id": t.id}

    @action("trip_remove")
    async def trip_remove(self, params: dict) -> dict:
        t = self._need_trip(params)
        trips.remove_trip(self.uid, t.id)
        return {"title": t.title()}

    @action("trip_restore")
    async def trip_restore(self, params: dict) -> dict:
        back = trips.restore_trip(self.uid)
        if back is None:
            raise DeskError("There is no removed trip to bring back.")
        return {"id": back.id, "title": back.title()}

    # - journal -
    @action("journal")
    async def journal(self, params: dict) -> dict:
        days = _int(params, "days", 90, 1, 3650)
        stops = await self.storage.get_stops_since(self.uid, time.time() - days * 86400)
        return {"entries": await self._latest_entries(500, days), "stops": await self.zones.fill([stop_dict(s) for s in stops][::-1]),
                "days": days}

    # - the phone's pictures (3.6.0) -
    def _photos(self) -> Any:
        photos = getattr(self.updates, "photos", None)
        if photos is None:
            raise DeskError("Phone photos are switched off. They need a Mac at home whose Photos app has your pictures.")
        return photos

    @action("photos")
    async def photos(self, params: dict) -> dict:
        photos = self._photos()
        until = float(params.get("before") or 0) or time.time() + 86400

        async def trail(since: float) -> list[dict]:
            return await self.storage.get_history_since(self.uid, since)
        try:
            moments, more = await photos.page(until, trail)
        except Exception as exc:
            logger.info("Photos for the desktop: %s", type(exc).__name__)
            raise DeskError(why_not(exc)) from None
        return {"moments": [{"place": m.place, "start": m.start, "end": m.end, "photos": m.photos, "videos": m.videos,
                             "caption": m.caption, "best": m.best().uuid,
                             "shots": [{"id": s.uuid, "at": s.ts, "video": s.video, "seconds": round(s.seconds),
                                        "lat": s.lat, "lon": s.lon} for s in m.shots]} for m in moments], "more": more}

    @action("thumbs")
    async def thumbs(self, params: dict) -> dict:
        ids = [str(i) for i in (params.get("ids") or [])][:40]
        try:
            found = await self._photos().thumbs(ids)
        except DeskError:
            raise
        except Exception as exc:
            raise DeskError(why_not(exc)) from None
        return {"pictures": {i: base64.b64encode(b).decode() for i, b in found.items()}}

    @action("photo")
    async def photo(self, params: dict) -> dict:
        photos = self._photos()
        shot = photos.known.get(str(params.get("id") or ""))
        if shot is None:
            raise DeskError("That photo isn't in the list anymore.")
        picture = await photos.preview(shot)
        if not picture:
            raise DeskError("The Mac has no preview of this one yet.")
        return {"picture": base64.b64encode(picture).decode()}

    @action("journal_add")
    async def journal_add(self, params: dict) -> dict:
        note = _long_text(params, "note", 4000, "Write something first.")
        rating = _int(params, "rating", 0, 0, 5) or None
        extra: dict[str, Any] = {}
        where, when = _text(params, "place", 200), _text(params, "when", 40)
        focus = None
        if stop := _int(params, "stop", 0, 0, 2**53):      # 5.1.0: "write about this stop": its place and its hour, nothing to look up
            s = next((s for s in await self.storage.get_stops_since(self.uid, 0) if s.id == stop), None)
            if s is None:
                raise DeskError("That stop is not on record any more.")
            label = place_label(s.neighborhood, s.city, s.country)
            extra = {"when": max(s.arrived_at + 1, _int(params, "at", 0, 0, int(time.time()))), "place": PlaceFocus(query=label, label=label, lat=s.latitude, lon=s.longitude, scope="spot", radius_m=500, neighborhood=known(s.neighborhood),
                                                                  city=known(s.city), country=known(s.country), country_code=s.country_code or "")}
            where = when = ""
        if where:
            focus = extra["place"] = await self._find(where)
        if when:
            day = trips.parse_date(when)
            if day is None or day > date.today():
                raise DeskError("I couldn't read that day, or it lies in the future.")
            if day != date.today():
                extra["when"] = await self._noon(day, focus)
        entry = await self.agent.log_user_moment(user_id=self.uid, note=note, rating=rating, entry_type="note", wait=False, **extra)
        return (await self.zones.fill([entry_dict(entry)], wait=1.0))[0]

    @action("journal_edit")
    async def journal_edit(self, params: dict) -> dict:
        note = _long_text(params, "note", 20000, "Write something first.")
        if not await self.storage.change_journal_entry(self.uid, _int(params, "id", 0, 0, 2**53), note, _int(params, "rating", 0, 0, 5) or None):
            raise DeskError("That entry is not in the journal any more.")
        return {"ok": True}

    @action("journal_remove")
    async def journal_remove(self, params: dict) -> dict:
        if not await self.storage.move_journal_entry(self.uid, _int(params, "id", 0, 0, 2**53)):
            raise DeskError("That entry is not in the journal any more.")
        return {"ok": True}

    @action("journal_restore")
    async def journal_restore(self, params: dict) -> dict:
        if not await self.storage.move_journal_entry(self.uid, _int(params, "id", 0, 0, 2**53), back=True):
            raise DeskError("There is nothing to put back.")
        return {"ok": True}

    async def _noon(self, day: date, focus: Any) -> float:
        """Noon there, never later than now, so a note for a day shows up on that day."""
        from zoneinfo import ZoneInfo
        spot = (focus.lat, focus.lon) if focus is not None else await self.agent._phone_position(self.uid)
        zone = None
        if spot:
            try:
                snap = await self.weather.get_local_weather(spot[0], spot[1])
                zone = ZoneInfo(snap.timezone) if snap and snap.timezone else None
            except Exception:
                zone = None
        return min(datetime(day.year, day.month, day.day, 12, tzinfo=zone).timestamp(), time.time())

    async def _clock(self, lat: float, lon: float) -> Optional[datetime]:
        """The time of day there (the weather service knows the time zone), or None."""
        from zoneinfo import ZoneInfo
        try:
            snap = await asyncio.wait_for(self.weather.get_local_weather(lat, lon), 4)
            return datetime.now(ZoneInfo(snap.timezone)) if snap and snap.timezone else None
        except Exception:
            return None

    @action("digest")
    async def digest(self, params: dict) -> dict:
        if self.updates is None:
            raise DeskError("Digests need an AI model, and none is set up.")
        where = _text(params, "place", 200)
        if where:
            days = _int(params, "days", 0, 0, 14) or None
            return {"text": await self.updates.place_digest(self.uid, await self._find(where), days=days)}
        days = _int(params, "days", 1, 1, 14)
        now = time.time()
        text = await self.updates.build_digest(self.uid, now - days * 86400, now, kind="day" if days == 1 else "trip")
        if not text:
            raise DeskError("Nothing to write about: no stops, notes or movement in that time.")
        return {"text": text}

    @action("story")
    async def story(self, params: dict) -> dict:
        return {"text": await self.agent.generate_journal_story(self.uid, days=_int(params, "days", 7, 1, 90))}

    @action("recap")
    async def recap(self, params: dict) -> dict:
        return {"text": await self.agent.generate_trip_journal_recap(self.uid, hours=_int(params, "hours", 18, 1, 168))}

    @action("export")
    async def export(self, params: dict) -> dict:
        md, html, stem = await self.agent.export_travel_journal_files(self.uid, days=_int(params, "days", 30, 1, 3650))
        return {"files": [{"name": f"{stem}.html", "text": html}, {"name": f"{stem}.md", "text": md}]}

    # - the traveler's toolkit -
    @action("rates")
    async def rates(self, params: dict) -> dict:
        """How the rate of a pair moved in three months, with one plain sentence. No points: not published."""
        source, target = _text(params, "from", 3).upper(), _text(params, "to", 3).upper()
        points = await self.weather.get_rate_history(source, target) or []
        text = ""
        if points:
            change = (points[-1][1] / points[0][1] - 1) * 100
            text = (f"1 {source} buys about as much {target} as three months ago." if abs(change) < 1 else
                    f"1 {source} buys {abs(change):.0f}% {'more' if change > 0 else 'less'} {target} than three months ago.")
        return {"from": source, "to": target, "points": points, "text": text}

    @action("convert")
    async def convert(self, params: dict) -> dict:
        state = await self._state()
        ctx = await self._country(state.country_code if state and state.country_code else "US")
        source = (_text(params, "from", 3) or ctx.get("currency_code") or "USD").upper()
        target = (_text(params, "to", 3) or "USD").upper()
        try:
            amount = float(params.get("amount") or 0)
        except (TypeError, ValueError):
            raise DeskError("Type a number to convert.") from None
        try:
            res = await self.weather.convert_amount(amount, source, target)
        except ValueError:
            raise DeskError(f"I couldn't get today's rate for {source} and {target}. Check the three-letter codes.") \
                from None
        return {"amount": amount, "from": source, "to": target, "result": res["converted_amount"],
                "rate": res["effective_rate"], "tipping": ctx.get("tipping_norm", ""),
                "payment": ctx.get("payment_norm", "")}

    @action("phrases")
    async def phrases(self, params: dict) -> dict:
        """The phrasebook, and the countries the traveler may need one for: where they are, then their coming trips."""
        state, places = await self._state(), []
        if state is not None and state.country_code and known(state.country):
            places.append({"country": known(state.country), "code": state.country_code.upper(), "why": "where you are"})
        for t in trips.list_trips(self.uid):
            if t.country_code and t.country and (trips.parse_date(t.end or t.start or "") or date.today()) >= date.today():
                places.append({"country": t.country, "code": t.country_code.upper(), "why": "your trip"})
        book = await asyncio.to_thread(phrases.book)
        places += [{"country": p["country"], "code": p["code"], "why": "in your book"} for p in book]
        seen: dict[str, dict] = {}
        for p in places:
            if p["code"] not in phrases.ENGLISH:
                seen.setdefault(p["code"], p)
        return {"places": list(seen.values()), "phrases": book, "essentials": len(phrases.ESSENTIALS)}

    async def _write_phrases(self, sentences: list[str], params: dict) -> list[dict]:
        country, code = _text(params, "country", 80, "Which country is it for?"), _text(params, "code", 2).upper()
        if not code:
            focus = await self._find(country)
            country, code = known(focus.country) or country, (focus.country_code or "").upper()
        if not code or code in phrases.ENGLISH:
            raise DeskError("English will do there." if code else "I couldn't tell which country that is.")
        language, rows = await self.agent.write_phrases(sentences, country)
        if not rows:
            raise DeskError("That came back garbled. Try once more.")
        lang = resolve_tts_lang(code)
        rows = await asyncio.to_thread(phrases.add, rows, country, code, language, "" if lang == "en" else lang)

        async def sounds() -> None:                       # after the words, one at a time
            for row in rows:
                await self._sound_of(row)
        if len(rows) == 1:
            await sounds()
        else:
            self._sounds = asyncio.create_task(sounds())
        return rows

    async def _sound_of(self, row: dict) -> Optional[bytes]:
        mp3 = await asyncio.to_thread(phrases.sound, row["id"])
        if mp3 is None and row.get("lang"):
            mp3 = await synthesize_pronunciation_mp3(row["local"], lang=row["lang"])
            if mp3:
                await asyncio.to_thread(phrases.keep_sound, row["id"], mp3)
        return mp3

    @action("phrase")
    async def phrase(self, params: dict) -> dict:
        said = _text(params, "text", 200, "What do you need to say?")
        code = _text(params, "code", 2)
        old = await asyncio.to_thread(phrases.known, said, code) if code and not params.get("again") else None
        return {"phrase": old or (await self._write_phrases([said], params))[0]}

    @action("phrase_essentials")
    async def phrase_essentials(self, params: dict) -> dict:
        code = _text(params, "code", 2)
        missing = [s for s in phrases.ESSENTIALS if not (code and phrases.known(s, code))]
        return {"added": len(await self._write_phrases(missing, params)) if missing else 0}

    @action("phrase_sound")
    async def phrase_sound(self, params: dict) -> dict:
        which = _text(params, "id", 12)
        row = next((p for p in await asyncio.to_thread(phrases.book) if p["id"] == which), None)
        mp3 = await self._sound_of(row) if row else None
        if not mp3:
            raise DeskError("There is no sound for this one. Show it instead." if row else "That phrase isn't in the book any more.")
        return {"audio": base64.b64encode(mp3).decode("ascii")}

    @action("phrase_drop")
    async def phrase_drop(self, params: dict) -> dict:
        return {"phrase": await asyncio.to_thread(phrases.drop, _text(params, "id", 12))}

    @action("phrase_restore")
    async def phrase_restore(self, params: dict) -> dict:
        return {"phrase": await asyncio.to_thread(phrases.restore)}

    @action("emergency")
    async def emergency(self, params: dict) -> dict:
        """What can be known at once (numbers, hospitals, pharmacies), with no AI in the way."""
        state = await self._need_fix()

        async def look(kind: str) -> list[dict]:
            try:
                rows = await self.location.find_nearby_places(state.latitude, state.longitude, category=kind,
                                                              radius_m=16000 if kind == "hospital" else 5000, limit=20)
                clock = await self._clock(state.latitude, state.longitude) if any(p.hours for p in rows) else None
                return [nearby_dict(p, clock) for p in in_need(rows, kind)]
            except Exception:
                return []
        ctx, hospitals, pharmacies = await asyncio.gather(self._country(state.country_code), look("hospital"),
                                                          look("pharmacy"))
        return {"number": ctx.get("emergency_number", ""), "country": known(state.country),
                "place": place_label(state.neighborhood, state.city, state.country),
                "address": state.formatted_address or "", "hospitals": hospitals, "pharmacies": pharmacies}

    @action("emergency_advice")
    async def emergency_advice(self, params: dict) -> dict:
        text = await self.agent.ask(
            self.uid, "URGENT SAFETY & MEDICAL BRIEFING: Provide the user's immediate local emergency numbers "
            "(police/ambulance vs US 911), the closest verified hospitals/clinics/pharmacies from the nearby list with "
            "Google Maps links, and how an American citizen can contact the nearest US Embassy/Consulate."
            + look_up("nearest US embassy consulate emergency phone American citizens"),
            include_nearby_category=["hospital", "pharmacy"], use_web_search=True, remember=False)
        return {"text": text}

    @action("hotel")
    async def hotel(self, params: dict) -> dict:
        if params.get("booking"):
            return await self._booked_hotel(params)
        card = await self.agent.make_hotel_card(self.uid, _text(params, "place", 200, "Type the hotel's name and city, "
                                                                "or its address."))
        if card is None:
            raise DeskError("I couldn't find an exact address for that. Try the hotel's name and city, or the full "
                            "street address.")
        return card

    async def _booked_hotel(self, params: dict) -> dict:
        """The card for a stay that is already in a trip. The address in the booking decides; only a booking without one is looked up by its name,
        and then close to the trip: a hotel of the same name one town over is the wrong door."""
        t = self._need_trip(params)
        stay = next((b for b in t.bookings if b["id"] == str(params["booking"]) and b["kind"] == "stay"), None)
        if stay is None:
            raise DeskError("That booking isn't in the trip any more.")
        town, at = known(t.city) or t.destination, (t.lat, t.lon) if t.lat or t.lon else None
        if stay["place"]:
            tries = [(stay["place"], 80.0), (f"{stay['place']}, {town}", 80.0)] if town.lower() in stay["place"].lower() else [(f"{stay['place']}, {town}", 80.0)]
        else:
            tries = [(f"{stay['title']}, {town}", 12.0)]
        for query, km in tries:
            card = await self.agent.make_hotel_card(self.uid, query[:200], stay["title"], at, km)
            if card is None:
                continue
            if stay["place"] and card["name"] != stay["title"]:      # found by its street: that belongs into the address, and the hotel on top
                street = "" if card["name"].casefold() in card["address"].casefold() else card["name"] + ", "
                card = {**card, "name": stay["title"], "address": street + card["address"]}
            return {**card, "booked": stay["place"]}
        raise DeskError(f"The map doesn't know the address of {stay['title']}. Type it here, as it stands in your booking.")

    @action("hotel_tips")
    async def hotel_tips(self, params: dict) -> dict:
        card = {k: _text(params, k, 300) for k in ("name", "address", "city", "country")}
        if not card["name"]:
            raise DeskError("Make the card first.")
        return {"text": await self.agent.hotel_tips(self.uid, card)}

    @action("prep")
    async def prep(self, params: dict) -> dict:
        where = _text(params, "destination", 120, "Where are you going?")
        when, notes = _text(params, "date", 40) or None, _text(params, "notes", 300) or None
        await self.storage.set_trip_details(self.uid, where, when, notes)
        return {"text": await self.agent.generate_pre_trip_briefing(self.uid, where, when, notes)}

    @action("offline")
    async def offline(self, params: dict) -> dict:
        await self._need_fix()
        html, name = await self.agent.generate_offline_pack_html(self.uid)
        return {"files": [{"name": name, "text": html}]}

    # - how NineS works -
    @action("health")
    async def health(self, params: dict) -> dict:
        extra = []
        if self.bot is not None:
            extra = self.bot.oracle_lines()
        s = metrics.summary(7)
        return {"check": await self._check(), "extra": extra, "numbers": s, "lines": metrics.lines(s),
                "version": self.version, "up": time.time() - self.started_at,
                "can_restart": self.restart is not None}

    @action("whatsnew")
    async def whatsnew(self, params: dict) -> dict:
        from services import whatsnew
        rows = whatsnew.recent(self.notes, self.version, count=40)
        return {"version": self.version,
                "notes": [{"version": v, "headline": whatsnew.headline(self.notes[v]),
                           "text": "\n".join(self.notes[v].strip().splitlines()[1:]).strip()} for v in rows]}

    def _defaults(self) -> dict:
        cfg = self.cfg
        return {"search_radius_miles": 0.75, "result_count": 6,
                "briefing_distance_miles": round(cfg.proactive_distance_meters / 1609.34, 2),
                "briefing_dwell_minutes": cfg.dwell_minutes, "briefing_cooldown_minutes": cfg.proactive_cooldown_minutes,
                "briefing_repeat_hours": 20, "chat_model": cfg.claude_model, "long_model": cfg.claude_long_model,
                "event_web_search": True, "self_tuning": True, "proactive_updates": True, "auto_proposals": True,
                "trip_reminders": True, "place_lookup": True,
                "phone_quiet_hours": live_config.PHONE_QUIET_HOURS_DEFAULT}

    @action("settings")
    async def settings(self, params: dict) -> dict:
        saved, defaults = live_config.all_settings(), self._defaults()
        state = await self._state()
        rows = []
        for title, keys in live_config.sections():
            for key in keys:
                s = live_config.SETTINGS[key]
                value = saved.get(key, defaults.get(key))
                short = next((k for k, v in live_config.MODEL_CHOICES.items() if v == value), str(value))
                rows.append({"section": title.split(" ", 1)[-1], "key": key, "label": s.label, "kind": s.kind,
                             "help": s.help.replace(" (on/off)", ""), "lo": s.lo, "hi": s.hi,
                             "value": short if s.kind == "model" else value, "changed": key in saved,
                             "shown": live_config.describe(key, value)})
        client = self.agent._client
        return {"settings": rows, "models": list(live_config.MODEL_CHOICES), "writer": getattr(client, "name", ""),
                "proactive": bool(state is None or state.proactive_enabled)}

    @action("setting_set")
    async def setting_set(self, params: dict) -> dict:
        key = str(params.get("key") or "")
        value = params.get("value")
        try:
            parsed = live_config.parse_value(key, ("on" if value else "off") if isinstance(value, bool) else str(value))
        except ValueError as exc:
            raise DeskError(str(exc).replace("`", "")) from None
        live_config.set_setting(key, parsed)
        return {"key": key, "shown": live_config.describe(key, parsed)}

    @action("setting_reset")
    async def setting_reset(self, params: dict) -> dict:
        key = str(params.get("key") or "")
        if key and key not in live_config.SETTINGS:
            raise DeskError("There is no such setting.")
        live_config.reset_setting(key or None)
        return {}

    @action("proactive")
    async def proactive(self, params: dict) -> dict:
        await self.storage.set_proactive_enabled(self.uid, bool(params.get("on")))
        return {"on": bool(params.get("on"))}

    @action("learned")
    async def learned(self, params: dict) -> dict:
        prof = await self.storage.get_strategy_profile(self.uid)
        rules, words = live_config.load_rules(), live_config.load_keywords()
        return {"likes": prof.learned_preferences, "manner": prof.communication_rules,
                "walk_miles": prof.preferred_walk_miles, "reflection": prof.reflection_summary or "",
                "rules": [{"id": r["id"], "text": r["text"], "reason": r.get("reason") or ""} for r in rules["rules"]],
                "blocked_rules": len(rules["rejected"]),
                "words": [{"word": w, "label": (resolve_key(k).label if resolve_key(k) else k),
                           "learned": w in words["learned"]} for w, k in sorted(words["added"].items())],
                "off": sorted(words["removed"]), "blocked_words": sorted(words["blocked"])}

    @action("reflect")
    async def reflect(self, params: dict) -> dict:
        await self.agent.evolve_strategy(self.uid)
        return {"words": self.agent.last_learned_keywords.get(self.uid) or [],
                "rules": self.agent.last_learned_rules.get(self.uid) or []}

    @action("learned_reset")
    async def learned_reset(self, params: dict) -> dict:
        what = params.get("what")
        if what == "profile":
            await self.storage.reset_strategy_profile(self.uid)
        elif what == "rules":
            live_config.reset_rules()
        elif what == "words":
            live_config.save_keywords({"added": {}, "removed": [], "learned": [], "blocked": []})
        else:
            raise DeskError("There is nothing by that name to reset.")
        return {}

    @action("rule_remove")
    async def rule_remove(self, params: dict) -> dict:
        if live_config.remove_rule(str(params.get("id") or "")) is None:
            raise DeskError("That rule is already gone.")
        return {}

    @action("word_add")
    async def word_add(self, params: dict) -> dict:
        word = _text(params, "word", 60, "Type a word first.").lower()
        if len(word) > 40:
            raise DeskError("Use a word or short phrase (up to 40 letters).")
        key = _text(params, "category", 60)
        if key and resolve_key(key) is None:
            raise DeskError("I don't know that kind of place.")
        data = live_config.load_keywords()
        data["added"][word] = resolve_key(key).key if key else f"custom:{word}"
        if word in data["removed"]:
            data["removed"].remove(word)
        live_config.save_keywords(data)
        return {"word": word}

    @action("word_remove")
    async def word_remove(self, params: dict) -> dict:
        word = _text(params, "word", 60, "Type a word first.").lower()
        data = live_config.load_keywords()
        if word in data["added"]:
            del data["added"][word]
            if word in data["learned"]:
                data["learned"].remove(word)
                data["blocked"].append(word)
        elif any(word in c.words for c in CATEGORIES):
            if word not in data["removed"]:
                data["removed"].append(word)
        else:
            raise DeskError(f"“{word}” isn't one of my words.")
        live_config.save_keywords(data)
        return {"word": word}

    @action("word_test")
    async def word_test(self, params: dict) -> dict:
        sentence = _text(params, "text", 300, "Type a sentence to try.")
        found, filters = match_category(sentence), parse_filters(sentence)
        return {"label": found.label if found else "", "filters": filters.describe() if filters.any() else ""}

    @action("propose")
    async def propose(self, params: dict) -> dict:
        if self.proposals is None:
            raise DeskError("Proposals need an AI model, and none is set up.")
        result = await self.proposals.write(focus=_text(params, "focus", 200))
        if not result:
            raise DeskError("I couldn't draft a proposal just now. The log says why.")
        return {"file": result[0].name, "text": result[1]}

    @action("meeting")
    async def meeting(self, params: dict) -> dict:
        from services import meeting as meeting_room
        what = str(params.get("show") or "status")
        if what not in ("status", "plans", "memory"):
            what = "status"
        folder = getattr(getattr(self.bot, "meeting", None), "folder", None)
        return {"text": await asyncio.to_thread(meeting_room.overview, folder, what)}

    @action("phone")
    async def phone(self, params: dict) -> dict:
        """How to connect the phone. The address holds the private key of the phone link, so the desktop shows it
        only after a click and never keeps it."""
        base = self.cfg.public_tracker_url
        tail = f"?user_id={self.uid}&token={self.cfg.tracker_secret_token}"
        point = await self.storage.last_point_info(self.uid)
        return {"page": f"{base}/tracker{tail}", "app": f"{base}/app{tail}", "status": f"{base}/status{tail}",
                "owntracks": f"{base}/api/location{tail}", "https": base.startswith("https://"),
                "last": point}

    @action("restart")
    async def do_restart(self, params: dict) -> dict:
        if self.restart is None:
            raise DeskError("NineS was started by hand, so restarting it from here would only stop it.")
        self.restart()
        return {}


# --- the link -----------------------------------------------------------------------------------------
def create_desk_app(desk: Desk, token: str, port: int) -> FastAPI:
    app = FastAPI(title="NineS desk link", docs_url=None, redoc_url=None, openapi_url=None)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @app.post("/desk/{name}")
    async def run(name: str, request: Request) -> JSONResponse:
        if request.headers.get("origin") or request.headers.get("host", "") not in hosts:
            return JSONResponse({"ok": False, "error": "refused"}, status_code=403)
        given = request.headers.get("x-desk-key", "")
        if not hmac.compare_digest(given.encode("utf-8", "replace"), token.encode("utf-8")):
            return JSONResponse({"ok": False, "error": "refused"}, status_code=401)
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > MAX_BODY:
                return JSONResponse({"ok": False, "error": "That is too big to send. Use smaller pictures."})
        try:
            params = json.loads(raw) if raw else {}
        except (ValueError, UnicodeDecodeError):
            params = None
        if not isinstance(params, dict):
            return JSONResponse({"ok": False, "error": "refused"}, status_code=400)
        return JSONResponse(await desk.handle(name, params))

    return app


def _free_port(wanted: int) -> Optional[int]:
    """`wanted`, or one of the next few when another program has it."""
    for port in range(wanted, wanted + 8):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return None


class DeskLink:
    """Runs the link beside the phone server. A problem here never stops NineS: the desktop is a window onto it."""

    def __init__(self, desk: Desk, data_dir: Path, port: int = DEFAULT_PORT) -> None:
        self.desk, self.file, self.wanted = desk, Path(data_dir) / LINK_FILE, port
        self.server: Optional[uvicorn.Server] = None
        self._token = secrets.token_urlsafe(32)

    async def run(self) -> None:
        try:
            port = _free_port(self.wanted)
            if port is None:
                logger.error("The desktop program can't connect: no free port from %s on", self.wanted)
                return
            app = create_desk_app(self.desk, self._token, port)
            self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None,
                                                        access_log=False, server_header=False))
            self.server.install_signal_handlers = lambda: None      # type: ignore[attr-defined]
            serving = asyncio.create_task(self.server.serve(), name="desk-link")
            while not self.server.started and not serving.done():
                await asyncio.sleep(0.05)
            if self.server.started:
                self._announce(port)
                logger.info("Desktop link ready on 127.0.0.1:%s", port)
            await serving
        except asyncio.CancelledError:
            if self.server is not None:
                self.server.should_exit = True
            raise
        except (Exception, SystemExit):
            logger.exception("The desktop link stopped (NineS keeps working)")
        finally:
            self._withdraw()

    def _announce(self, port: int) -> None:
        note = {"port": port, "key": self._token, "pid": os.getpid(), "version": self.desk.version,
                "started": time.time()}
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(note), encoding="utf-8")
        tmp.replace(self.file)

    def _withdraw(self) -> None:
        try:
            if json.loads(self.file.read_text(encoding="utf-8")).get("pid") == os.getpid():
                self.file.unlink()
        except (OSError, ValueError):
            pass
