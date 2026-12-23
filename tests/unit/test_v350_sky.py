"""NineS 3.5.0: the sun's times, and rules that need more than one sign."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from services import agent as agent_module
from services import live_config
from services.shapes import sun_times


@pytest.mark.parametrize("lat, lon, zone, when, rise, down", [
    (47.61, -122.33, "America/Los_Angeles", (2026, 12, 23, 10), "07:55", "16:21"),
    (38.72, -9.14, "Europe/Lisbon", (2027, 1, 14, 15), "07:53", "17:36"),
    (-33.87, 151.21, "Australia/Sydney", (2026, 12, 21, 3), "05:41", "20:05")])
def test_sunrise_and_sunset(lat, lon, zone, when, rise, down):
    got = sun_times(lat, lon, datetime(*when, tzinfo=timezone.utc).timestamp())
    for seconds, clock in ((got["rise"], rise), (got["set"], down)):
        there = datetime.fromtimestamp(seconds, ZoneInfo(zone))
        hour, minute = map(int, clock.split(":"))
        assert abs(there.hour * 60 + there.minute - hour * 60 - minute) <= 3


def test_places_where_the_sun_stays_away():
    dark = sun_times(69.65, 18.95, datetime(2026, 12, 21, 12, tzinfo=timezone.utc).timestamp())
    light = sun_times(69.65, 18.95, datetime(2026, 6, 21, 0, tzinfo=timezone.utc).timestamp())
    assert dark == {"rise": None, "set": None, "up": False} and light["up"] is True
    assert sun_times(90, 0, 0)["rise"] is None


def test_one_question_never_becomes_a_rule(monkeypatch):
    kept = []
    monkeypatch.setattr(live_config, "load_rules", lambda: {"rules": [], "rejected": []})
    monkeypatch.setattr(live_config, "add_rule", lambda rule, reason: kept.append(rule) or {"id": "r1", "text": rule})
    apply = agent_module.TravelCompanionAgent._apply_rule_suggestions
    rule = {"rule": "When listing restaurants, lead with the one that is open now.", "reason": "asked again and again"}
    assert apply([rule]) == [] and apply([{**rule, "times": 1}]) == [] and apply([{**rule, "times": "many"}]) == []
    assert kept == []
    assert len(apply([{**rule, "times": 3}])) == 1 and len(kept) == 1
