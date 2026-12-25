"""5.3.0: what the iPhone page may ask of NineS.

The phone page is reachable from the internet (behind the private link), the desktop's link is not. So the page does not
get the desktop's actions: it gets these, and nothing else can be called from there.

* `look`: today's plan, what is booked today, the trip's money in four numbers, weather, rate and emergency number.
  Never where the traveler is as coordinates, never a booking's code or notes.
* `cost`, `note`, `been`: write down a cost, a journal note, or a stop that was seen.
* `book`: the phrasebook, for reading without a signal (5.4.0). `say`: put one more sentence, or the twelve essentials,
  into the language of a country; one at a time.
* `near`: places of one kind around the spot the phone names (5.7.0). `keep`: keep one of them, or take it off again.

A phone without a signal keeps what was written and sends it later, maybe twice when an answer got lost on the way.
Every item carries its own key and the time it was written: a key is used once, and late items get the day and the place
they belong to.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any, Optional

from services import keeps, spending
from services import today as today_plan
from services import trip as trips
from services.desk import DeskError
from services.location import build_directions_url
from services.phrases import PhraseError
from services.zones import spot

logger = logging.getLogger("nines.phone")

REMEMBERED = 400                 # keys of items already written down
OLDEST = 30 * 86400              # an item may wait this long on the phone
KEPT = 100                       # kept places the phone carries
LATE = 15 * 60                   # older than this: file it where the traveler was then, not where they are now


class PhoneError(ValueError):
    """Something the traveler can put right; the text is shown on the phone."""


class Phone:
    def __init__(self, desk: Any, folder: Path) -> None:
        self.desk, self._file = desk, Path(folder) / "phone_items.json"
        self._lock, self._saying = asyncio.Lock(), asyncio.Lock()
        try:
            kept = json.loads(self._file.read_text(encoding="utf-8"))
            self._done: dict[str, Any] = kept if isinstance(kept, dict) else {}
        except (OSError, ValueError):
            self._done = {}

    # --- reading ---
    def _trip(self) -> Any:
        """The trip a cost belongs to: the one that is on, else the one in focus."""
        uid = self.desk.uid
        on = [t for t in trips.list_trips(uid) if t.start_date and t.start_date <= self.desk._trip_today(t) <= (t.end_date or t.start_date)]
        focus = trips.get_trip(uid)
        return next((t for t in on if focus is not None and t.id == focus.id), on[0] if on else focus)

    async def look(self) -> dict:
        d = self.desk
        state = await d._state()
        stops = await d.storage.get_stops_since(d.uid, time.time() - 86400)
        focus, t = trips.get_trip(d.uid), self._trip()
        facts: dict = {}
        if d._has_fix(state):
            try:
                facts = await asyncio.wait_for(self._facts(state), 4)
            except asyncio.TimeoutError:
                logger.info("Phone: weather and money facts are slow, left out this time")
        zone = facts.pop("zone", "")
        plan = d._today(state, focus, [s for s in stops if today_plan.local_date(zone, s.last_seen_at) == today_plan.local_date(zone)], zone)
        out: dict = {"version": d.version, "facts": facts, "today": None, "costs": None, "kept": [self._kept(p) for p in keeps.latest()[:KEPT]]}
        if plan:
            out["today"] = {
                "id": plan["id"], "trip": plan["trip"], "date": plan["date"], "label": plan["label"], "title": plan["title"], "next": plan["next"],
                "places": [{"n": p["n"], "name": p["name"], "when": p["when"], "been": p["been"], "go": build_directions_url(p["name"], p["lat"], p["lon"])}
                           for p in plan["places"]],
                "booked": [{"kind": b["kind"], "name": b["title"], "at": b["at"], "until": b["until"], "place": b["place"], "now": b["now"]}
                           for b in plan["booked"]]}
        if t is not None:
            s = spending.summary(t.spent, t.budget, t.start_date, t.end_date, d._trip_today(t))
            local = (await d._country(t.country_code)).get("currency_code") if t.country_code else ""
            out["costs"] = {"trip": t.title(), "currency": local or "USD", **{k: s[k] for k in ("today", "each", "total", "budget")},
                            "latest": [{"what": r["what"], "amount": r["amount"], "currency": r["currency"], "usd": r["usd"]} for r in t.spent[-3:][::-1]]}
        return out

    async def _facts(self, state: Any) -> dict:
        weather, country = await asyncio.gather(self.desk.weather.get_local_weather(state.latitude, state.longitude), self.desk._country(state.country_code),
                                                return_exceptions=True)
        out: dict = {}
        if weather and not isinstance(weather, BaseException):
            out = {"zone": weather.timezone or "", "weather": f"{weather.temp_f}°F · {weather.temp_c}°C", "sky": weather.condition}
        if isinstance(country, dict):
            rate, code = country.get("usd_to_local_rate"), country.get("currency_code") or ""
            if rate and code and code != "USD":
                out["rate"] = f"$1 = {rate:,.2f} {code}"
            if country.get("emergency_number"):
                out["sos"] = str(country["emergency_number"])[:40]
        return out

    # --- the phrasebook ---
    async def book(self) -> dict:
        got = await self.desk.phrases({})
        return {"places": got["places"], "essentials": got["essentials"],
                "phrases": [{k: p.get(k) or "" for k in ("id", "said", "local", "sound", "tip", "code", "country", "language", "lang")} for p in got["phrases"]]}

    async def say(self, params: dict) -> dict:
        if self._saying.locked():
            raise PhoneError("One at a time. The last one is still being written.")
        async with self._saying:
            wanted = {"text": params.get("text"), "code": params.get("code"), "country": params.get("country")}
            try:
                if params.get("essentials") is True:
                    done = {"id": "", "added": (await self.desk.phrase_essentials(wanted))["added"]}
                else:
                    done = {"id": (await self.desk.phrase(wanted))["phrase"]["id"], "added": 1}
            except (DeskError, PhraseError) as exc:
                raise PhoneError(str(exc)) from exc
        return {**done, **await self.book()}

    # --- places around ---
    @staticmethod
    def _kept(p: dict) -> dict:
        return {"id": p["id"], "name": p["name"], "kind": p.get("category") or "", "note": p.get("note") or "", "been": bool(p.get("been")),
                "lat": p["lat"], "lon": p["lon"], "go": build_directions_url(p["name"], p["lat"], p["lon"])}

    async def near(self, params: dict) -> dict:
        """The verified places of one kind, the closest first. No model is asked, and the phone's spot is not kept as its location."""
        wanted = {"what": str(params.get("what") or "")[:80], "open_now": params.get("open_now") is True, "limit": 10}
        if params.get("lat") is not None:
            wanted.update(lat=params["lat"], lon=params.get("lon"))
        try:
            got = await self.desk.nearby(wanted)
        except DeskError as exc:
            raise PhoneError(str(exc)) from exc
        mine = {p["id"] for p in keeps.latest()}
        return {"what": got["what"], "places": [
            {"id": p["key"], "name": p["name"], "kind": p["category"] or "", "miles": p["miles"], "walk": p["walk"], "open": p["open"], "hours": p["hours"],
             "address": p["address"], "lat": p["lat"], "lon": p["lon"], "go": build_directions_url(p["name"], p["lat"], p["lon"]), "kept": p["key"] in mine}
            for p in got["places"]]}

    async def _place(self, params: dict, at: float) -> str:
        if params.get("keep") is False:
            return f"Off your list: {(await self.desk.keep_drop({'id': params.get('id')}))['name']}"
        p = params.get("place") if isinstance(params.get("place"), dict) else {}
        done = await self.desk.keep({"place": {"name": p.get("name"), "category": p.get("kind"), "address": p.get("address"), "lat": p.get("lat"), "lon": p.get("lon")}})
        return f"Kept: {done['name']}"

    # --- writing ---
    async def write(self, what: str, params: dict) -> dict:
        """One item from the phone. The same key twice is written once and answered the same way."""
        key = str(params.get("key") or "")[:40]
        do = {"cost": self._cost, "note": self._note, "been": self._been, "keep": self._place}.get(what)
        if do is None:
            raise PhoneError("The phone page doesn't know that.")
        if len(key) < 8:
            raise PhoneError("This item has no key. Reload the page and try again.")
        async with self._lock:
            if key in self._done:
                return {"ok": True, "again": True, "said": self._done[key]}
            try:
                said = await do(params, self._written(params))
            except (DeskError, spending.SpendError) as exc:
                raise PhoneError(str(exc)) from exc
            self._done[key] = said
            for old in list(self._done)[:-REMEMBERED]:
                del self._done[old]
            self._keep()
        return {"ok": True, "again": False, "said": said}

    @staticmethod
    def _written(params: dict) -> float:
        now = time.time()
        try:
            at = float(params.get("at") or now)
        except (TypeError, ValueError):
            return now
        return min(at, now) if now - OLDEST < at else now

    def _keep(self) -> None:
        try:
            tmp = self._file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._done, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._file)
        except OSError:
            logger.warning("Phone: the list of written items could not be kept")

    async def _cost(self, params: dict, at: float) -> str:
        t = self._trip()
        if t is None:
            raise PhoneError("Costs belong to a trip, and none is saved yet.")
        local = (await self.desk._country(t.country_code)).get("currency_code") if t.country_code else ""
        raw = spending.read(str(params.get("text") or "")[:200], local or "USD")
        zone = self.desk.zones.known.get(spot({"lat": t.lat, "lon": t.lon}), "")
        done = await self.desk._keep_spent(t, {**raw, "date": today_plan.local_date(zone, at).isoformat()})
        row = done["added"]
        dollars = f" (${row['usd']:,.2f})" if row["usd"] is not None and row["currency"] != "USD" else ""
        return f"{row['what'] or 'Cost'}: {row['amount']:,.2f} {row['currency']}{dollars}, {t.title()}"

    async def _note(self, params: dict, at: float) -> str:
        wanted: dict = {"note": params.get("text"), "rating": params.get("rating") or 0}
        if time.time() - at < LATE:
            await self.desk.journal_add(wanted)
            return "In your journal"
        stop = await self._stop_at(at)
        if stop is None:                                    # nobody knows where that was: the day is what counts
            await self.desk.journal_add({**wanted, "when": today_plan.local_date("", at).isoformat()})
            return "In your journal, on the day you wrote it"
        await self.desk.journal_add({**wanted, "stop": stop.id, "at": at})
        return f"In your journal, at {stop.neighborhood or stop.city or 'the stop'} where you wrote it"

    async def _stop_at(self, at: float) -> Optional[Any]:
        """The stop the traveler was at, or had left less than two hours before."""
        stops = await self.desk.storage.get_stops_since(self.desk.uid, at - 7200)
        return next((s for s in reversed(stops) if s.arrived_at <= at), None)

    async def _been(self, params: dict, at: float) -> str:
        wanted = {"id": params.get("trip"), "date": params.get("date"), "name": params.get("name"), "been": params.get("been") is not False}
        await self.desk.trip_been(wanted)
        return "Seen" if wanted["been"] else "Not seen yet"
