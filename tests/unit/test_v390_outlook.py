"""NineS 3.9.0: the next 24 hours in plain words."""
import asyncio

import httpx

from services.outlook import outlook, rain, wear
from services.weather_currency import WeatherAndCurrencyService


def hours(rains, start=8, temp=60, code=61, day=23):
    rows = []
    for i, r in enumerate(rains):
        d, h = divmod(start + i, 24)
        t = temp[i] if isinstance(temp, list) else temp
        rows.append({"at": f"2026-12-{day + d}T{h:02d}:00", "temp": t, "feels": t, "rain": r, "code": code, "day": 7 < h < 17})
    return rows


def test_when_it_rains():
    assert rain(hours([0] * 24)) == "No rain in sight."
    assert rain(hours([30] * 24)) == "Probably dry (30% chance of rain at most)."
    assert rain(hours([0] * 6 + [80] * 18)) == "Dry until about 2 PM, then rain."
    assert rain(hours([0] * 6 + [80] * 4 + [0] * 14)) == "Dry until about 2 PM, then rain until about 6 PM."
    assert rain(hours([80] * 4 + [0] * 20)) == "Rain until about noon, then dry."
    assert rain(hours([80] * 4 + [0] * 13 + [80] * 7)) == "Rain until about noon, then more from 1 AM tomorrow."
    assert rain(hours([80] * 24, code=73)) == "Snow for the next 24 hours."
    assert rain(hours([80, 10, 80, 10, 80] + [0] * 19)) == "Rain until about 1 PM, then dry."      # one dry hour is no break
    assert rain(hours([0] * 16 + [80] * 8, code=95)) == "Dry until about midnight, then thunderstorms."


def test_what_to_wear_looks_at_the_hours_people_are_out():
    assert wear(hours([0] * 24, temp=70)) == "Nothing extra to wear."
    assert wear(hours([90] * 24, temp=35)) == "Take a warm coat and an umbrella."
    assert wear(hours([0] * 24, temp=95)) == "Take water and sun protection."
    night = hours([0] * 12 + [90] * 12, start=3, temp=50)                                           # 3 AM: rain from 3 PM on
    assert "umbrella" in wear(night)
    late = hours([90] * 3 + [0] * 21, start=23, temp=70)                                            # rain only while asleep
    assert wear(late) == "Nothing extra to wear."


def test_warmest_and_too_little_data():
    said = outlook(hours([0] * 24, temp=[40 + min(i, 10) for i in range(24)]))
    assert said["warm"] == "Between 40° and 50°, warmest around 6 PM."
    assert outlook(hours([0] * 24, temp=50))["warm"] == "Around 50° the whole time."
    assert outlook(None) == {} and outlook(hours([0] * 3)) == {}


def test_the_hours_are_kept_and_survive_a_short_outage():
    calls = []

    def answer(request):
        calls.append(request)
        if len(calls) > 1:
            return httpx.Response(503)
        at = [f"2026-12-23T{h:02d}:00" for h in range(24)]
        return httpx.Response(200, json={"hourly": {
            "time": at, "temperature_2m": [40.4] * 23 + [None], "apparent_temperature": [None] + [35.0] * 23,
            "precipitation_probability": [None] + [60] * 23, "weather_code": [61] * 24, "wind_speed_10m": [5.6] * 24, "is_day": [0, 1] * 12}})

    async def run():
        service = WeatherAndCurrencyService()
        service._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        first = await service.get_hours(1.0, 2.0)
        assert len(first) == 23 and first[0]["feels"] == 40 and first[0]["rain"] == 0 and first[1]["day"] is True
        assert await service.get_hours(1.0, 2.0) is first and len(calls) == 1
        key = (1.0, 2.0)
        service._hours_cache[key] = (service._hours_cache[key][0] - 2.5 * 3600, first)
        later = await service.get_hours(1.0, 2.0)
        assert len(later) == 21 and len(calls) == 2                        # the two hours gone by are left out
        service._hours_cache[key] = (service._hours_cache[key][0] - 5 * 3600, first)
        assert await service.get_hours(1.0, 2.0) is None
        await service.close()
    asyncio.run(run())
