from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Any
import httpx

from services.emergency import emergency as emergency_numbers
from services.power import power

from services import metrics, usual

logger = logging.getLogger("nines.weather_currency")

RATE_CACHE_SECONDS = 60 * 60       # exchange rates update daily; refresh hourly
WEATHER_CACHE_SECONDS = 10 * 60    # don't re-fetch weather on every GPS ping
# 2.2.0: when the weather service did not answer, don't ask again for the same spot for a little while.
# Before, every request during an outage waited out the full timeout (and its one retry) again.
WEATHER_FAILURE_PAUSE_SECONDS = 2 * 60
# 1.6.2: a weather request that got no answer at all (timeout, dropped connection) is tried once more.
WEATHER_RETRY_WAIT_S = 0.3
WEATHER_RETRY_TIMEOUT_S = 5.0


def _why(exc: BaseException) -> str:
    """The reason for the log, never empty. A timeout has no text of its own, so before 1.6.2 the log said
    "Weather lookup failed: " and nothing else."""
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


@dataclass
class WeatherSnapshot:
    temp_f: float
    temp_c: float
    feels_like_f: float
    feels_like_c: float
    condition: str
    precip_probability: int
    wind_mph: float
    timezone: str


@dataclass
class CountryTravelContext:
    country_code: str
    currency_code: str
    currency_symbol: str
    usd_to_local_rate: float | None
    local_to_usd_rate: float | None
    emergency_number: str
    plug_types: str
    voltage_info: str
    tap_water: str
    tipping_norm: str
    payment_norm: str


HOURS_CACHE_SECONDS = 1800.0
WMO_WEATHER_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Light snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Rain showers",
    81: "Moderate rain showers",
    82: "Heavy rain showers",
    85: "Snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Severe thunderstorm with hail",
}

# Curated baseline reference specifically for an English-speaking American abroad
# 112 reaches police, ambulance and fire, free of charge, in every EU member state.
# Source: the European Commission, digital-strategy.ec.europa.eu/en/policies/112 (looked up 2026-12-23).
EU_EMERGENCY = "112 (police, ambulance and fire)"
EU_MEMBERS = frozenset("AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split())

AMERICAN_ABROAD_BASELINES: dict[str, dict[str, str]] = {
    "JP": {
        "currency": "JPY",
        "symbol": "¥",
        "emergency": "110 (Police) / 119 (Ambulance & Fire)",
        "plugs": "Type A / B (2-prong flat — same as US, though 3-prong grounded plugs need an adapter)",
        "voltage": "100V (US dual-voltage phone/laptop chargers work directly; hair dryers may run slightly weaker)",
        "tap_water": "Safe to drink everywhere",
        "tipping": "Do NOT tip — tipping is not practiced in Japan and servers will chase you down to return forgotten change",
        "payment": "IC cards (Suica/Pasmo on Apple Wallet) & Visa/Mastercard widely accepted in cities, but keep ¥5,000–¥10,000 cash for ramen stalls, shrines, and small izakayas",
    },
    "GB": {
        "currency": "GBP",
        "symbol": "£",
        "emergency": "999 or 112",
        "plugs": "Type G (3 rectangular prongs — UK adapter required)",
        "voltage": "230V / 50Hz (Check that appliances say 100-240V; never plug a 120V-only US hair tool in without a converter)",
        "tap_water": "Safe to drink (avoid hot tap water from older bathroom tanks)",
        "tipping": "Check your bill for an optional 12.5% 'service charge' (increasingly standard in London). If not included, 10–12.5% at sit-down restaurants; no tipping at pubs when ordering at the bar",
        "payment": "Nearly 100% contactless (Apple Pay / tap-to-pay everywhere, including London Tube/buses). Always choose to pay in GBP (£), never USD",
    },
    "FR": {
        "currency": "EUR",
        "symbol": "€",
        "emergency": "112 (All emergencies) / 15 (Medical) / 17 (Police)",
        "plugs": "Type C / E (2 round prongs — European adapter required)",
        "voltage": "230V / 50Hz (Dual-voltage US phone/laptop chargers need only a plug adapter)",
        "tap_water": "Safe to drink — ask for 'une carafe d'eau' [oon kah-RAHF doh] at restaurants for free tap water instead of pricey bottled water",
        "tipping": "Service is included by law ('service compris'). Leave €1–€2 for cafés or round up 5–10% in cash for great sit-down service",
        "payment": "Contactless Visa/Mastercard widely accepted (Amex less so); carry €20–€40 cash for bakeries and markets",
    },
    "IT": {
        "currency": "EUR",
        "symbol": "€",
        "emergency": "112",
        "plugs": "Type C / F / L (2 or 3 round prongs — European adapter required)",
        "voltage": "230V / 50Hz",
        "tap_water": "Safe to drink (including public street 'nasoni' fountains in Rome), though locals always order 'acqua naturale' (still) or 'frizzante' (sparkling) at meals",
        "tipping": "Not expected. Most sit-down restaurants charge a fixed 'coperto' (€1.50–€4/person bread/cover fee). You can leave a few euros for exceptional service",
        "payment": "Cards required by law to be accepted, though small tabacchi/cafés still prefer cash under €5",
    },
    "ES": {
        "currency": "EUR",
        "symbol": "€",
        "emergency": "112",
        "plugs": "Type C / F (2 round prongs)",
        "voltage": "230V / 50Hz",
        "tap_water": "Safe to drink across Spain (Madrid's tap water is famous; Barcelona's tastes mineralized)",
        "tipping": "Optional — locals round up the bill or leave 5% at sit-down meals",
        "payment": "Tap-to-pay Visa/Mastercard accepted almost everywhere, even for €2 coffees",
    },
    "DE": {
        "currency": "EUR",
        "symbol": "€",
        "emergency": "112 (Fire/Ambulance) / 110 (Police)",
        "plugs": "Type C / F (2 round prongs)",
        "voltage": "230V / 50Hz",
        "tap_water": "Safe to drink everywhere",
        "tipping": "Round up the bill by 5–10% directly when paying (tell the server the total you want them to charge before they tap your card)",
        "payment": "Cards accepted at most places, but Germany still has 'Cash Only' ('Nur Barzahlung') bakeries,imbisse, and bars — always carry €50 cash",
    },
    "MX": {
        "currency": "MXN",
        "symbol": "Mex$",
        "emergency": "911",
        "plugs": "Type A / B (Same as US!)",
        "voltage": "127V / 60Hz (Same as US)",
        "tap_water": "Do NOT drink tap water — drink bottled/purified water ('garrafón'). Ice in reputable restaurants/hotels is made from purified water",
        "tipping": "10–15% at sit-down restaurants ('propina'). Check that 'propina' wasn't already added to tourist bills",
        "payment": "Cards accepted at restaurants and shops, but always carry pesos (MXN) for street tacos, mercados, and tips. Decline ATM conversion rates!",
    },
    "US": {
        "currency": "USD",
        "symbol": "$",
        "emergency": "911",
        "plugs": "Type A / B (home)",
        "voltage": "120V / 60Hz (home)",
        "tap_water": "Safe to drink almost everywhere",
        "tipping": "18–20% at sit-down restaurants, $1–2 per drink at bars, 15–20% for rideshare/taxis",
        "payment": "Cards and tap-to-pay accepted almost everywhere",
    },
    "CA": {
        "currency": "CAD",
        "symbol": "CA$",
        "emergency": "911",
        "plugs": "Type A / B (Same as US)",
        "voltage": "120V / 60Hz (Same as US)",
        "tap_water": "Safe to drink everywhere",
        "tipping": "15–20% at restaurants, similar to the US",
        "payment": "Tap-to-pay cards everywhere (servers bring the handheld card terminal to your table)",
    },
    "KR": {
        "currency": "KRW",
        "symbol": "₩",
        "emergency": "112 (Police) / 119 (Medical & Fire)",
        "plugs": "Type C / F (2 round prongs)",
        "voltage": "220V / 60Hz",
        "tap_water": "Safe, and all restaurants have free purified water dispensers (often marked 'Self' / 셀프)",
        "tipping": "Do NOT tip — tipping is not part of Korean culture",
        "payment": "Physical Visa/Mastercard chip cards accepted everywhere; cash needed mainly for recharging T-money transit cards at convenience stores",
    },
    "TH": {
        "currency": "THB",
        "symbol": "฿",
        "emergency": "191 (Police) / 1669 (Medical) / 1155 (Tourist Police — English-speaking!)",
        "plugs": "Type A / B / C / O (Many outlets accept US flat prongs alongside round Euro prongs)",
        "voltage": "230V / 50Hz",
        "tap_water": "Do NOT drink tap water — buy bottled water at 7-Eleven",
        "tipping": "Not required for street food; round up 20–50 THB or ~5–10% at sit-down restaurants",
        "payment": "Cash (THB) is essential for street food, tuk-tuks, and night markets; cards work at malls and hotels",
    },
    "AU": {
        "currency": "AUD",
        "symbol": "A$",
        "emergency": "000 or 112",
        "plugs": "Type I (Angled flat prongs — Australian adapter required)",
        "voltage": "230V / 50Hz",
        "tap_water": "Safe to drink everywhere",
        "tipping": "Not expected — hospitality workers earn a high minimum wage. Watch out for Sunday/Public Holiday surcharges (10–15%)",
        "payment": "Tap-to-pay everywhere (often carries a small 1–1.5% card surcharge)",
    },
}

COUNTRY_TO_CURRENCY_FALLBACK: dict[str, tuple[str, str]] = {
    "US": ("USD", "$"),
    "CH": ("CHF", "CHF "),
    "NL": ("EUR", "€"),
    "BE": ("EUR", "€"),
    "AT": ("EUR", "€"),
    "PT": ("EUR", "€"),
    "IE": ("EUR", "€"),
    "GR": ("EUR", "€"),
    "FI": ("EUR", "€"),
    "SE": ("SEK", "kr"),
    "NO": ("NOK", "kr"),
    "DK": ("DKK", "kr"),
    "PL": ("PLN", "zł"),
    "CZ": ("CZK", "Kč"),
    "HU": ("HUF", "Ft"),
    "IS": ("ISK", "kr"),
    "TR": ("TRY", "₺"),
    "SG": ("SGD", "S$"),
    "TW": ("TWD", "NT$"),
    "HK": ("HKD", "HK$"),
    "VN": ("VND", "₫"),
    "ID": ("IDR", "Rp"),
    "MY": ("MYR", "RM"),
    "PH": ("PHP", "₱"),
    "IN": ("INR", "₹"),
    "AE": ("AED", "AED "),
    "IL": ("ILS", "₪"),
    "ZA": ("ZAR", "R"),
    "NZ": ("NZD", "NZ$"),
    "BR": ("BRL", "R$"),
    "AR": ("ARS", "AR$"),
    "CL": ("CLP", "CLP$"),
    "CO": ("COP", "COP$"),
    "PE": ("PEN", "S/"),
    "CR": ("CRC", "₡"),
}


class WeatherAndCurrencyService:
    """Fetches real-time weather in °F/°C and live USD exchange rates + American traveler context."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(timeout=8.0)
        self._rate_cache: dict[str, float] = {"USD": 1.0}
        self._rates_fetched_at = 0.0
        self._weather_cache: dict[tuple[float, float], tuple[float, WeatherSnapshot]] = {}
        self._weather_failed_at: dict[tuple[float, float], float] = {}
        self._rate_history: dict[tuple[str, str], tuple[float, list[list] | None]] = {}
        self._hours_cache: dict[tuple[float, float], tuple[float, list[dict[str, Any]]]] = {}
        self._currency_lookup_cache: dict[str, tuple[str, str]] = {}
        self._usual_running: dict[tuple, asyncio.Task] = {}
        self._usual_cache: dict[tuple, tuple[float, dict[str, Any] | None]] = {}

    async def close(self) -> None:
        await self._client.aclose()

    async def _get_with_one_retry(self, url: str, params: dict[str, Any]) -> httpx.Response:
        """GET, and once more when no answer came back (timeout, dropped connection). An answer that is an
        error (for example 503) is not asked for again."""
        try:
            return await self._client.get(url, params=params)
        except httpx.TransportError as exc:
            logger.info("Weather request got no answer (%s); trying once more", _why(exc))
            await asyncio.sleep(WEATHER_RETRY_WAIT_S)
            return await self._client.get(url, params=params, timeout=WEATHER_RETRY_TIMEOUT_S)

    async def get_local_weather(self, lat: float, lon: float) -> WeatherSnapshot | None:
        # ~1 km grid cell; weather doesn't change meaningfully within that.
        key = (round(lat, 2), round(lon, 2))
        cached = self._weather_cache.get(key)
        if cached and time.time() - cached[0] < WEATHER_CACHE_SECONDS:
            return cached[1]
        failed_at = self._weather_failed_at.get(key)
        if failed_at and time.time() - failed_at < WEATHER_FAILURE_PAUSE_SECONDS:
            return cached[1] if cached and time.time() - cached[0] < 6 * WEATHER_CACHE_SECONDS else None
        snap = await self._fetch_weather(lat, lon)
        if snap:
            if len(self._weather_cache) > 500:
                self._weather_cache.clear()
            self._weather_cache[key] = (time.time(), snap)
            self._weather_failed_at.pop(key, None)
            return snap
        if len(self._weather_failed_at) > 500:
            self._weather_failed_at.clear()
        self._weather_failed_at[key] = time.time()
        metrics.count("weather_failures")
        # A reading up to an hour old beats none while the service is down.
        return cached[1] if cached and time.time() - cached[0] < 6 * WEATHER_CACHE_SECONDS else None

    async def _fetch_weather(self, lat: float, lon: float) -> WeatherSnapshot | None:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "hourly": "precipitation_probability",
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "timezone": "auto",
            "forecast_days": "1",
        }
        try:
            resp = await self._get_with_one_retry(url, params)
            resp.raise_for_status()
            data = resp.json()

            curr = data.get("current", {})
            temp_f = float(curr.get("temperature_2m", 68.0))
            feels_f = float(curr.get("apparent_temperature", temp_f))
            temp_c = (temp_f - 32.0) * 5.0 / 9.0
            feels_c = (feels_f - 32.0) * 5.0 / 9.0
            wmo = int(curr.get("weather_code", 0))
            wind_mph = float(curr.get("wind_speed_10m", 0.0))

            # Pick the rain chance for the current hour, not midnight.
            hourly = data.get("hourly", {})
            probs = hourly.get("precipitation_probability", []) or []
            times = hourly.get("time", []) or []
            current_hour = str(curr.get("time", ""))[:13]  # "YYYY-MM-DDTHH"
            idx = next((i for i, t in enumerate(times) if str(t)[:13] == current_hour), 0)
            precip_prob = int(probs[idx] or 0) if idx < len(probs) else 0

            return WeatherSnapshot(
                temp_f=round(temp_f, 1),
                temp_c=round(temp_c, 1),
                feels_like_f=round(feels_f, 1),
                feels_like_c=round(feels_c, 1),
                condition=WMO_WEATHER_CODES.get(wmo, "Variable conditions"),
                precip_probability=precip_prob,
                wind_mph=round(wind_mph, 1),
                timezone=data.get("timezone", "UTC"),
            )
        except Exception as exc:
            logger.warning("Weather lookup failed: %s", _why(exc))
            return None

    async def get_hours(self, lat: float, lon: float) -> list[dict[str, Any]] | None:
        """The next 24 hours at that place, hour by hour in its own time (kept 30 minutes). An older reading, up
        to three hours, beats none; the hours that have gone by are left out."""
        key = (round(lat, 2), round(lon, 2))
        kept = self._hours_cache.get(key)
        if kept and time.time() - kept[0] < HOURS_CACHE_SECONDS:
            return kept[1]
        params = {
            "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}",
            "hourly": "temperature_2m,apparent_temperature,precipitation_probability,weather_code,wind_speed_10m,is_day",
            "temperature_unit": "fahrenheit", "wind_speed_unit": "mph", "timezone": "auto", "forecast_hours": "24",
        }
        try:
            resp = await self._get_with_one_retry("https://api.open-meteo.com/v1/forecast", params)
            resp.raise_for_status()
            h = resp.json()["hourly"]
            rows = [{"at": at, "temp": round(t), "feels": round(t if f is None else f), "rain": int(p or 0),
                     "code": int(c or 0), "condition": WMO_WEATHER_CODES.get(int(c or 0), "Variable conditions"),
                     "wind": round(w or 0), "day": bool(d)}
                    for at, t, f, p, c, w, d in zip(h["time"], h["temperature_2m"], h["apparent_temperature"],
                                                    h["precipitation_probability"], h["weather_code"],
                                                    h["wind_speed_10m"], h["is_day"]) if t is not None]
        except Exception as exc:
            logger.warning("Hourly forecast lookup failed: %s", _why(exc))
            old = (time.time() - kept[0]) / 3600 if kept else 99
            return kept[1][int(old):] if old < 3 else None
        if len(self._hours_cache) > 200:
            self._hours_cache.clear()
        self._hours_cache[key] = (time.time(), rows)
        return rows or None

    async def get_daily_forecast(
        self, lat: float, lon: float, start: "date", end: "date"
    ) -> list[dict[str, Any]] | None:
        """Day-by-day forecast for a trip. Open-Meteo only forecasts ~16 days ahead,
        so this returns None for trips further out (NineS then describes typical weather)."""
        from datetime import date as _date, timedelta

        today = _date.today()
        last_ok = today + timedelta(days=15)
        if end < today or start > last_ok:
            return None
        s, e = max(start, today), min(end, last_ok)
        params = {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "temperature_unit": "fahrenheit",
            "timezone": "auto",
            "start_date": s.isoformat(),
            "end_date": e.isoformat(),
        }
        try:
            resp = await self._client.get("https://api.open-meteo.com/v1/forecast", params=params)
            resp.raise_for_status()
            d = resp.json().get("daily", {})
            out = []
            for i, day in enumerate(d.get("time", [])):
                hi = d["temperature_2m_max"][i]
                lo = d["temperature_2m_min"][i]
                out.append({
                    "date": day,
                    "high_f": round(hi), "low_f": round(lo),
                    "high_c": round((hi - 32) * 5 / 9), "low_c": round((lo - 32) * 5 / 9),
                    "rain_pct": d.get("precipitation_probability_max", [None] * (i + 1))[i],
                    "condition": WMO_WEATHER_CODES.get(int(d["weather_code"][i] or 0), "Mixed"),
                })
            return out or None
        except Exception as exc:
            logger.warning("Trip forecast lookup failed: %s", _why(exc))
            return None

    async def get_usual_weather(self, lat: float, lon: float, start: date, end: date | None = None) -> dict[str, Any] | None:
        """The weather on these dates in the last five years, for trips beyond the forecast. A result is kept for
        two days, a miss for ten minutes."""
        key = (round(lat, 1), round(lon, 1), start, end)
        kept = self._usual_cache.get(key)
        if kept and time.time() - kept[0] < (2 * 86400 if kept[1] else 600):
            return kept[1]
        if (running := self._usual_running.get(key)) is None:            # two questions at once share one lookup
            running = self._usual_running[key] = asyncio.create_task(usual.fetch(self._client, lat, lon, start, end))
            running.add_done_callback(lambda _: self._usual_running.pop(key, None))
        found = await asyncio.shield(running)
        if len(self._usual_cache) > 200:
            self._usual_cache.clear()
        self._usual_cache[key] = (time.time(), found)
        return found

    async def get_usd_exchange_rate(self, currency_code: str) -> float | None:
        """Returns how many units of `currency_code` equal $1.00 USD (cached for an hour)."""
        code = currency_code.upper().strip()
        if not code or code == "USD":
            return 1.0

        fresh = time.time() - self._rates_fetched_at < RATE_CACHE_SECONDS
        if fresh and code in self._rate_cache:
            return self._rate_cache[code]

        # Primary: open.er-api.com (160+ currencies). One call refreshes all of them.
        try:
            resp = await self._client.get("https://open.er-api.com/v6/latest/USD")
            resp.raise_for_status()
            rates = resp.json().get("rates", {})
            if rates:
                self._rate_cache.update({k: float(v) for k, v in rates.items()})
                self._rates_fetched_at = time.time()
                if code in self._rate_cache:
                    return self._rate_cache[code]
        except Exception as exc:
            logger.warning("open.er-api rate lookup failed: %s", _why(exc))

        # Fallback: Frankfurter API (ECB rates)
        try:
            resp = await self._client.get(
                "https://api.frankfurter.dev/v1/latest",
                params={"base": "USD", "symbols": code},
            )
            resp.raise_for_status()
            rates = resp.json().get("rates", {})
            if code in rates:
                self._rate_cache[code] = float(rates[code])
                return self._rate_cache[code]
        except Exception as exc:
            logger.warning("Frankfurter rate lookup failed: %s", _why(exc))

        # Stale is better than nothing while offline.
        return self._rate_cache.get(code)

    async def get_rate_history(self, source: str, target: str, days: int = 90) -> list[list] | None:
        """[[date, rate], …] for the last months from the European Central Bank's reference rates (about 30
        currencies, working days only), kept for six hours. None when it doesn't publish that pair."""
        source, target = source.upper().strip(), target.upper().strip()
        if not (re.fullmatch("[A-Z]{3}", source) and re.fullmatch("[A-Z]{3}", target)) or source == target:
            return None
        kept = self._rate_history.get((source, target))
        if kept and time.time() - kept[0] < 6 * 3600:
            return kept[1]
        from datetime import date, timedelta
        try:
            resp = await self._client.get(f"https://api.frankfurter.dev/v1/{date.today() - timedelta(days=days)}..",
                                          params={"base": source, "symbols": target})
            rows = None
            if resp.status_code != 404:                       # 404: a currency the bank doesn't list
                resp.raise_for_status()
                rows = [[day, float(r[target])] for day, r in sorted(resp.json()["rates"].items()) if target in r]
        except Exception as exc:
            logger.warning("Rate history lookup failed: %s", _why(exc))
            return kept[1] if kept else None
        rows = rows if rows and len(rows) > 5 else None
        if len(self._rate_history) > 100:
            self._rate_history.clear()
        self._rate_history[(source, target)] = (time.time(), rows)
        return rows

    async def _lookup_currency(self, cc: str) -> tuple[str, str]:
        """Find a country's currency when it isn't in the built-in tables."""
        if cc in COUNTRY_TO_CURRENCY_FALLBACK:
            return COUNTRY_TO_CURRENCY_FALLBACK[cc]
        if cc in self._currency_lookup_cache:
            return self._currency_lookup_cache[cc]
        result = ("", "")
        if len(cc) == 2:
            try:
                resp = await self._client.get(
                    f"https://restcountries.com/v3.1/alpha/{cc}", params={"fields": "currencies"}
                )
                resp.raise_for_status()
                data = resp.json()
                if isinstance(data, list):
                    data = data[0] if data else {}
                currencies = data.get("currencies") or {}
                if currencies:
                    code, info = next(iter(currencies.items()))
                    result = (code, (info or {}).get("symbol", ""))
            except Exception as exc:
                logger.warning("Currency lookup for %s failed: %s", cc, _why(exc))
        if result[0]:
            self._currency_lookup_cache[cc] = result
        return result

    async def get_country_context(self, country_code: str) -> CountryTravelContext:
        cc = country_code.upper().strip()
        baseline = AMERICAN_ABROAD_BASELINES.get(cc)
        if baseline:
            curr_code = baseline["currency"]
            curr_symbol = baseline["symbol"]
            emergency = baseline["emergency"]
            plugs = baseline["plugs"]
            voltage = baseline["voltage"]
            tap_water = baseline["tap_water"]
            tipping = baseline["tipping"]
            payment = baseline["payment"]
        else:
            # Never guess (the old default silently used EUR for e.g. China or Egypt).
            curr_code, curr_symbol = await self._lookup_currency(cc)
            emergency = EU_EMERGENCY if cc in EU_MEMBERS else emergency_numbers(cc) or "Look up the local number before you go; 112 works from many cell phones"
            plugs = "Check local outlet type (often Type C/F in Europe/Asia); bring a universal adapter"
            voltage = "Typically 220–240V outside North America (verify 100-240V label on chargers)"
            plugs, voltage = power(cc) or (plugs, voltage)
            tap_water = "Verify local municipal water safety; choose sealed bottled water if unsure"
            tipping = "Check bill for service charge; 5–10% is generally appreciated for sit-down service"
            payment = "Use a no-foreign-transaction-fee Visa/Mastercard and always choose to be charged in local currency (decline Dynamic Currency Conversion)"

        usd_to_local = await self.get_usd_exchange_rate(curr_code) if curr_code else None
        local_to_usd = (1.0 / usd_to_local) if (usd_to_local and usd_to_local > 0) else None

        return CountryTravelContext(
            country_code=cc,
            currency_code=curr_code,
            currency_symbol=curr_symbol,
            usd_to_local_rate=usd_to_local,
            local_to_usd_rate=local_to_usd,
            emergency_number=emergency,
            plug_types=plugs,
            voltage_info=voltage,
            tap_water=tap_water,
            tipping_norm=tipping,
            payment_norm=payment,
        )

    async def convert_amount(
        self, amount: float, from_currency: str, to_currency: str = "USD"
    ) -> dict[str, Any]:
        from_c = from_currency.upper().strip()
        to_c = to_currency.upper().strip()

        rate_from = await self.get_usd_exchange_rate(from_c)
        rate_to = await self.get_usd_exchange_rate(to_c)
        if not rate_from or not rate_to:
            raise ValueError(f"Could not fetch live exchange rate for {from_c} -> {to_c}")

        amount_in_usd = amount / rate_from
        converted = amount_in_usd * rate_to
        effective_rate = rate_to / rate_from

        return {
            "amount": amount,
            "from_currency": from_c,
            "to_currency": to_c,
            "converted_amount": round(converted, 2),
            "amount_in_usd": round(amount_in_usd, 2),
            "effective_rate": effective_rate,
            "usd_to_from_rate": rate_from,
        }
