"""NineS 3.10.0: exchange rates over time, Discord as an option, keyboard and contrast."""
import asyncio
import re
from pathlib import Path

import httpx
import pytest

from services import checkup
from services.weather_currency import WeatherAndCurrencyService

ROOT = Path(__file__).resolve().parents[2]


def service(answer):
    s = WeatherAndCurrencyService()
    s._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return s


def test_rate_history_is_sorted_kept_and_honest_about_what_is_missing():
    calls = []

    def answer(request):
        calls.append(str(request.url))
        if "COP" in str(request.url):
            return httpx.Response(404, json={"message": "not found"})
        return httpx.Response(200, json={"rates": {f"2026-12-{d:02d}": {"EUR": 0.9 + d / 1000} for d in range(20, 0, -1)}})

    async def run():
        s = service(answer)
        rows = await s.get_rate_history("usd", "EUR")
        assert rows[0][0] == "2026-12-01" and rows[-1] == ["2026-12-20", 0.92]
        assert await s.get_rate_history("USD", "EUR") is rows and len(calls) == 1
        assert await s.get_rate_history("USD", "COP") is None and await s.get_rate_history("USD", "COP") is None and len(calls) == 2
        for bad in (("USD", "USD"), ("US", "EUR"), ("USD", "E/R")):
            assert await s.get_rate_history(*bad) is None
        assert len(calls) == 2
        await s.close()
    asyncio.run(run())


def test_without_discord_nothing_is_broken():
    off = checkup.build({"discord": {"ok": False, "state": "not configured", "off": True}})
    assert off.level == checkup.OK and "own window" in off.lines[0].render()
    assert checkup.build({"discord": {"ok": False, "state": "connecting"}}).level == checkup.PROBLEM


def _light(color: str) -> float:
    parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


@pytest.mark.parametrize("look", [0, 1], ids=["dark", "light"])
def test_every_text_color_can_be_read_on_every_surface(look):
    text = (ROOT / "desktop/qml/NineS/Theme.qml").read_text(encoding="utf-8")
    colors = {m[1]: m[2 + look] for m in re.finditer(r'property color (\w+): dark \? "(#\w{6})" : "(#\w{6})"', text)}
    for ink in ("text", "text2", "muted", "accent", "good", "warn", "bad"):
        for ground in ("bg", "card", "cardHi", "inset"):
            hi, lo = sorted((_light(colors[ink]), _light(colors[ground])), reverse=True)
            assert (hi + 0.05) / (lo + 0.05) >= 4.5, (ink, ground)
