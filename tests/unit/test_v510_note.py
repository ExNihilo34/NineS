"""NineS 5.1.0: a note is safe first, everything else comes after."""
import asyncio
import time
from types import SimpleNamespace

from tests.unit.test_v300_desk import _desk, add_point, ask, make_world, run


def _ready(tmp_path):
    world = make_world(tmp_path)
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    return world, _desk(world, data)


def test_a_slow_weather_service_does_not_hold_up_a_note(tmp_path):
    world, desk = _ready(tmp_path)
    run(add_point(world.storage, when=time.time() - 60))

    async def go():
        gate = asyncio.Event()

        async def slow(lat, lon):
            await gate.wait()
            return SimpleNamespace(temp_f=50, temp_c=10, condition="Clear sky")
        world.agent.journal.weather_currency = SimpleNamespace(get_local_weather=slow)
        entry = await asyncio.wait_for(world.agent.log_user_moment(user_id=desk.uid, note="First", wait=False), 5)
        saved = (await world.storage.get_journal_entries(desk.uid, since_ts=0))[-1]
        assert saved.body == "First" and saved.weather_summary == ""
        gate.set()
        await asyncio.gather(*world.agent.journal._late)
        saved = (await world.storage.get_journal_entries(desk.uid, since_ts=0))[-1]
        assert saved.id == entry.id and saved.weather_summary == "50°F (10°C), Clear sky"
    run(go())


def test_a_broken_weather_service_does_not_lose_a_note(tmp_path):
    world, desk = _ready(tmp_path)
    run(add_point(world.storage, when=time.time() - 60))

    async def broken(lat, lon):
        raise RuntimeError("down")
    world.agent.journal.weather_currency = SimpleNamespace(get_local_weather=broken)
    entry = run(world.agent.log_user_moment(user_id=desk.uid, note="Second"))
    assert entry.weather_summary == "" and run(world.storage.get_journal_entries(desk.uid, since_ts=0))[-1].body == "Second"


def test_the_bot_still_gets_the_weather_in_its_answer(tmp_path):
    world, desk = _ready(tmp_path)
    run(add_point(world.storage, when=time.time() - 60))

    async def fine(lat, lon):
        return SimpleNamespace(temp_f=50, temp_c=10, condition="Rain")
    world.agent.journal.weather_currency = SimpleNamespace(get_local_weather=fine)
    assert run(world.agent.log_user_moment(user_id=desk.uid, note="Third")).weather_summary == "50°F (10°C), Rain"


def test_a_note_about_a_stop_goes_to_its_place_and_hour(tmp_path):
    world, desk = _ready(tmp_path)
    now = time.time()
    for i in range(5):
        run(add_point(world.storage, when=now - 9000 + i * 600))
    stops = ask(desk, "journal")["data"]["stops"]
    assert stops
    stop = stops[-1]
    run(add_point(world.storage, lat=48.9, lon=-120.0, when=now - 30))
    got = ask(desk, "journal_add", note="About that", rating=3, stop=stop["id"], place="ignored", when="ignored")
    assert got["ok"], got
    e = got["data"]
    assert (e["lat"], e["lon"], e["city"], e["weather"]) == (stop["lat"], stop["lon"], stop["city"], "") and 0 < e["at"] - stop["arrived"] < 2
    assert "not on record" in ask(desk, "journal_add", note="x", stop=987654)["error"]
