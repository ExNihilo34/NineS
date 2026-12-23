"""NineS 3.6.0: the phone's pictures in the window, emergency numbers from lists that agree, real hospitals first."""
import asyncio
import base64
import json
import re
from types import SimpleNamespace

import pytest

from services.desk import in_need
from services.emergency import ONE_NUMBER, THREE_NUMBERS, emergency
from services.phone_photos import ASLEEP, BLOCKED, PhonePhotos, Shot, place_shots, why_not
from services.weather_currency import AMERICAN_ABROAD_BASELINES, EU_EMERGENCY, WeatherAndCurrencyService


def test_emergency_numbers_are_well_formed_and_agree_with_the_older_table():
    codes = " ".join(ONE_NUMBER.values()).split() + list(THREE_NUMBERS)
    assert len(codes) == len(set(codes)) > 150 and all(re.fullmatch("[A-Z]{2}", c) for c in codes)
    assert all(re.fullmatch(r"\d{2,5} \d{2,5} \d{2,5}", v) for v in THREE_NUMBERS.values())
    for code, known in AMERICAN_ABROAD_BASELINES.items():
        assert set(re.findall(r"\d+", emergency(code))) & set(re.findall(r"\d+", known["emergency"])), code
    assert emergency("cn") == "110 (Police) / 120 (Ambulance) / 119 (Fire)"
    assert emergency("NZ") == "111 (All emergencies)" and emergency("CO") == emergency("") == ""


def test_travel_facts_use_the_numbers():
    async def go(code):
        s = WeatherAndCurrencyService.__new__(WeatherAndCurrencyService)

        async def none(*a):
            return ("", "")
        s._lookup_currency = none
        return (await s.get_country_context(code)).emergency_number
    assert asyncio.run(go("BR")).startswith("190 (Police)") and asyncio.run(go("AT")) == EU_EMERGENCY
    assert asyncio.run(go("CO")).startswith("Look up")


def _place(name, miles, category="Hospital", er=None):
    return SimpleNamespace(name=name, distance_miles=miles, category=category, emergency_room=er)


def test_someone_who_is_hurt_sees_real_hospitals_first():
    rows = [_place("Heritage House", 0.1, "Clinic"), _place("Foot Clinic", 0.2, "Medical clinic"), _place("City Hospital", 0.9, er=True),
            _place("Eye Hospital", 0.4, er=False), _place("St. Mary's Hospital", 1.0)]
    assert [p.name for p in in_need(rows, "hospital")][:2] == ["City Hospital", "St. Mary's Hospital"]
    rows = [_place("Ho's Herb & Massage", 0.1, "Pharmacy"), _place("Walgreens", 1.0, "Pharmacy")]
    assert in_need(rows, "pharmacy")[0].name == "Walgreens"


def _row(n, ts, lat=47.61, lon=-122.33, **more):
    return dict({"uuid": f"{n:08X}-0000-4000-8000-000000000000", "ts": ts, "kind": 0, "lat": lat, "lon": lon, "dir": "A"}, **more)


class Mac:
    def __init__(self, rows):
        self.rows, self.asked = rows, []

    async def run(self, command, timeout=30):
        self.asked.append(command)
        if "sqlite3" in command:
            return json.dumps(self.rows).encode()
        ids = re.findall(r"A/([0-9A-F-]{36})", command.split(";")[0])
        return b"".join(f"@{i}\n{base64.b64encode(i.encode()).decode()}\n".encode() for i in ids[:-1]) + f"@{ids[-1]}\n".encode()


def test_a_page_of_photos_and_its_small_pictures():
    mac = Mac([_row(3, 90000), _row(2, 1060), _row(1, 1000)])
    photos = PhonePhotos(mac)
    photos._captions["00000001-0000-4000-8000-000000000000"] = "A boat."

    async def trail(since):
        return [{"latitude": 47.61, "longitude": -122.331, "recorded_at": 1000, "neighborhood": "Pier", "city": "Seattle"}]

    async def go():
        moments, more = await photos.page(99999, trail, count=3)
        ids = [s.uuid for m in moments for s in m.shots]
        first = await photos.thumbs(ids + ["$(rm -rf ~)", "unknown"])
        await photos.thumbs(ids[:2])
        return moments, more, ids, first
    moments, more, ids, first = asyncio.run(go())
    assert [len(m.shots) for m in moments] == [1, 2] and moments[1].caption == "A boat." and more == 999
    assert moments[1].place == "Pier, Seattle" and "desc limit 3" in mac.asked[0]
    assert set(first) == set(ids[:2]) and len(mac.asked) == 2                      # one has no picture; no second trip
    assert "rm -rf" not in " ".join(mac.asked)


def test_naming_a_year_of_photos_is_quick():
    import time
    trail = [{"latitude": 47 + i / 40000, "longitude": -122, "recorded_at": i * 600, "neighborhood": "", "city": f"C{i // 1000}"}
             for i in range(40000)]
    shots = [Shot(str(i), i * 30000, False, 47 + i * 50 / 40000, -122.001) for i in range(800)]
    began = time.perf_counter()
    place_shots(shots, trail)
    assert time.perf_counter() - began < 6 and all(s.place for s in shots) and shots[300].place == "C15"


def test_the_reason_is_told_in_plain_words():
    assert why_not(RuntimeError('unable to open database "x": authorization denied')) == BLOCKED
    assert why_not(RuntimeError("timed out")) == ASLEEP and "full disk access" in BLOCKED


def test_the_window_can_only_ask_for_known_photos():
    from services.desk import Desk, DeskError
    desk = Desk.__new__(Desk)
    desk.updates = SimpleNamespace(photos=PhonePhotos(Mac([])))
    with pytest.raises(DeskError):
        asyncio.run(desk.photo({"id": "../../etc/passwd"}))
    desk.updates = None
    with pytest.raises(DeskError):
        asyncio.run(desk.photos({}))
