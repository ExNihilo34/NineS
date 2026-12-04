"""NineS 1.6.0: what the database knows near a place the traveler is not in right now.

`get_stops_near`, `get_journal_entries_near` and `get_visits_near` answer "what did I do in Munich?" from the GPS
log, the recorded stops and the journal, wherever the phone is now."""

from __future__ import annotations

import asyncio
import sqlite3

from services.storage import CompanionStorage

UID = 42
OTHER = 7
MUNICH = (48.137, 11.575)            # Marienplatz
SCHWABING = (48.160, 11.586)         # about 2.7 km north of it
COLOGNE = (50.938, 6.960)
DAY = 86400.0
T0 = 1_795_000_000.0                 # a fixed moment in Nov 2026


def run(coro):
    return asyncio.run(coro)


def make(tmp_path) -> CompanionStorage:
    storage = CompanionStorage(tmp_path / "near.db")
    run(storage.init_db())
    return storage


def add_point(storage, user, where, ts):
    with sqlite3.connect(storage.db_path) as db:
        db.execute("INSERT INTO location_history (user_id, latitude, longitude, neighborhood, city, country, "
                   "source, recorded_at) VALUES (?, ?, ?, '', '', '', 'gps', ?)", (user, where[0], where[1], ts))


def add_stop(storage, user, where, arrived, minutes=60.0, neighborhood="Altstadt", city="Munich"):
    with sqlite3.connect(storage.db_path) as db:
        db.execute("INSERT INTO trip_stops (user_id, latitude, longitude, neighborhood, city, country, country_code, "
                   "formatted_address, arrived_at, last_seen_at, duration_minutes) "
                   "VALUES (?, ?, ?, ?, ?, 'Germany', 'DE', '', ?, ?, ?)",
                   (user, where[0], where[1], neighborhood, city, arrived, arrived + minutes * 60, minutes))


def test_stops_near_a_place_newest_first_and_only_that_user(tmp_path):
    storage = make(tmp_path)
    add_stop(storage, UID, MUNICH, T0, neighborhood="Altstadt")
    add_stop(storage, UID, SCHWABING, T0 + 3600, neighborhood="Schwabing")
    add_stop(storage, UID, COLOGNE, T0 + 7200, neighborhood="Altstadt-Nord", city="Cologne")
    add_stop(storage, OTHER, MUNICH, T0 + 100)
    near = run(storage.get_stops_near(UID, *MUNICH, radius_m=8000))
    assert [s.neighborhood for s in near] == ["Schwabing", "Altstadt"]
    assert all(s.user_id == UID for s in near)
    assert [s.neighborhood for s in run(storage.get_stops_near(UID, *MUNICH, radius_m=1000))] == ["Altstadt"]
    assert len(run(storage.get_stops_near(UID, *MUNICH, radius_m=8000, limit=1))) == 1
    assert run(storage.get_stops_near(UID, 35.68, 139.76, radius_m=8000)) == []      # never been to Tokyo


def test_journal_entries_near_a_place_skip_digests_and_unlocated_notes(tmp_path):
    storage = make(tmp_path)

    async def fill():
        await storage.add_journal_entry(UID, "note", "Hofbräuhaus", "Great pretzels", latitude=MUNICH[0],
                                        longitude=MUNICH[1], city="Munich", rating=5, created_at=T0)
        await storage.add_journal_entry(UID, "photo", "English Garden", "Surfers!", latitude=SCHWABING[0],
                                        longitude=SCHWABING[1], city="Munich", created_at=T0 + 3600)
        await storage.add_journal_entry(UID, "digest", "Day digest — Munich", "A long day", latitude=MUNICH[0],
                                        longitude=MUNICH[1], city="Munich", created_at=T0 + 7200)
        await storage.add_journal_entry(UID, "note", "No GPS", "Written on the plane", created_at=T0 + 9000)
        await storage.add_journal_entry(UID, "note", "Dom", "Tall", latitude=COLOGNE[0], longitude=COLOGNE[1],
                                        city="Cologne", created_at=T0 + 9900)
        return (await storage.get_journal_entries_near(UID, *MUNICH, radius_m=8000),
                await storage.get_journal_entries_near(UID, *MUNICH, radius_m=8000, include_digests=True))

    plain, with_digests = run(fill())
    assert [e.title for e in plain] == ["English Garden", "Hofbräuhaus"]
    assert plain[1].created_at == T0 and plain[1].rating == 5           # back-dated as asked
    assert [e.title for e in with_digests] == ["Day digest — Munich", "English Garden", "Hofbräuhaus"]


def test_a_journal_entry_without_created_at_is_stamped_now(tmp_path):
    import time
    storage = make(tmp_path)
    before = time.time()
    entry = run(storage.add_journal_entry(UID, "note", "Now", "As before 1.6.0"))
    assert before <= entry.created_at <= time.time()


def test_visits_are_split_by_long_gaps_and_come_newest_first(tmp_path):
    storage = make(tmp_path)
    for hour in range(0, 40, 2):                                 # first visit: about a day and a half
        add_point(storage, UID, MUNICH, T0 + hour * 3600)
    for hour in range(0, 6):                                     # second visit, 10 days later
        add_point(storage, UID, SCHWABING, T0 + 10 * DAY + hour * 3600)
    add_point(storage, UID, COLOGNE, T0 + 5 * DAY)               # elsewhere in between
    add_point(storage, OTHER, MUNICH, T0 + 20 * DAY)             # someone else
    visits = run(storage.get_visits_near(UID, *MUNICH, radius_m=8000))
    assert len(visits) == 2
    newest, oldest = visits
    assert newest["first_ts"] == T0 + 10 * DAY and newest["last_ts"] == T0 + 10 * DAY + 5 * 3600
    assert newest["points"] == 6
    assert oldest["first_ts"] == T0 and oldest["last_ts"] == T0 + 38 * 3600 and oldest["points"] == 20
    assert run(storage.get_visits_near(UID, *MUNICH, radius_m=8000, limit=1)) == [newest]
    assert run(storage.get_visits_near(UID, 35.68, 139.76, radius_m=8000)) == []


def test_visits_still_exist_from_stops_after_the_gps_log_was_pruned(tmp_path):
    storage = make(tmp_path)
    add_stop(storage, UID, MUNICH, T0, minutes=90)
    add_stop(storage, UID, SCHWABING, T0 + 5 * 3600, minutes=30)
    (visit,) = run(storage.get_visits_near(UID, *MUNICH, radius_m=8000))
    assert visit == {"first_ts": T0, "last_ts": T0 + 5 * 3600 + 30 * 60, "points": 0, "stops": 2}


def test_the_search_box_survives_the_poles_and_the_date_line(tmp_path):
    storage = make(tmp_path)
    add_stop(storage, UID, (89.9, 10.0), T0, city="North Pole")
    add_stop(storage, UID, (-17.7, 178.0), T0, city="Fiji")
    assert [s.city for s in run(storage.get_stops_near(UID, 89.95, -170.0, radius_m=50_000))] == ["North Pole"]
    assert [s.city for s in run(storage.get_stops_near(UID, -17.7, 178.05, radius_m=20_000))] == ["Fiji"]
