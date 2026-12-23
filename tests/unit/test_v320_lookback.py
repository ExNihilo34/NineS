"""NineS 3.2.0: looking back, impossible GPS points, and playing the trail."""
import importlib.util
import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from services.shapes import clock_there, lookback, without_jumps


def pt(lat, lon, ts):
    return {"latitude": lat, "longitude": lon, "recorded_at": float(ts)}


def stop(i, name, lat, lon, start, minutes):
    return SimpleNamespace(id=i, neighborhood="Hood", city="Town", country="Land", country_code="US", latitude=lat, longitude=lon,
                           formatted_address=f"{name}, Town", arrived_at=start, last_seen_at=start + minutes * 60, duration_minutes=minutes)


def test_one_impossible_point_goes_and_a_real_flight_stays():
    flight = [pt(64.0, -22.6, 0), pt(28.2, -16.6, 5 * 3600), pt(55.2, -118.8, 6 * 3600), pt(47.4, -122.3, 7.4 * 3600)]
    assert [p["latitude"] for p in without_jumps(flight)] == [64.0, 55.2, 47.4]
    walk = [pt(47.6 + i * 0.001, -122.3, i * 60) for i in range(20)]
    assert without_jumps(walk) == walk
    assert without_jumps([]) == []


def test_far_away_hours_are_the_hours_there():
    noon_in_berlin = datetime.fromisoformat("2026-12-01T11:00:00+00:00").timestamp()
    home = round(datetime.fromtimestamp(noon_in_berlin).astimezone().utcoffset().total_seconds() / 3600)
    if abs(home - 1) > 1:
        assert clock_there(noon_in_berlin, 13.4).hour == 12
    assert clock_there(noon_in_berlin, home * 15).hour == datetime.fromtimestamp(noon_in_berlin).hour


def test_looking_back_counts_ground_and_air_apart():
    now = datetime(2026, 12, 20, 12).timestamp()
    ground = [pt(47.60 + i * 0.01, -122.33, now - 86400 + i * 600) for i in range(10)]
    air = [pt(37.6, -122.4, now - 86400 + 9 * 600 + 2 * 3600)]
    stops = [stop(1, "1 Home St", 47.6, -122.33, now - 9e5, 3000), stop(2, "9 Work Ave", 47.7, -122.33, now - 5e5, 600),
             stop(3, "1 Home St", 47.6, -122.33, now - 3e5, 1000)]
    got = lookback(ground + air, stops, 4, 30, now)
    assert 6 < got["miles"] < 6.5 and 680 < got["flown"] < 700 and got["notes"] == 4
    assert [(t["name"], t["visits"], t["minutes"]) for t in got["top"]] == [("1 Home St", 2, 4000), ("9 Work Ave", 1, 600)]
    assert got["top"][0]["id"] == 3 and got["far"]["name"] == "9 Work Ave" and 6 < got["far"]["miles"] < 8
    assert len(got["calendar"]) == 30 and len(got["hours"]) == 24 and sum(c["miles"] for c in got["calendar"]) == pytest.approx(got["miles"], abs=0.2)
    json.dumps(got)


def test_looking_back_on_nothing():
    got = lookback([], [], 0, 90, datetime(2026, 12, 20).timestamp())
    assert got["tracked"] == 0 and got["best"] is None and got["far"] is None and got["top"] == [] and got["span"] == 0


@pytest.mark.skipif(importlib.util.find_spec("PySide6") is None, reason="PySide6 is not installed here")
def test_playback_goes_from_the_first_point_to_the_last():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication(["t"])
    from desktop.mapview import MapView
    m = MapView()
    assert m.head() == {}
    m.setProperty("trail", json.dumps([[[47.0, -122.0, 0], [47.1, -122.0, 600]], [[48.0, -122.0, 90000]], [[48.0, -122.0, 90000], [48.0, -121.0, 99000]]]))
    m.setProperty("replay", 0.0)
    assert m.head() == {"lat": 47.0, "lon": -122.0, "at": 0}
    times = []
    for i in range(101):
        m.setProperty("replay", i / 100)
        times.append(m.head()["at"])
    assert times == sorted(times) and m.head() == {"lat": 48.0, "lon": -121.0, "at": 99000}
    m.setProperty("replay", -1.0)
    assert m.head() == {} and app is not None


def test_a_false_spot_that_lasts_a_while_goes_too():
    false = [pt(28.2, -16.6, 5 * 3600 + i * 300) for i in range(10)]
    trail = [pt(64.0, -22.6, 0), *false, pt(55.2, -118.8, 6.6 * 3600), pt(47.4, -122.3, 8 * 3600)]
    assert [p["latitude"] for p in without_jumps(trail)] == [64.0, 55.2, 47.4]
    home = [pt(47.6, -122.3, i * 600) for i in range(6)]
    blip = [pt(28.2, -16.6, 3600 + i * 60) for i in range(3)]
    assert all(p["latitude"] == 47.6 for p in without_jumps(home + blip + [pt(47.6, -122.3, 4200 + i) for i in range(3)]))


def test_saved_trips_use_plain_dates():
    from datetime import date, timedelta

    from desktop.saved import _when
    today = date.today()
    soon = (today + timedelta(days=3)).isoformat()
    label, left = _when(soon, (today + timedelta(days=5)).isoformat(), "upcoming")
    assert left == "in 3 days" and "–" in label and soon not in label
    assert _when((today - timedelta(days=1)).isoformat(), soon, "now")[1] == "day 2 of 5"
    assert _when("2020-01-01", "2020-01-04", "past")[1].startswith("ended ")
    assert _when("", "", "undated")[0] == "dates not set"
