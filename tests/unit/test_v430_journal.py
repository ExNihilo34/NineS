"""4.3.0: the journal day by day. An entry can be changed or taken out (and put back as it was), and one day's walk is midnight to
midnight on the clock of the place it was in."""
import asyncio
from datetime import datetime, timezone

import pytest

from services.shapes import day_span
from services.storage import CompanionStorage

ME, SOMEBODY = 7, 8


def run(work):
    return asyncio.run(work)


@pytest.fixture
def store(tmp_path):
    storage = CompanionStorage(tmp_path / "book.db")
    run(storage.init_db())
    return storage


def write(store, body="Custard tarts", **more):
    return run(store.add_journal_entry(ME, "note", "Belém", body, latitude=38.69, longitude=-9.21, city="Lisbon", weather_summary="Sun", rating=4,
                                       created_at=1_790_000_000, **more))


def test_an_entry_is_changed_and_the_rest_of_it_stays(store):
    entry = write(store)
    assert run(store.change_journal_entry(ME, entry.id, "Two, with cinnamon", None))
    (now,) = run(store.get_journal_entries(ME))
    assert (now.body, now.rating) == ("Two, with cinnamon", None)
    assert (now.title, now.city, now.weather_summary, now.created_at) == ("Belém", "Lisbon", "Sun", 1_790_000_000)


def test_an_entry_taken_out_comes_back_exactly_as_it_was(store):
    write(store, "Stays")
    entry = write(store, "Goes")
    before = run(store.get_journal_entries(ME))
    assert run(store.move_journal_entry(ME, entry.id))
    assert [e.body for e in run(store.get_journal_entries(ME))] == ["Stays"]
    assert not run(store.move_journal_entry(ME, entry.id)), "it is already out"
    assert run(store.move_journal_entry(ME, entry.id, back=True))
    assert sorted(run(store.get_journal_entries(ME)), key=lambda e: e.id) == sorted(before, key=lambda e: e.id)
    assert not run(store.move_journal_entry(ME, entry.id, back=True)), "nothing is doubled"


def test_a_new_entry_never_takes_the_number_of_one_that_is_out(store):
    entry = write(store)
    run(store.move_journal_entry(ME, entry.id))
    assert write(store, "Later").id != entry.id
    assert run(store.move_journal_entry(ME, entry.id, back=True))
    assert len(run(store.get_journal_entries(ME))) == 2


def test_somebody_elses_entry_is_out_of_reach(store):
    entry = write(store)
    assert not run(store.change_journal_entry(SOMEBODY, entry.id, "Mine now", 1))
    assert not run(store.move_journal_entry(SOMEBODY, entry.id))
    assert run(store.get_journal_entries(ME))[0].body == "Custard tarts"


def test_a_book_from_before_opens_and_keeps_everything(store):
    write(store)
    again = CompanionStorage(store.db_path)
    run(again.init_db())
    run(again.init_db())
    assert len(run(again.get_journal_entries(ME))) == 1


def test_a_day_is_midnight_to_midnight_where_it_happened():
    start, end = day_span("2026-12-24", "Asia/Tokyo")
    assert datetime.fromtimestamp(start, timezone.utc) == datetime(2026, 12, 23, 15, tzinfo=timezone.utc)
    assert end - start == 86400
    start, end = day_span("2026-03-08", "America/New_York")
    assert end - start == 23 * 3600, "the day the clocks go forward"
    assert day_span("2026-12-24", "Not/AZone") == day_span("2026-12-24", "")
    with pytest.raises(ValueError):
        day_span("yesterday", "")


def test_the_window_gets_a_day_and_can_change_the_book(tmp_path, monkeypatch):
    import time
    from tests.unit import test_v300_desk as old
    desk = old.desk.__wrapped__(tmp_path, monkeypatch) if hasattr(old.desk, "__wrapped__") else pytest.skip("no fixture to call")
    now = time.time()
    for i in range(6):
        old.run(old.add_point(desk.world.storage, lat=47.60 + i * 0.01, when=now - 1500 + i * 300))
    days = {datetime.fromtimestamp(now - 1500 + i * 300).strftime("%Y-%m-%d") for i in range(6)}
    walks = [old.ask(desk.desk, "day_trail", date=day)["data"] for day in days]
    assert sum(len(line) for walk in walks for line in walk["lines"]) == 6
    assert not old.ask(desk.desk, "day_trail", date="soon")["ok"]
    entry = old.ask(desk.desk, "journal_add", note="Good ramen")["data"]
    assert old.ask(desk.desk, "journal_edit", id=entry["id"], note="Great ramen", rating=5)["ok"]
    assert [(e["body"], e["rating"]) for e in old.ask(desk.desk, "journal")["data"]["entries"]] == [("Great ramen", 5)]
    assert old.ask(desk.desk, "journal_remove", id=entry["id"])["ok"]
    assert old.ask(desk.desk, "journal")["data"]["entries"] == []
    again = old.ask(desk.desk, "journal_remove", id=entry["id"])
    assert not again["ok"] and "not in the journal" in str(again)
    assert old.ask(desk.desk, "journal_restore", id=entry["id"])["ok"]
    assert len(old.ask(desk.desk, "journal")["data"]["entries"]) == 1
