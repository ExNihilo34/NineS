"""NineS 3.13.0: what a trip's dates were like in past years."""
import asyncio
import json
from datetime import date, timedelta

import httpx
import pytest

from services import usual
from services.trip import Trip, trip_card
from services.weather_currency import WeatherAndCurrencyService

TODAY = date(2026, 12, 23)


def test_the_years_looked_at():
    got = usual.windows(date(2027, 1, 11), date(2027, 1, 14), TODAY)
    assert [a.year for a, _ in got] == [2026, 2025, 2024, 2023, 2022]
    assert got[0] == (date(2026, 1, 8), date(2026, 1, 17))                       # three days wider on both sides
    assert usual.windows(date(2027, 12, 20), None, TODAY)[0][0].year == 2025       # last week isn't in the archive yet
    leap = usual.windows(date(2028, 2, 29), date(2028, 3, 2), TODAY)
    assert len(leap) == 5 and all(b - a == timedelta(days=8) for a, b in leap)
    a, b = usual.windows(date(2027, 1, 1), date(2027, 12, 31), TODAY)[0]
    assert (b - a).days <= usual.LONGEST + 2 * usual.WIDER
    over = usual.windows(date(2027, 12, 30), date(2028, 1, 3), TODAY)
    assert over[0] == (date(2025, 12, 27), date(2026, 1, 6))                       # over New Year


@pytest.mark.parametrize("day, wet, words", [((60, 48), 3, "a jacket and an umbrella"), ((95, 80), 0, "sun protection"),
                                              ((28, 10), 5, "a heavy coat, hat, gloves and boots"), ((78, 70), 0, "")])
def test_what_to_pack(day, wet, words):
    days = [(day[0], day[1], 5.0 if n % 10 < wet else 0.0) for n in range(50)]
    got = usual.summarize(days, [2022, 2023, 2024, 2025, 2026])
    assert got["wet_of_ten"] == wet and got["high_f"] == day[0] and got["pack"] == (f"Pack {words}." if words else "")


def test_one_freak_night_does_not_pack_the_coat():
    days = [(75, 68, 0.0)] * 49 + [(75, 30, 0.0)]
    got = usual.summarize(days, [2022, 2023])
    assert got["pack"] == "" and got["coldest_f"] == 30
    assert usual.summarize(days[:10], [2022, 2023]) is None and usual.summarize(days, [2023]) is None and usual.line(None) == ""


def service(answer):
    made = WeatherAndCurrencyService()
    made._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return made


def test_a_refusal_is_asked_again_and_two_questions_share_one_lookup(monkeypatch):
    monkeypatch.setattr(usual, "RETRY_WAIT_S", 0)
    asked = []

    def answer(request):
        q = request.url.params
        asked.append(q["start_date"])
        if len(asked) == 1:
            return httpx.Response(429)
        if q["start_date"].startswith("2023"):
            return httpx.Response(500)
        a, b = date.fromisoformat(q["start_date"]), date.fromisoformat(q["end_date"])
        n = (b - a).days + 1
        return httpx.Response(200, content=json.dumps({"daily": {"temperature_2m_max": [60.0] * (n - 1) + [None], "temperature_2m_min": [50.0] * n, "precipitation_sum": [0.0] * n}}))

    async def run():
        s = service(answer)
        start = date.today().replace(day=1) + timedelta(days=400)
        one, two = await asyncio.gather(s.get_usual_weather(38.7, -9.1, start, None), s.get_usual_weather(38.7, -9.1, start, None))
        assert one == two and one["high_f"] == 60 and one["high_c"] == 16
        before = len(asked)
        assert before == 6 and await s.get_usual_weather(38.71, -9.12, start, None) == one and len(asked) == before
        await s.close()
    asyncio.run(run())


def test_nothing_known_is_quiet():
    async def run():
        s = service(lambda request: httpx.Response(500))
        assert await s.get_usual_weather(1, 2, date(2027, 5, 1)) is None
        await s.close()
    asyncio.run(run())


def test_the_trip_card_says_it():
    trip = Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 38.7, "lon": -9.1, "start": "2027-05-01", "end": "2027-05-03"})
    days = [(70.0, 55.0, 0.0)] * 40
    said = usual.line(usual.summarize(days, [2022, 2026]))
    assert said == "Usually 70°F (21°C) by day and 55°F (13°C) at night, almost never any rain (weather records of 2022 to 2026). Pack a jacket."
    assert said in trip_card(trip, today=TODAY, usual=said) and "two weeks before" in trip_card(trip, today=TODAY)


def test_the_planner_gets_the_records_instead_of_guessing():
    from types import SimpleNamespace
    from services.trip import TripPlanner
    start = date.today() + timedelta(days=60)
    trip = Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 38.7, "lon": -9.1,
                           "start": start.isoformat(), "end": (start + timedelta(days=2)).isoformat()})

    async def records(lat, lon, first, last):
        return usual.summarize([(70.0, 55.0, 0.0)] * 40, [2022, 2026])

    async def broken(*_):
        raise RuntimeError("down")
    planner = TripPlanner.__new__(TripPlanner)
    planner.agent = SimpleNamespace(weather_currency=SimpleNamespace(get_usual_weather=records))
    said = asyncio.run(planner.usual_weather(trip))
    assert "70°F (21°C) by day" in said
    prompt = planner._itinerary_prompt(trip, None, None, "", "", said)
    assert "On these dates in past years: Usually 70°F" in prompt and "describe typical weather" not in prompt
    planner.agent.weather_currency.get_usual_weather = broken
    assert asyncio.run(planner.usual_weather(trip)) == ""
    trip.start = (date.today() + timedelta(days=5)).isoformat()                     # the forecast's job
    assert asyncio.run(planner.usual_weather(trip)) == ""
