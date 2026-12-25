from __future__ import annotations

import asyncio
import hmac
import json
import logging
import math
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from config import Config
from nines import RUNTIME_VERSION
from services import metrics
from services.live_config import get_setting
from services.location import GeoPlace, LocationService, haversine_meters
from services.storage import CompanionStorage
from services.weather_currency import WeatherAndCurrencyService

logger = logging.getLogger("nines.server")

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "tracker.html"
STATUS_TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "status.html"     # 2.7.0
APP_TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "app.html"           # 2.10.0
STATIC_PATH = Path(__file__).resolve().parent / "static"
APP_WORKER_PATH = Path(__file__).resolve().parent / "static" / "app-worker.js"            # 5.3.0: opens without a signal
LARGEST_ITEM = 24_000                    # bytes of one thing written on the phone (a long note)
ITEMS_A_MINUTE = 60
APP_ICONS = {180: "icon-180.png", 512: "icon-512.png"}


async def build_app_summary(storage: CompanionStorage, user_id: int, today: Any = None) -> Dict[str, Any]:
    """2.10.0: the app's Here and Trips tabs. Place names and dates only: no coordinates, no address."""
    from services import trip as trip_store

    here: Optional[Dict[str, Any]] = None
    try:
        st = await storage.get_user_state(user_id)
    except Exception:
        st = None
    if st is not None and (st.latitude or st.longitude):
        hood = st.neighborhood if st.neighborhood and st.neighborhood != "Unknown area" else ""
        city = st.city if st.city and st.city != "Unknown City" else ""
        country = st.country if st.country and st.country != "Unknown Country" else ""
        here = {
            "place": ", ".join(x for x in (hood, city) if x) or country or "Somewhere NineS has no name for",
            "country": country,
            "minutes_ago": max(0, round((time.time() - st.updated_at) / 60)),
        }
    trips = trip_store.list_trips(user_id, include_past=True, today=today)
    focus = trip_store.get_trip(user_id)
    return {
        "here": here,
        "trips": [
            {
                "title": t.title(), "dates": t.date_label(), "countdown": t.countdown(today),
                "state": t.status(today), "focus": bool(focus is not None and t.id == focus.id),
                "notes": len(t.notes), "places": len(t.places), "planned": bool(t.itinerary.strip()),
            }
            for t in trips[:20]
        ],
    }


def plain_text(text: str) -> str:
    """Discord marks (`code`, **bold**) taken out, for a web page."""
    return str(text).replace("**", "").replace("`", "")

ProactiveAlertCallback = Callable[[int], Awaitable[bool]]

# Reuse the last reverse-geocode result while the phone hasn't really moved,
# so GPS pings every 15s don't hammer Nominatim / Google.
GEOCODE_REUSE_METERS = 40.0
GEOCODE_REUSE_SECONDS = 10 * 60
# Ignore fixes worse than this (e.g. cell-tower guesses) for proactive alerts.
MAX_ALERT_ACCURACY_METERS = 150.0
# Above ~6 m/s (~13.4 mph), the user is in a vehicle/train rather than walking or stopped.
TRANSIT_SPEED_MPS = 6.0


def device_label(request: Request, body: dict) -> str | None:
    """2.1.0: a short name for the device that sent a point, when it says one: OwnTracks' device header
    (X-Limit-D) or tracker id (`tid`), or a `device` field from a Shortcut. Letters, digits, space, - and _ only."""
    for raw in (request.headers.get("X-Limit-D"), body.get("device"), body.get("tid")):
        if isinstance(raw, (str, int)) and str(raw).strip():
            clean = "".join(ch for ch in str(raw).strip() if ch.isalnum() or ch in " -_")[:40].strip()
            if clean:
                return clean
    return None


def create_tracker_app(
    config: Config,
    storage: CompanionStorage,
    location_service: LocationService,
    weather_currency: WeatherAndCurrencyService,
    on_proactive_alert: Optional[ProactiveAlertCallback] = None,
    status_provider: Optional[Callable[[], Awaitable[Dict[str, Any]]]] = None,
    checkup_provider: Optional[Callable[[], Awaitable[Dict[str, Any]]]] = None,
    phone: Optional[Callable[[], Any]] = None,
) -> FastAPI:
    """Create the FastAPI server for mobile browser GPS tracking and iOS Shortcuts / OwnTracks webhooks."""
    # The server is reachable from the internet through the tunnel: no /docs, /redoc or /openapi.json pages.
    app = FastAPI(
        title="NineS Phone GPS Companion Server", version=RUNTIME_VERSION,
        docs_url=None, redoc_url=None, openapi_url=None,
    )

    # One in-flight briefing per user, so overlapping pings can't send duplicates.
    briefing_in_flight: set[int] = set()
    background_tasks: set[asyncio.Task[Any]] = set()

    def token_ok(candidate: Any) -> bool:
        return isinstance(candidate, str) and hmac.compare_digest(
            candidate.encode(), config.tracker_secret_token.encode()
        )

    def health_token_ok(candidate: Any) -> bool:
        """Stricter check for /health: an empty configured token never unlocks anything."""
        secret = config.tracker_secret_token or ""
        if not secret or not isinstance(candidate, str) or not candidate or len(candidate) > 512:
            return False
        return hmac.compare_digest(candidate.encode("utf-8"), secret.encode("utf-8"))

    def health_candidates(request: Request) -> list[Any]:
        auth = request.headers.get("Authorization") or ""
        bearer = auth[7:].strip() if auth[:7].lower() == "bearer " else None
        return [
            request.query_params.get("token"),
            request.headers.get("X-Tracker-Token"),
            request.headers.get("X-NineS-Token"),
            request.headers.get("X-9S-Token"),
            bearer,
        ]

    @app.get("/health")
    async def health(request: Request) -> Dict[str, Any]:
        """One-tap status check. Public (through the tunnel): without the phone-tracker
        token it only says {"ok": true}. With the token it adds model names, usage, the
        last error and how fresh the GPS data is (never where you are)."""
        authorized = False
        for candidate in health_candidates(request):
            if health_token_ok(candidate):
                authorized = True
        if not authorized:
            return {"ok": True}
        report: Dict[str, Any] = {"ok": True, "status": "ok", "agent": "NineS", "server": "up"}
        if config.discord_default_user_id:
            try:
                st = await storage.get_user_state(config.discord_default_user_id)
                if st is not None and (st.latitude or st.longitude):
                    report["last_gps_minutes_ago"] = round((time.time() - st.updated_at) / 60, 1)
            except Exception:
                report["last_gps_minutes_ago"] = None
        if status_provider is not None:
            try:
                report.update(await status_provider())
            except Exception as exc:
                report["status_error"] = type(exc).__name__
        problems = [
            k for k in ("discord", "ai")
            if isinstance(report.get(k), dict) and not report[k].get("ok", True)
        ]
        if problems:
            report["status"] = "degraded: " + ", ".join(problems)
        # 2.7.0: the same check-up /health shows in Discord, for the status page. How fresh things are,
        # never where the phone is.
        if checkup_provider is not None:
            try:
                from services import checkup as _checkup
                result = _checkup.build(await checkup_provider())
                report["checkup"] = {
                    "level": result.level, "footer": result.footer,
                    "lines": [{"level": line.level, "label": line.label, "text": plain_text(line.text)}
                              for line in result.lines],
                }
                if metrics.enabled():
                    report["week"] = [text.replace("**", "") for text in metrics.lines(metrics.summary(7))]
            except Exception as exc:
                report["checkup_error"] = type(exc).__name__
        return report

    @app.get("/status", response_class=HTMLResponse)
    async def status_page() -> HTMLResponse:
        # Like the tracker page: the token stays in the browser's own address, nothing secret is in the HTML.
        return HTMLResponse(
            content=STATUS_TEMPLATE_PATH.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    # --- 2.10.0: the NineS app for the iPhone home screen --------------------------------------------
    @app.get("/app", response_class=HTMLResponse)
    async def app_page() -> HTMLResponse:
        # Same rule as the other pages: the private link stays in the browser's address, never in the HTML.
        return HTMLResponse(
            content=APP_TEMPLATE_PATH.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
                     "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
                                                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"},
        )

    @app.get("/app/manifest.webmanifest")
    async def app_manifest() -> Response:
        # No start_url on purpose: the phone then opens the address it was added from, which carries the link.
        manifest = {
            "name": "NineS", "short_name": "NineS", "description": "Your travel companion",
            "scope": "/app", "display": "standalone",
            "background_color": "#0b1220", "theme_color": "#0b1220",
            "icons": [{"src": f"/app/{name}", "sizes": f"{size}x{size}", "type": "image/png"}
                      for size, name in APP_ICONS.items()],
        }
        return JSONResponse(manifest, media_type="application/manifest+json",
                            headers={"Cache-Control": "public, max-age=3600"})

    @app.get("/app/worker.js")
    async def app_worker() -> Response:
        """5.3.0: keeps a copy of the page on the phone, so it opens in a tunnel. With a signal the page always comes from
        here, so a new version is there the next time it is opened. The version in the file makes the phone drop old copies."""
        return Response(APP_WORKER_PATH.read_text(encoding="utf-8").replace("{{VERSION}}", RUNTIME_VERSION), media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/app"})

    @app.get("/app/{name}")
    async def app_icon(name: str) -> Response:
        if name not in APP_ICONS.values():
            raise HTTPException(status_code=404, detail="Not found")
        return Response((STATIC_PATH / name).read_bytes(), media_type="image/png",
                        headers={"Cache-Control": "public, max-age=86400"})

    def app_user(request: Request) -> int:
        """Who the private link belongs to, or a refusal."""
        if not any(health_token_ok(c) for c in health_candidates(request)):
            raise HTTPException(status_code=401, detail="Invalid or missing tracker token")
        raw_uid = request.query_params.get("user_id") or config.discord_default_user_id
        try:
            user_id = int(raw_uid)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Missing or invalid user_id")
        if config.allowed_discord_user_ids and user_id not in config.allowed_discord_user_ids:
            raise HTTPException(status_code=403, detail="This user_id is not allowed on this server")
        return user_id

    def the_phone(user_id: int) -> Any:
        """What the page may read and write beyond place and trips; only for the traveler NineS belongs to."""
        return phone() if phone is not None and user_id == config.discord_default_user_id else None

    @app.get("/api/app/summary")
    async def app_summary(request: Request) -> Dict[str, Any]:
        """What the app shows: the place name NineS last heard (never coordinates), the saved trips and, since 5.3.0,
        today's plan and the trip's money. Needs the private link, like /api/location."""
        user_id = app_user(request)
        out = await build_app_summary(storage, user_id)
        side = the_phone(user_id)
        if side is not None:
            try:
                out.update(await side.look())
            except Exception:
                logger.exception("The phone page gets no plan and no costs this time")
        return out

    @app.get("/api/app/phrases")
    async def app_phrases(request: Request) -> Dict[str, Any]:
        """5.4.0: the phrasebook, which the phone keeps for when there is no signal."""
        side = the_phone(app_user(request))
        if side is None:
            raise HTTPException(status_code=404, detail="Not found")
        return await side.book()

    written: list[float] = []

    @app.post("/api/app/{what}")
    async def app_write(what: str, request: Request) -> Dict[str, Any]:
        """5.3.0: a cost, a note, a seen stop, a kept place, a sentence to translate or a search around the phone (services/phone.py). The link must come in the header, which
        no other web page can send along."""
        if not health_token_ok(request.headers.get("X-NineS-Token")):
            raise HTTPException(status_code=401, detail="Invalid or missing tracker token")
        side = the_phone(app_user(request))
        if side is None or what not in ("cost", "note", "been", "say", "near", "keep"):
            raise HTTPException(status_code=404, detail="Not found")
        now = time.monotonic()
        written[:] = [t for t in written if now - t < 60]
        if len(written) >= ITEMS_A_MINUTE:
            raise HTTPException(status_code=429, detail="Too many at once. NineS takes the rest in a minute.")
        written.append(now)
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > LARGEST_ITEM:
                raise HTTPException(status_code=413, detail="That is too long for one note.")
        try:
            params = json.loads(raw)
        except ValueError:
            params = None
        if not isinstance(params, dict):
            raise HTTPException(status_code=400, detail="Invalid JSON payload")
        from services.phone import PhoneError
        try:
            done = await (side.say(params) if what == "say" else side.near(params) if what == "near" else side.write(what, params))
        except PhoneError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        metrics.count("desk", f"phone_{what}")
        return done

    @app.get("/tracker", response_class=HTMLResponse)
    async def tracker_page() -> HTMLResponse:
        # The page reads user_id and token from its own URL in the browser.
        # Nothing secret is ever injected into the HTML.
        return HTMLResponse(
            content=TEMPLATE_PATH.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    async def run_briefing(user_id: int, lat: float, lon: float, neighborhood: str, city: str = "") -> None:
        try:
            # Mark first so the cooldown applies even while Gemini is still thinking.
            await storage.mark_proactive_notified(user_id, lat, lon, neighborhood, city)
            assert on_proactive_alert is not None
            sent = await on_proactive_alert(user_id)
            if not sent:
                logger.warning("Proactive briefing for user %s was not delivered", user_id)
        except Exception:
            logger.exception("Proactive briefing for user %s failed", user_id)
        finally:
            briefing_in_flight.discard(user_id)

    @app.post("/api/location")
    async def receive_location(request: Request) -> Any:
        """
        Accepts real-time GPS updates from:
        1. The NineS Mobile Web Companion (/tracker)
        2. iOS Shortcuts ("Get Current Location" -> POST JSON {lat, lon, token, user_id})
        3. OwnTracks HTTP mode (URL: /api/location?token=...&user_id=...)
        """
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="JSON payload must be an object")

        req_token = (
            request.query_params.get("token")
            or request.headers.get("X-NineS-Token")
            or request.headers.get("X-9S-Token")  # pages still open from before the NineS rename
            or body.get("token")
        )
        if not token_ok(req_token):
            raise HTTPException(status_code=401, detail="Invalid or missing tracker token")

        # OwnTracks also sends non-location messages (transition, lwt, waypoint...).
        if body.get("_type") not in (None, "location"):
            return []

        raw_uid = (
            request.query_params.get("user_id")
            or body.get("user_id")
            or config.discord_default_user_id
        )
        try:
            user_id = int(raw_uid)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=400,
                detail="Missing or invalid user_id (pass it in payload/query or set DISCORD_DEFAULT_USER_ID in .env)",
            )
        if config.allowed_discord_user_ids and user_id not in config.allowed_discord_user_ids:
            raise HTTPException(status_code=403, detail="This user_id is not allowed on this server")

        lat = body.get("lat") if body.get("lat") is not None else body.get("latitude")
        lon = body.get("lon") if body.get("lon") is not None else body.get("longitude")
        try:
            lat_f = float(lat)  # type: ignore[arg-type]
            lon_f = float(lon)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Payload must include numeric 'lat' and 'lon'")
        if not (math.isfinite(lat_f) and math.isfinite(lon_f) and -90 <= lat_f <= 90 and -180 <= lon_f <= 180):
            raise HTTPException(status_code=400, detail="lat/lon out of range")

        accuracy = body.get("accuracy") if body.get("accuracy") is not None else body.get("acc")
        try:
            accuracy_f = float(accuracy) if accuracy is not None else None
        except (TypeError, ValueError):
            accuracy_f = None
        force_briefing = body.get("force_briefing") in (True, 1, "true", "True", "1")

        # Use the phone's own timestamp when it sends one (OwnTracks `tst`), so points
        # queued offline and delivered in a burst keep their real times.
        arrival = time.time()
        now = arrival
        raw_ts = body.get("tst") if body.get("tst") is not None else body.get("timestamp")
        try:
            ts = float(raw_ts) if raw_ts is not None else None
            if ts and ts > 1e12:  # milliseconds
                ts /= 1000.0
            if ts and (arrival - 7 * 86400) < ts <= arrival + 300:
                now = min(ts, arrival)
        except (TypeError, ValueError):
            pass
        is_stale_point = (arrival - now) > 600  # sent more than 10 minutes ago
        prev_state, strategy = await asyncio.gather(
            storage.get_user_state(user_id),
            storage.get_strategy_profile(user_id),
        )

        # Use autonomous strategy overrides when learned, otherwise fallback to .env config
        # Priority: what you set with /settings > what NineS learned > .env defaults.
        set_dist = get_setting("briefing_distance_miles")
        eff_dwell_mins = (
            get_setting("briefing_dwell_minutes")
            or strategy.effective_dwell_minutes
            or config.dwell_minutes
        )
        eff_dist_m = (
            float(set_dist) * 1609.34 if set_dist
            else strategy.effective_distance_meters or config.proactive_distance_meters
        )
        eff_cooldown_mins = (
            get_setting("briefing_cooldown_minutes")
            or strategy.effective_cooldown_minutes
            or config.proactive_cooldown_minutes
        )

        # Detect if the user is speeding in a vehicle/train between recent pings.
        # Require step_m >= 150m so normal 10-30m GPS jitter across short intervals never triggers transit mode.
        in_transit = False
        was_streaming_recently = False
        if prev_state is not None and (prev_state.latitude != 0.0 or prev_state.longitude != 0.0):
            dt = max(1.0, abs(now - prev_state.updated_at))
            was_streaming_recently = dt <= 600.0
            step_m = haversine_meters(prev_state.latitude, prev_state.longitude, lat_f, lon_f)
            if dt <= 300.0 and step_m >= 150.0 and (step_m / max(dt, 5.0)) > TRANSIT_SPEED_MPS:
                in_transit = True

        # Reuse the previous place name if we've barely moved recently.
        geo: GeoPlace
        if (
            prev_state is not None
            and prev_state.country_code
            and (now - prev_state.updated_at) < GEOCODE_REUSE_SECONDS
            and haversine_meters(prev_state.latitude, prev_state.longitude, lat_f, lon_f)
            < GEOCODE_REUSE_METERS
        ):
            geo = GeoPlace(
                latitude=lat_f,
                longitude=lon_f,
                neighborhood=prev_state.neighborhood,
                city=prev_state.city,
                region=prev_state.region,
                country=prev_state.country,
                country_code=prev_state.country_code,
                formatted_address=prev_state.formatted_address,
            )
        else:
            try:
                geo = await location_service.reverse_geocode(lat_f, lon_f)
            except Exception as exc:
                # Never drop a GPS point because the map service is down: keep the last
                # known place name and refresh it on a later ping.
                logger.warning("Reverse geocoding failed, keeping last known place: %s", exc)
                geo = GeoPlace(
                    latitude=lat_f,
                    longitude=lon_f,
                    neighborhood=(prev_state.neighborhood if prev_state else "") or "Unknown area",
                    city=(prev_state.city if prev_state else "") or "Unknown City",
                    region=prev_state.region if prev_state else "",
                    country=(prev_state.country if prev_state else "") or "Unknown Country",
                    country_code=prev_state.country_code if prev_state else "",
                    formatted_address=f"{lat_f:.5f}, {lon_f:.5f}",
                )

        metrics.count("pings", device_label(request, body) or "unnamed")
        updated_state = await storage.upsert_location(
            user_id=user_id,
            latitude=lat_f,
            longitude=lon_f,
            neighborhood=geo.neighborhood,
            city=geo.city,
            region=geo.region,
            country=geo.country,
            country_code=geo.country_code,
            formatted_address=geo.formatted_address,
            accuracy_m=accuracy_f,
            source=str(body.get("_type") or body.get("source") or "gps")[:32],
            dwell_minutes_threshold=eff_dwell_mins,
            dwell_radius_meters=config.dwell_radius_meters,
            recorded_at=now,
            device=device_label(request, body),
        )

        # 2.2.0: OwnTracks only wants "[]" back, so the weather and exchange-rate lookups that fill the web
        # page's answer are skipped for its points (they were fetched and thrown away on every background ping).
        from_owntracks = body.get("_type") == "location"
        weather = country_ctx = None
        if not from_owntracks:
            weather, country_ctx = await asyncio.gather(
                weather_currency.get_local_weather(lat_f, lon_f),
                weather_currency.get_country_context(geo.country_code or "US"),
            )

        should_notify = force_briefing
        accurate_enough = accuracy_f is None or accuracy_f <= MAX_ALERT_ACCURACY_METERS
        # No automatic briefing for points from a backlog: you're not there anymore.
        if (
            not should_notify
            and updated_state.proactive_enabled
            and accurate_enough
            and not in_transit
            and not is_stale_point
        ):
            cooldown_sec = eff_cooldown_mins * 60
            last_at = prev_state.last_notified_at if prev_state else None
            cooldown_expired = (last_at is None) or ((arrival - last_at) >= cooldown_sec)

            if prev_state is None or prev_state.last_notified_lat is None:
                should_notify = True
            elif cooldown_expired:
                moved_m = haversine_meters(
                    prev_state.last_notified_lat,
                    prev_state.last_notified_lon or 0.0,
                    lat_f,
                    lon_f,
                )
                neighborhood_changed = (
                    geo.neighborhood.lower()
                    != (prev_state.last_notified_neighborhood or "").lower()
                )
                far_enough = moved_m >= eff_dist_m or (
                    neighborhood_changed and moved_m >= 200.0
                )
                # If continuous GPS pings are streaming in (within last 10 mins), wait until
                # the user has dwelled for eff_dwell_mins so passing through neighborhoods doesn't spam.
                # If the user hasn't pinged in >10 mins and just checked in from a new neighborhood, notify right away.
                stopped_or_fresh_checkin = (
                    updated_state.current_dwell_minutes >= eff_dwell_mins
                    or not was_streaming_recently
                )
                if far_enough and stopped_or_fresh_checkin:
                    should_notify = True

        # One full report per neighborhood visited: coming back to the same neighborhood later
        # the same day stays quiet (the user can always ask for a briefing in chat).
        if should_notify and not force_briefing:
            repeat_hours = float(get_setting("briefing_repeat_hours", 20))
            if await storage.was_briefed_recently(user_id, geo.neighborhood, geo.city, repeat_hours):
                should_notify = False

        briefing_queued = False
        if should_notify and on_proactive_alert is not None and user_id not in briefing_in_flight:
            briefing_in_flight.add(user_id)
            task = asyncio.create_task(run_briefing(user_id, lat_f, lon_f, geo.neighborhood, geo.city))
            background_tasks.add(task)
            task.add_done_callback(background_tasks.discard)
            briefing_queued = True

        # OwnTracks expects a JSON array back; the web tracker page wants the details.
        if from_owntracks or country_ctx is None:
            return []

        rate_str = (
            f"$1 = {country_ctx.usd_to_local_rate:,.2f} {country_ctx.currency_code}"
            if country_ctx.usd_to_local_rate and country_ctx.currency_code
            else (country_ctx.currency_code or "--")
        )

        return {
            "status": "ok",
            "user_id": user_id,
            "latitude": lat_f,
            "longitude": lon_f,
            "neighborhood": geo.neighborhood,
            "city": geo.city,
            "country": geo.country,
            "country_code": geo.country_code,
            "formatted_address": geo.formatted_address,
            "dwell_minutes": round(updated_state.current_dwell_minutes, 1),
            "stop_logged": updated_state.active_stop_id is not None,
            "in_transit": in_transit,
            "weather": (
                {
                    "temp_f": weather.temp_f,
                    "temp_c": weather.temp_c,
                    "condition": weather.condition,
                }
                if weather
                else None
            ),
            "currency_rate_str": rate_str,
            "emergency_number": country_ctx.emergency_number,
            "briefing_sent": briefing_queued,
        }

    return app
