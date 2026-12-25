"""NineS 4.8.0: the places an answer names, and only those that were really looked up."""
import json
import re
from pathlib import Path

import pytest

from desktop import saved
from services import mentions
from tests.support_v2 import make_world
from tests.unit.test_v300_desk import _desk, ask
from tests.unit.test_v3140_at_once import _home

QML = Path(__file__).resolve().parents[2] / "desktop" / "qml"


def place(name, n, **more):
    return {"key": f"k{n}", "name": name, "maps": f"https://maps.example/{n}?q=x&y=1", "lat": 38.7 + n / 100, "lon": -9.1, "hours": "", **more}


TOFA, BAR, BIG, ZERO = place("Café Tofa", 1), place("Bar", 2), place("Tofa", 3), {**place("Nowhere", 4), "lat": 0, "lon": 0}
ANSWER = f"Start at **[Bar](<{BAR['maps']}>)**, then café tofa. Nowhere is closed. The barber is not a bar."


@pytest.fixture
def file(tmp_path):
    mentions.enable(tmp_path / "mentions.json")
    yield tmp_path / "mentions.json"
    mentions.disable()


def test_named_in_the_order_of_the_answer():
    assert [p["name"] for p in mentions.named(ANSWER, [TOFA, BAR, ZERO])] == ["Bar", "Café Tofa"]
    assert mentions.named("Tofas and Barcelona, nothing else.", [BIG, BAR, TOFA]) == []
    assert mentions.named("", [BAR]) == [] and mentions.named(ANSWER, []) == []
    assert len(mentions.named(" ".join(f"Shop{n} " for n in range(30)), [place(f"Shop{n}", n) for n in range(30)])) == mentions.EACH


def test_found_again_by_the_answer(file):
    mentions.remember(ANSWER, [TOFA, BAR])
    assert [p["key"] for p in mentions.of("  " + ANSWER.replace(" ", "\n", 1))] == ["k2", "k1"]
    assert mentions.of("Something else") == []
    mentions.remember("No place here", [TOFA])
    assert len(mentions.book()) == 1
    for n in range(mentions.MOST + 3):
        mentions.remember(f"{n}: go to Café Tofa", [TOFA])
    assert len(mentions.book()) == mentions.MOST and mentions.of(ANSWER) == []
    file.write_text("[", encoding="utf-8")
    assert mentions.of(ANSWER) == []


def test_opening_hours_are_worked_out_when_read(file):
    mentions.remember(ANSWER, [{**BAR, "hours": "24/7"}, {**TOFA, "hours": "ask at the bar"}], "Europe/Lisbon")
    bar, tofa = mentions.of(ANSWER)
    assert bar["open"] is True and bar["hours"] == "Open day and night" and tofa["hours"] == "ask at the bar"
    assert next(iter(mentions.book().values()))[0]["hours"] == "24/7"


def test_the_window_gets_them_now_later_and_while_nines_is_off(file, tmp_path):
    world = make_world(tmp_path)
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    desk = _desk(world, data)

    async def answer(uid, text, images=None):
        mentions.remember(ANSWER, [TOFA, BAR])
        await world.storage.add_conversation_turns(uid, text, ANSWER)
        return ANSWER
    desk.agent.ask = answer
    assert [p["name"] for p in ask(desk, "ask", text="Where to?")["data"]["places"]] == ["Bar", "Café Tofa"]
    turns = ask(desk, "conversation")["data"]["turns"]
    assert [len(t["places"]) for t in turns] == [0, 2]
    json.dumps(turns)


def test_saved_conversation_has_them(tmp_path):
    import sqlite3
    _home(tmp_path, "PT")
    con = sqlite3.connect(tmp_path / "nines_companion.db")
    con.execute("INSERT INTO conversation_turns (user_id, role, content, created_at) VALUES (1, 'assistant', ?, 1)", (ANSWER,))
    con.commit()
    con.close()
    mentions.enable(tmp_path / "mentions.json")
    try:
        mentions.remember(ANSWER, [BAR])
    finally:
        mentions.disable()
    assert saved.answer(tmp_path, "conversation", {})["data"]["turns"][0]["places"][0]["name"] == "Bar"


def test_starting_fresh_forgets_them_too(file):
    mentions.remember(ANSWER, [BAR])
    mentions.forget()
    assert mentions.book() == {}


def test_the_shared_channel_never_stores_places():
    source = (QML.parents[1] / "bot.py").read_text(encoding="utf-8")
    assert "mentions." not in re.sub(r"allowed_mentions\.|\.mentions\b", "", source)
