"""NineS 1.6.0: the background loop's part of the trip planner and of "other places".

* countdown heads-ups: one note per milestone (14 / 7 / 1 days before), never a repeat, also without a
  GPS fix, only in the daytime, and silent when the milestone cannot be ticked off;
* `place_digest`: the journal digest of an earlier visit to a place the phone is not at now.

Offline and deterministic: a temp SQLite file, a temp trips file, a fake model, a frozen clock."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from services import trip as trips
from services import updates as updates_module
from services.places import PlaceFocus
from services.storage import CompanionStorage
from services.trip import Trip
from services.updates import UpdateScheduler

UID = 4242
MUNICH = (48.137, 11.575)
SEATTLE = (47.6062, -122.3321)


def run(coro):
    return asyncio.run(coro)


class FrozenClock(datetime):
    """datetime.now() at a fixed local hour of today, in whatever zone is asked for."""

    hour_now = 12

    @classmethod
    def now(cls, tz=None):
        real = datetime.now(tz)
        return real.replace(hour=cls.hour_now, minute=0, second=0, microsecond=0)


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "data" / "trips.json")
    monkeypatch.setattr(trips, "get_setting", lambda key, default=None: default)
    monkeypatch.setattr(updates_module, "get_setting", lambda key, default=None: default)
    FrozenClock.hour_now = 12
    monkeypatch.setattr(updates_module, "datetime", FrozenClock)


class FakeModel:
    name = "Fake"

    def __init__(self, text="A fine day in Munich."):
        self.text = text
        self.calls: list[dict] = []

    async def generate(self, prompt, **kw):
        self.calls.append({"prompt": prompt, **kw})
        return self.text


class FakeWeather:
    def __init__(self):
        self.asked: list[tuple[float, float]] = []

    async def get_local_weather(self, lat, lon):
        self.asked.append((lat, lon))
        return SimpleNamespace(timezone="Europe/Berlin" if lon > 0 else "America/Los_Angeles")


def make_scheduler(tmp_path, model=None):
    storage = CompanionStorage(tmp_path / "nines.db")
    run(storage.init_db())
    posts: list[str] = []
    facts: list[str] = []

    async def announce(text):
        posts.append(text)

    async def trip_facts(trip):
        facts.append(trip.id)
        return None, None

    agent = SimpleNamespace(
        _client=model, weather_currency=FakeWeather(), system_prompt=lambda: "system",
        trips=SimpleNamespace(trip_facts=trip_facts),
    )
    scheduler = UpdateScheduler(agent, storage, cfg=SimpleNamespace(), announce=announce)
    return scheduler, storage, posts


def save(city="Tokyo", in_days=7, length=5, **more) -> Trip:
    start = date.today() + timedelta(days=in_days)
    trip = Trip(destination=f"{city}, Japan", city=city, country="Japan", country_code="JP", lat=35.68, lon=139.65,
                start=start.isoformat(), end=(start + timedelta(days=length)).isoformat(), **more)
    return trips.save_trip(UID, trip)


def unmark(trip: Trip, keep=()) -> None:
    """Saving a trip ticks off the milestones that are already behind it; put some back for the test."""
    assert trips.update_trip(UID, trip.id, reminded=list(keep)) is not None


# =========================================================================== countdown heads-ups
def test_a_trip_saved_inside_a_milestone_does_not_get_that_note(tmp_path):
    scheduler, _storage, posts = make_scheduler(tmp_path)
    trip = save(in_days=7)
    assert 7 in trips.find_trip(UID, trip.id).reminded          # ticked off when it was saved
    run(scheduler._trip_heads_up(UID, None))
    assert posts == []


def test_one_note_per_milestone_and_never_a_repeat(tmp_path):
    scheduler, _storage, posts = make_scheduler(tmp_path)
    trip = save(in_days=7)
    unmark(trip, keep=[14])
    run(scheduler._trip_heads_up(UID, None))
    assert len(posts) == 1 and "7 days to Tokyo" in posts[0]
    assert sorted(trips.find_trip(UID, trip.id).reminded) == [7, 14]
    for _ in range(3):
        run(scheduler._trip_heads_up(UID, None))
    assert len(posts) == 1


def test_a_new_scheduler_after_a_restart_does_not_repeat_the_note(tmp_path):
    scheduler, _storage, posts = make_scheduler(tmp_path)
    trip = save(in_days=1)
    unmark(trip, keep=[14, 7])
    run(scheduler._trip_heads_up(UID, None))
    assert len(posts) == 1 and posts[0].startswith("🧳 **Tomorrow: Tokyo**")
    again, _s, posts_again = make_scheduler(tmp_path)            # the file remembers, not only the memory
    run(again._trip_heads_up(UID, None))
    assert posts_again == []


def test_missed_milestones_collapse_into_one_note(tmp_path):
    scheduler, _storage, posts = make_scheduler(tmp_path)
    trip = save(in_days=5)
    unmark(trip)                                                 # neither 14 nor 7 was posted (PC was off)
    run(scheduler._trip_heads_up(UID, None))
    assert len(posts) == 1 and "5 days to Tokyo" in posts[0]
    assert sorted(trips.find_trip(UID, trip.id).reminded) == [7, 14]


def test_no_note_when_the_milestone_cannot_be_ticked_off(tmp_path, monkeypatch):
    scheduler, _storage, posts = make_scheduler(tmp_path)
    trip = save(in_days=7)
    unmark(trip, keep=[14])
    monkeypatch.setattr(updates_module, "mark_reminded", lambda *a, **k: False)
    for _ in range(3):
        run(scheduler._trip_heads_up(UID, None))
    assert posts == []                                           # silent, and no retry storm either
    assert (trip.id, 7) in scheduler._heads_up_sent


def test_notes_only_in_the_daytime(tmp_path):
    scheduler, _storage, posts = make_scheduler(tmp_path)
    unmark(save(in_days=7), keep=[14])
    for hour in (0, 3, 8, 21, 23):
        FrozenClock.hour_now = hour
        run(scheduler._trip_heads_up(UID, None))
    assert posts == []
    FrozenClock.hour_now = 9
    run(scheduler._trip_heads_up(UID, None))
    assert len(posts) == 1


def test_one_trip_per_tick_and_past_or_undated_trips_never(tmp_path):
    scheduler, _storage, posts = make_scheduler(tmp_path)
    first = save(city="Tokyo", in_days=7)
    second = save(city="Osaka", in_days=14)
    unmark(first, keep=[14])
    unmark(second)
    trips.save_trip(UID, Trip(destination="Kyoto, Japan", city="Kyoto", country="Japan", country_code="JP",
                              lat=35.0, lon=135.7))               # no dates
    run(scheduler._trip_heads_up(UID, None))
    assert len(posts) == 1
    run(scheduler._trip_heads_up(UID, None))
    assert len(posts) == 2 and {p.split("**")[1] for p in posts} == {"7 days to Tokyo", "14 days to Osaka"}
    run(scheduler._trip_heads_up(UID, None))
    assert len(posts) == 2


def test_the_tick_posts_a_heads_up_without_any_gps_fix(tmp_path):
    scheduler, _storage, posts = make_scheduler(tmp_path)
    unmark(save(in_days=14))
    run(scheduler._tick_user(UID, {}))                           # no location was ever reported
    assert len(posts) == 1 and "14 days to Tokyo" in posts[0]


def test_the_setting_switches_the_heads_ups_off(tmp_path, monkeypatch):
    scheduler, _storage, posts = make_scheduler(tmp_path)
    unmark(save(in_days=14))
    monkeypatch.setattr(updates_module, "get_setting",
                        lambda key, default=None: False if key == "trip_reminders" else default)
    run(scheduler._tick_user(UID, {}))
    assert posts == []


def test_a_broken_heads_up_never_stops_the_rest_of_the_tick(tmp_path, monkeypatch):
    scheduler, _storage, posts = make_scheduler(tmp_path)

    async def boom(uid, state):
        raise RuntimeError("trips file on fire")

    monkeypatch.setattr(scheduler, "_trip_heads_up", boom)
    run(scheduler._tick_user(UID, {}))                           # must not raise
    assert posts == []


# =========================================================================== the digest of a place
def focus() -> PlaceFocus:
    return PlaceFocus(query="munich", label="Munich, Germany", lat=MUNICH[0], lon=MUNICH[1], scope="city",
                      radius_m=9000, city="Munich", country="Germany", country_code="DE")


def add_stop(storage, where, arrived, minutes=90.0, neighborhood="Altstadt", city="Munich"):
    with sqlite3.connect(storage.db_path) as db:
        db.execute("INSERT INTO trip_stops (user_id, latitude, longitude, neighborhood, city, country, country_code, "
                   "formatted_address, arrived_at, last_seen_at, duration_minutes) "
                   "VALUES (?, ?, ?, ?, ?, 'Germany', 'DE', '', ?, ?, ?)",
                   (UID, where[0], where[1], neighborhood, city, arrived, arrived + minutes * 60, minutes))


def test_place_digest_says_so_when_there_was_no_visit(tmp_path):
    model = FakeModel()
    scheduler, _storage, _posts = make_scheduler(tmp_path, model)
    text = run(scheduler.place_digest(UID, focus()))
    assert "nothing on record" in text and "Munich, Germany" in text
    assert model.calls == []


def test_place_digest_covers_the_last_visit_and_files_it_there(tmp_path):
    model = FakeModel("We walked the Altstadt and ate pretzels.")
    scheduler, storage, _posts = make_scheduler(tmp_path, model)
    visit = time.time() - 6 * 86400
    add_stop(storage, MUNICH, visit)
    add_stop(storage, (48.160, 11.586), visit + 3 * 3600, neighborhood="Schwabing")
    add_stop(storage, SEATTLE, time.time() - 3600, neighborhood="Belltown", city="Seattle")
    run(storage.add_journal_entry(user_id=UID, entry_type="note", title="Viktualienmarkt", body="Best pretzel yet",
                                  latitude=MUNICH[0], longitude=MUNICH[1], city="Munich", country="Germany",
                                  country_code="DE", created_at=visit + 1800))
    text = run(scheduler.place_digest(UID, focus()))
    assert text.startswith("📓 **Journal digest — Munich, Germany**")
    assert "We walked the Altstadt" in text and "Saved to your Travel Journal" in text
    prompt = model.calls[0]["prompt"]
    assert "Altstadt" in prompt and "Schwabing" in prompt and "Best pretzel yet" in prompt
    assert "Belltown" not in prompt                              # today's stop at home is not part of it
    digests = [e for e in run(storage.get_journal_entries(UID, limit=50)) if e.entry_type == "digest"]
    assert len(digests) == 1
    saved = digests[0]
    assert saved.city == "Munich" and saved.country_code == "DE" and "Munich, Germany" in saved.title
    assert abs(saved.latitude - MUNICH[0]) < 1e-6
    assert saved.created_at < time.time() - 5 * 86400            # dated at the visit, not today
    assert UID not in scheduler._tz_cache                        # the traveler's own time zone is untouched
    assert scheduler.agent.weather_currency.asked == [MUNICH]


def test_place_digest_for_the_last_days_uses_that_window(tmp_path):
    model = FakeModel()
    scheduler, storage, _posts = make_scheduler(tmp_path, model)
    add_stop(storage, MUNICH, time.time() - 10 * 86400)           # an older visit, outside the window
    add_stop(storage, MUNICH, time.time() - 86400, neighborhood="Haidhausen")
    text = run(scheduler.place_digest(UID, focus(), days=3))
    assert text.startswith("📓 **Journal digest — Munich, Germany**")
    prompt = model.calls[0]["prompt"]
    assert "Haidhausen" in prompt and "Altstadt" not in prompt


def test_place_digest_explains_when_the_model_is_offline(tmp_path):
    scheduler, storage, _posts = make_scheduler(tmp_path, None)
    add_stop(storage, MUNICH, time.time() - 6 * 86400)
    text = run(scheduler.place_digest(UID, focus()))
    assert "couldn't write a digest" in text


def test_the_ordinary_digest_is_unchanged_and_filed_here(tmp_path):
    model = FakeModel("A quiet day at home.")
    scheduler, storage, _posts = make_scheduler(tmp_path, model)
    now = time.time()
    add_stop(storage, SEATTLE, now - 4 * 3600, neighborhood="Belltown", city="Seattle")
    text = run(scheduler.build_digest(UID, now - 86400, now, kind="day"))
    assert text == "A quiet day at home."
    digests = [e for e in run(storage.get_journal_entries(UID, limit=50)) if e.entry_type == "digest"]
    assert len(digests) == 1 and digests[0].created_at >= now - 5
