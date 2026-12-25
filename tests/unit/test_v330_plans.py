"""NineS 3.3.0: a day of a plan as a timeline, web searches in plain words, a plan kept in Discord from the window."""
import asyncio
from types import SimpleNamespace

import pytest

from services.oracle import OracleBackend
from services.shapes import plan_parts
from services.websearch import look_up, queries_in

PIN = "[{0}](<https://www.google.com/maps/search/?api=1&query=X+{1}%2C{2}>)"
DAY = f"""## Thu Jan 14 — Arrival · Baixa

**Morning / midday**
Land and drop bags.

**Afternoon:** {PIN.format("Story Center", "38.707733", "-9.135286")} then {PIN.format("The Square", "38.7075", "-9.1364")}

### Late evening
Back to {PIN.format("The Square", "38.7075", "-9.1364")}.
Morning trains are full, so book.

---"""


def test_a_day_becomes_a_timeline_with_numbered_places():
    d = plan_parts(DAY)
    assert d["title"] == "Arrival · Baixa"
    assert [(p["when"], p["kind"], p["stops"]) for p in d["parts"]] == [
        ("Morning / midday", "morning", []), ("Afternoon", "afternoon", [1, 2]), ("Late evening", "evening", [2])]
    assert [(p["n"], p["name"]) for p in d["places"]] == [(1, "Story Center"), (2, "The Square")]
    assert d["places"][0]["lat"] == pytest.approx(38.707733) and d["places"][0]["lon"] == pytest.approx(-9.135286)
    assert "Morning trains are full" in d["parts"][-1]["text"] and "---" not in d["parts"][-1]["text"]


def test_a_place_with_only_a_directions_link_is_on_the_map_too():
    d = plan_parts("## Fri Jan 15 — Alfama\n**Morning**\n**Dom José I** (statue, the square) · [🧭](<https://www.google.com/maps/dir/"
                   "?api=1&destination=38.707521%2C-9.136461&travelmode=transit>) and **Santa Luzia**, a viewpoint.")
    assert [(p["name"], p["lat"]) for p in d["places"]] == [("Dom José I", 38.707521)] and d["parts"][0]["stops"] == [1]


@pytest.mark.parametrize("text", ["", "**Day 1**", "## Fri Jan 15\nJust wander.\n\nEat something."])
def test_a_day_written_another_way_keeps_its_words(text):
    d = plan_parts(text)
    for line in text.splitlines()[1:]:
        assert line in "\n".join(p["text"] for p in d["parts"])


def test_long_instructions_are_never_searched_for():
    long = "Keep each day short. No preamble. " * 40
    assert queries_in(long) == []
    assert queries_in(long + look_up("Lisbon events January 14-17 2027", "", "Lisbon tiles")) == [
        "Lisbon events January 14-17 2027", "Lisbon tiles"]
    assert queries_in(long + "=== USER REQUEST ===\nwhere to eat") == ["where to eat"]
    assert queries_in("any concerts tonight?") == ["any concerts tonight?"]


def test_searches_run_side_by_side_and_one_failure_costs_nothing():
    asked = []

    async def find(query, limit):
        asked.append(query)
        if "bad" in query:
            raise RuntimeError("down")
        return [{"title": query, "url": f"https://x.example/{query[:3]}", "snippet": ""}, {"title": "both", "url": "https://x.example/both", "snippet": ""}]

    be = OracleBackend.__new__(OracleBackend)
    be._searcher = find
    got = asyncio.run(be._search("x" * 500 + look_up("one", "bad", "two Lisbon"), {"city": "Lisbon"}))
    assert asked == ["one Lisbon", "bad Lisbon", "two Lisbon"]
    assert [g["title"] for g in got] == ["one Lisbon", "two Lisbon", "both"]


def test_a_trip_searches_for_its_own_dates():
    from services.trip import Trip, TripPlanner
    t = Trip("Lisbon, Portugal", "Lisbon", "Portugal", "PT", 38.7, -9.1, start="2027-01-14", end="2027-01-17", interests="tiles, fado")
    q = TripPlanner._event_searches(t)
    assert q[0] == "Lisbon events January 14-17 2027" and q[1] == "Lisbon tiles fado January 2027"
    assert all(len(x) < 120 for x in q)
    assert TripPlanner._event_searches(Trip("Lisbon, Portugal", "Lisbon", "Portugal", "PT", 38.7, -9.1))[0] == "Lisbon events this month"


def test_a_plan_is_kept_in_a_discord_thread(monkeypatch):
    import bot as bot_module
    sent, saved = [], []

    class Thread:
        id, jump_url = 5, "https://discord.example/5"

        async def send(self, text):
            sent.append(text)

    class Channel:
        async def create_thread(self, **kw):
            sent.append(kw["name"])
            return Thread()
    monkeypatch.setattr(bot_module.trips, "add_saved_thread", lambda *a: saved.append(a))
    from services.trip import Trip
    t = Trip("Lisbon, Portugal", "Lisbon", "Portugal", "PT", 38.7, -9.1, start="2027-01-14", end="2027-01-17", itinerary="## Thu Jan 14\nWalk.")
    cls = next(c for c in vars(bot_module).values() if isinstance(c, type) and hasattr(c, "save_plan_thread"))
    title, url = asyncio.run(cls.save_plan_thread(SimpleNamespace(home_channel=Channel()), 7, t))
    assert title == "✈️ Lisbon · Jan 14–17" and url.endswith("/5") and sent[0] == title and "Walk." in sent[-1] and saved[0][0] == 7


def test_saved_plans_are_read_day_by_day_without_the_engine():
    from desktop.saved import _plan_days
    days = _plan_days(f"✈️ **Lisbon**\n\nHello.\n\n{DAY}\n\n## Fri Jan 15 — Alfama\n**Morning**\nWalk.\n\n## Before you go\n- Book.")
    assert [d["label"] for d in days] == ["Thu Jan 14", "Fri Jan 15"] and days[1]["parts"][0]["text"] == "Walk."


def test_the_eu_number_is_plain():
    from services.weather_currency import EU_MEMBERS
    assert len(EU_MEMBERS) == 27 and "CH" not in EU_MEMBERS and "GB" not in EU_MEMBERS


def test_plugs_and_voltage_are_never_guessed():
    from services.power import POWER, power
    plugs, voltage = power("PT")
    assert "do not fit" in plugs and voltage.startswith("230V") and "hair dryer" in voltage
    assert "fit" in power("CR")[0] and "close to the US" in power("CR")[1]
    assert "higher than at home" in power("PH")[0] and "depending on the city" in power("BR")[1]
    assert power("SA") is None and power("") is None
    assert all(power(cc) for cc in POWER)


def test_a_day_written_as_a_list_is_a_timeline_too():
    d = plan_parts("**Fri Jan 15 — Hills**\n- **Morning:** up the hill\n- **Evening** down again\n- **Morning tip:** bring water\n- Night buses are rare")
    assert [(p["when"], p["kind"]) for p in d["parts"]] == [("Morning", "morning"), ("Evening", "evening")]
    assert "Morning tip" in d["parts"][1]["text"] and "Night buses are rare" in d["parts"][1]["text"]
