"""NineS 1.6.2: fixes under the hood. Nothing NineS says or does changes.

* weather: a request that got no answer is tried once more; a failed lookup always logs a reason
  (the live log held 227 lines "Weather lookup failed: " with nothing after the colon);
* background tasks (strategy reflection, chat summary) are held until they are done;
* heartbeat.py is the fleet's shared helper revision 2 (the swap of health.json is tried again).

Offline: a fake HTTP client, no network, no real clock waits."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import Path

import httpx
import pytest

import bot as bot_module
import heartbeat
import nines
from services import agent as agent_module
from services import memory as memory_module
from services import weather_currency as wc

ROOT = Path(__file__).resolve().parents[2]

GOOD = {
    "timezone": "Europe/Berlin",
    "current": {"time": "2026-12-11T10:00", "temperature_2m": 41.0, "apparent_temperature": 36.5,
                "weather_code": 3, "wind_speed_10m": 7.2},
    "hourly": {"time": ["2026-12-11T09:00", "2026-12-11T10:00"], "precipitation_probability": [10, 55]},
}


class FakeClient:
    """Answers `get` from a script: an exception is raised, anything else becomes the JSON of a 200,
    and an int becomes an error answer with that status."""

    def __init__(self, *script):
        self.script = list(script)
        self.calls = []

    async def get(self, url, params=None, **kw):
        self.calls.append(kw)
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        request = httpx.Request("GET", url)
        if isinstance(step, int):
            return httpx.Response(step, request=request)
        return httpx.Response(200, json=step, request=request)

    async def aclose(self):
        return None


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(wc, "WEATHER_RETRY_WAIT_S", 0)
    svc = wc.WeatherAndCurrencyService()
    asyncio.run(svc._client.aclose())
    return svc


def test_a_reason_is_never_empty():
    assert wc._why(httpx.ReadTimeout("")) == "ReadTimeout"
    assert wc._why(httpx.ConnectTimeout("  ")) == "ConnectTimeout"
    assert wc._why(ValueError("bad number")) == "ValueError: bad number"


def test_a_weather_request_with_no_answer_is_tried_once_more(service, caplog):
    service._client = FakeClient(httpx.ReadTimeout(""), GOOD)
    with caplog.at_level(logging.INFO, logger="nines.weather_currency"):
        snap = asyncio.run(service.get_local_weather(52.52, 13.405))
    assert snap is not None and snap.temp_f == 41.0 and snap.precip_probability == 55
    assert len(service._client.calls) == 2
    assert service._client.calls[1] == {"timeout": wc.WEATHER_RETRY_TIMEOUT_S}      # the second try waits less long
    assert "trying once more" in caplog.text and "ReadTimeout" in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]           # it worked: no warning


def test_two_unanswered_requests_give_no_weather_and_a_reason_in_the_log(service, caplog):
    service._client = FakeClient(httpx.ConnectTimeout(""), httpx.ReadTimeout(""))
    with caplog.at_level(logging.INFO, logger="nines.weather_currency"):
        assert asyncio.run(service.get_local_weather(52.52, 13.405)) is None
    assert len(service._client.calls) == 2
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == ["Weather lookup failed: ReadTimeout"]


def test_an_error_answer_is_not_asked_for_again(service, caplog):
    service._client = FakeClient(503)
    with caplog.at_level(logging.WARNING, logger="nines.weather_currency"):
        assert asyncio.run(service.get_local_weather(52.52, 13.405)) is None
    assert len(service._client.calls) == 1
    assert "Weather lookup failed: HTTPStatusError" in caplog.text and "503" in caplog.text


def test_a_failed_lookup_is_not_cached_and_a_good_one_is(service):
    service._client = FakeClient(httpx.ReadTimeout(""), httpx.ReadTimeout(""), GOOD)
    assert asyncio.run(service.get_local_weather(52.52, 13.405)) is None
    service._weather_failed_at.clear()        # 2.2.0: a failure pauses lookups for that spot for two minutes
    first = asyncio.run(service.get_local_weather(52.52, 13.405))
    again = asyncio.run(service.get_local_weather(52.52, 13.405))                    # from the cache: no request
    assert first is again and len(service._client.calls) == 3


def test_the_other_lookups_log_a_reason_too(service, caplog):
    from datetime import date, timedelta
    service._client = FakeClient(httpx.ReadTimeout(""), httpx.ReadTimeout(""), httpx.ConnectTimeout(""))
    start = date.today() + timedelta(days=1)
    with caplog.at_level(logging.WARNING, logger="nines.weather_currency"):
        assert asyncio.run(service.get_daily_forecast(52.52, 13.405, start, start + timedelta(days=2))) is None
        asyncio.run(service.get_usd_exchange_rate("EUR"))
    text = caplog.text
    assert "Trip forecast lookup failed: ReadTimeout" in text
    assert "open.er-api rate lookup failed: ReadTimeout" in text
    assert "Frankfurter rate lookup failed: ConnectTimeout" in text


@pytest.mark.parametrize("module", [agent_module, memory_module])
def test_a_background_task_is_held_until_it_is_done(module):
    async def scenario():
        gate = asyncio.Event()
        done = []

        async def job():
            await gate.wait()
            done.append(True)

        task = module._spawn(job())
        assert task in module._BACKGROUND_TASKS
        gate.set()
        await task
        await asyncio.sleep(0)
        assert task not in module._BACKGROUND_TASKS and done == [True]

    asyncio.run(scenario())


def test_a_failing_background_task_is_let_go_too():
    async def scenario():
        async def job():
            raise RuntimeError("boom")

        task = agent_module._spawn(job())
        with pytest.raises(RuntimeError):
            await task
        await asyncio.sleep(0)
        assert task not in agent_module._BACKGROUND_TASKS

    asyncio.run(scenario())


def test_no_background_task_is_started_without_being_held():
    for name in ("services/agent.py", "services/memory.py"):
        src = (ROOT / name).read_text(encoding="utf-8")
        assert "        asyncio.create_task(_run())" not in src
        assert "        asyncio.create_task(_check_and_run())" not in src
        assert "_spawn(" in src


def test_heartbeat_is_the_fleets_revision_2():
    digest = hashlib.sha256((ROOT / "heartbeat.py").read_bytes()).hexdigest()
    assert digest == "d3f621827fd66417429ed0367fa0442bd9afe70eb3f06d783f5d38a770425348"


def test_a_refused_heartbeat_swap_is_tried_again(tmp_path, monkeypatch):
    real = heartbeat.os.replace
    calls = []

    def flaky(src, dst):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(5, "Access is denied")
        return real(src, dst)

    monkeypatch.setattr(heartbeat.os, "replace", flaky)
    monkeypatch.setattr(heartbeat.time, "sleep", lambda s: None)
    heartbeat.write_once(tmp_path / "health.json", "1.6.2")
    assert len(calls) == 3 and '"version": "1.6.2"' in (tmp_path / "health.json").read_text()


def test_a_swap_that_is_always_refused_still_raises(tmp_path, monkeypatch):
    calls = []

    def refused(src, dst):
        calls.append(1)
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(heartbeat.os, "replace", refused)
    monkeypatch.setattr(heartbeat.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        heartbeat.write_once(tmp_path / "health.json", "1.6.2")
    assert len(calls) == heartbeat.REPLACE_TRIES


def test_version_and_whats_new_note():
    assert nines.RUNTIME_VERSION == bot_module.NINES_VERSION      # 2.0.0: the number lives in the VERSION file
    note = bot_module.WHATS_NEW["1.6.2"]
    assert "1.6.2" in note and len(note) < 900
