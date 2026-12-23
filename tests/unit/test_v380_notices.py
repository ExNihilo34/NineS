"""NineS 3.8.0: the message center: what NineS said by itself is kept for the desktop program."""
import json

import pytest

from services import notices


@pytest.fixture
def kept(tmp_path):
    notices.enable(tmp_path / "notices.json")
    yield tmp_path / "notices.json"
    notices.disable()


def test_nothing_is_written_until_it_is_switched_on(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    notices.disable()
    notices.add("hello")
    assert notices.latest() == [] and notices.unread()["count"] == 0 and list(tmp_path.iterdir()) == []


def test_messages_are_kept_newest_first_and_new_until_seen(kept):
    notices.add("☀️ **Morning Brief — Pike Place, Seattle**\nTake a jacket.", now=100)
    notices.add("NineS v3.8.0 up", now=150)                             # said at every start: no news
    notices.add("📶 Your phone is back.", now=200)
    notices.add("📶 Your phone is back.", now=201)                      # the same again is not kept twice
    rows = notices.latest()
    assert [n["title"] for n in rows] == ["Your phone is back.", "Morning Brief — Pike Place, Seattle"]
    assert rows[1]["text"] == "Take a jacket." and all(n["new"] for n in rows)
    assert notices.unread() == {"count": 2, "title": "Your phone is back.", "at": 200}
    notices.mark_seen(100)                                              # the later one stays new
    assert notices.unread()["count"] == 1
    notices.mark_seen(200)
    notices.mark_seen(50)                                               # never goes back
    assert notices.unread()["count"] == 0


def test_long_first_lines_and_the_limit(kept):
    title, rest = notices.split("word " * 60)
    assert len(title) <= 90 and title.endswith("…") and rest.startswith("word")
    assert notices.split("")[0] == "From NineS" and notices.split("🧳 **12 days to go**")[0] == "12 days to go"
    for n in range(notices.KEEP + 5):
        notices.add(f"message {n}", now=1000 + n)
    assert len(notices.latest()) == notices.KEEP and notices.latest()[0]["title"] == f"message {notices.KEEP + 4}"


def test_a_damaged_file_starts_over(kept):
    for bad in ("{", "[]", '{"notices": 5}', '{"notices": [{"text": "x"}, 7], "seen": null}'):
        kept.write_text(bad, encoding="utf-8")
        assert notices.latest() == []
    notices.add("fine again")
    assert json.loads(kept.read_text(encoding="utf-8"))["notices"][0]["text"] == "fine again"


def test_the_window_can_read_them_while_nines_is_off(kept):
    from desktop import saved
    notices.add("🧳 **Lisbon in 7 days**\nPack.", now=5)
    notices.disable()
    assert saved.answer(kept.parent, "notices", {})["notices"][0]["title"] == "Lisbon in 7 days"
