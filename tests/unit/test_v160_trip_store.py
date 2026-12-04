"""NineS 1.6.0: the saved-trips store (services/trip.py), now many trips per traveler.

data/trips.json, version 2: ids, the focus trip, trash and restore, notes, the countdown milestones, the daily
build counter, and moving a version 1 file (one trip per traveler) over without losing anything."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, timedelta

import pytest

from services import trip as trips
from services.trip import Trip

UID = 4242
TODAY = date.today()


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def make(city="Berlin", country="Germany", cc="DE", start=None, end=None, lat=52.52, lon=13.405, **more) -> Trip:
    return Trip(destination=f"{city}, {country}", city=city, country=country, country_code=cc, lat=lat, lon=lon,
                start=start, end=end, **more)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    path = tmp_path / "data" / "trips.json"
    monkeypatch.setattr(trips, "TRIPS_FILE", path)
    return path


def on_disk(store) -> dict:
    return json.loads(store.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- ids, saving, listing
def test_nothing_saved_is_not_an_error(store):
    assert trips.list_trips(UID) == [] and trips.get_trip(UID) is None
    assert trips.find_trip(UID, "berlin") is None and trips.clear_trip(UID) is False
    assert trips.list_saved_threads(UID) == [] and trips.builds_today() == 0
    assert not store.exists()                                    # reading creates no file


def test_a_trip_gets_a_readable_id_once(store):
    saved = trips.save_trip(UID, make(start="2027-03-03", end="2027-03-10", city="Tokyo", country="Japan"))
    assert saved.id == "tokyo-mar-2027"
    again = trips.save_trip(UID, make(start="2027-03-20", end="2027-03-22", city="Tokyo", country="Japan"))
    assert again.id == "tokyo-mar-2027-2"
    undated = trips.save_trip(UID, make(city="São Paulo", country="Brazil"))
    assert undated.id == "sao-paulo"
    odd = trips.save_trip(UID, make(city="東京", country="日本"))
    assert odd.id == "trip"
    saved.start = "2027-04-01"                                   # dates change, the id does not
    assert trips.save_trip(UID, saved).id == "tokyo-mar-2027"
    assert {t.id for t in trips.list_trips(UID)} == {"tokyo-mar-2027", "tokyo-mar-2027-2", "sao-paulo", "trip"}
    assert on_disk(store)["version"] == 2


def test_saving_again_updates_the_same_trip(store):
    trip = trips.save_trip(UID, make(start=day(30), end=day(35)))
    trip.interests = "techno, Cold War history"
    trip.itinerary = "**Day 1** ..."
    trips.save_trip(UID, trip)
    (only,) = trips.list_trips(UID)
    assert only.interests == "techno, Cold War history" and only.itinerary.startswith("**Day 1**")
    assert only.created_at <= only.updated_at


def test_trips_are_listed_now_then_upcoming_then_undated_then_past(store):
    trips.save_trip(UID, make(city="Past", start=day(-20), end=day(-15)))
    trips.save_trip(UID, make(city="Later", start=day(90), end=day(95)))
    trips.save_trip(UID, make(city="Someday"))
    trips.save_trip(UID, make(city="Now", start=day(-1), end=day(2)))
    trips.save_trip(UID, make(city="Soon", start=day(5), end=day(9)))
    trips.save_trip(UID, make(city="Older", start=day(-60), end=day(-50)))
    assert [t.city for t in trips.list_trips(UID)] == ["Now", "Soon", "Later", "Someday", "Past", "Older"]
    assert [t.city for t in trips.list_trips(UID, include_past=False)] == ["Now", "Soon", "Later", "Someday"]
    assert [t.status() for t in trips.list_trips(UID)] == ["now", "upcoming", "upcoming", "undated", "past", "past"]


def test_other_travelers_trips_are_their_own(store):
    trips.save_trip(UID, make(city="Mine", start=day(5), end=day(6)))
    trips.save_trip(7, make(city="Theirs", start=day(5), end=day(6)))
    assert [t.city for t in trips.list_trips(UID)] == ["Mine"] and trips.get_trip(7).city == "Theirs"


# ---------------------------------------------------------------- the focus trip
def test_the_focus_trip_is_the_one_last_saved_or_picked(store):
    soon = trips.save_trip(UID, make(city="Soon", start=day(5), end=day(9)))
    later = trips.save_trip(UID, make(city="Later", start=day(90), end=day(95)))
    assert trips.get_trip(UID).id == later.id                    # the one just saved
    assert trips.select_trip(UID, soon.id) and trips.get_trip(UID).id == soon.id
    assert trips.select_trip(UID, "no-such-trip") is False
    quiet = trips.save_trip(UID, make(city="Quiet", start=day(40), end=day(41)), select=False)
    assert trips.get_trip(UID).id == soon.id and quiet.id


def test_a_finished_focus_trip_gives_way_to_what_is_next(store):
    trips.save_trip(UID, make(city="Next", start=day(10), end=day(12)))
    trips.save_trip(UID, make(city="Done", start=day(-9), end=day(-3)))       # saved last, but it is over
    assert trips.get_trip(UID).city == "Next"
    trips.save_trip(UID, make(city="JustBack", start=day(-5), end=day(-1)))   # ended yesterday: still the focus
    assert trips.get_trip(UID).city == "JustBack"


def test_with_only_past_trips_the_latest_one_is_shown(store):
    trips.save_trip(UID, make(city="Older", start=day(-60), end=day(-50)))
    trips.save_trip(UID, make(city="Newer", start=day(-20), end=day(-15)), select=False)
    assert trips.get_trip(UID).city == "Newer"


def test_find_a_trip_by_what_it_is_called(store):
    tokyo = trips.save_trip(UID, make(city="Tokyo", country="Japan", start="2027-03-03", end="2027-03-10"))
    trips.save_trip(UID, make(city="Berlin", start=day(-40), end=day(-34)))
    berlin2 = trips.save_trip(UID, make(city="Berlin", start=day(20), end=day(24)))
    assert trips.find_trip(UID, "tokyo-mar-2027").id == tokyo.id
    assert trips.find_trip(UID, "Tokyo").id == tokyo.id and trips.find_trip(UID, "  JAPAN ").id == tokyo.id
    assert trips.find_trip(UID, "berlin").id == berlin2.id       # two Berlins: the one that is not over
    trips.save_trip(UID, make(city="Berlin", start=day(60), end=day(62)))
    assert trips.find_trip(UID, "berlin") is None                # now it is really unclear
    assert trips.find_trip(UID, "") is None and trips.find_trip(UID, None) is None
    assert trips.find_trip(UID, "paris") is None


# ---------------------------------------------------------------- removing, restoring, the limit
def test_remove_goes_to_the_trash_and_restore_brings_it_back(store):
    a = trips.save_trip(UID, make(city="A", start=day(5), end=day(6)))
    b = trips.save_trip(UID, make(city="B", start=day(15), end=day(16)))
    removed = trips.remove_trip(UID, b.id)
    assert removed.city == "B" and [t.city for t in trips.list_trips(UID)] == ["A"]
    assert trips.get_trip(UID).id == a.id                        # the focus moved on
    assert trips.remove_trip(UID, "nope") is None
    back = trips.restore_trip(UID)
    assert back.id == b.id and trips.get_trip(UID).id == b.id
    assert trips.restore_trip(UID) is None                       # the trash is empty again


def test_clear_trip_removes_the_focus_trip_but_keeps_it_restorable(store):
    trips.save_trip(UID, make(city="Keep", start=day(5), end=day(6)))
    trips.save_trip(UID, make(city="Drop", start=day(15), end=day(16)))
    assert trips.clear_trip(UID) is True
    assert [t.city for t in trips.list_trips(UID)] == ["Keep"]
    assert trips.restore_trip(UID).city == "Drop"


def test_the_trash_keeps_only_the_newest(store, monkeypatch):
    monkeypatch.setattr(trips, "MAX_TRASH", 3)
    for i in range(5):
        trip = trips.save_trip(UID, make(city=f"City{i}", start=day(5 + i), end=day(6 + i)))
        trips.remove_trip(UID, trip.id)
    assert [e["trip"]["city"] for e in on_disk(store)["trash"][str(UID)]] == ["City2", "City3", "City4"]


def test_a_full_list_makes_room_by_binning_the_oldest_finished_trip(store, monkeypatch):
    monkeypatch.setattr(trips, "MAX_TRIPS", 3)
    trips.save_trip(UID, make(city="OldestDone", start=day(-90), end=day(-80)))
    trips.save_trip(UID, make(city="Done", start=day(-30), end=day(-20)))
    trips.save_trip(UID, make(city="Ahead", start=day(10), end=day(12)))
    trips.save_trip(UID, make(city="New", start=day(40), end=day(42)))
    assert sorted(t.city for t in trips.list_trips(UID)) == ["Ahead", "Done", "New"]
    assert on_disk(store)["trash"][str(UID)][0]["trip"]["city"] == "OldestDone"


def test_a_full_list_of_unfinished_trips_refuses_politely(store, monkeypatch):
    monkeypatch.setattr(trips, "MAX_TRIPS", 2)
    a = trips.save_trip(UID, make(city="A", start=day(10), end=day(12)))
    trips.save_trip(UID, make(city="B", start=day(20), end=day(22)))
    with pytest.raises(trips.TripLimit, match="/trip remove"):
        trips.save_trip(UID, make(city="C", start=day(30), end=day(32)))
    assert len(trips.list_trips(UID)) == 2
    assert trips.find_trip(UID, "a").id == a.id                  # the city "A", not every name with an a in it
    a.interests = "still editable"
    assert trips.save_trip(UID, a).interests == "still editable"   # changing a saved one is always fine


# ---------------------------------------------------------------- notes, undo, countdown milestones
def test_notes_are_kept_short_unique_and_capped(store, monkeypatch):
    monkeypatch.setattr(trips, "MAX_NOTES", 3)
    trip = trips.save_trip(UID, make(start=day(30), end=day(33)))
    assert trips.add_note(UID, trip.id, "  book   teamLab tickets ").notes == ["book teamLab tickets"]
    assert trips.add_note(UID, trip.id, "BOOK TEAMLAB TICKETS").notes == ["book teamLab tickets"]
    assert trips.add_note(UID, trip.id, "") is None and trips.add_note(UID, "nope", "x") is None
    for text in ("two", "three", "four"):
        trips.add_note(UID, trip.id, text)
    assert trips.find_trip(UID, trip.id).notes == ["two", "three", "four"]
    assert len(trips.add_note(UID, trip.id, "x" * 1000).notes[-1]) == trips.MAX_NOTE_CHARS


def test_the_previous_itinerary_can_be_swapped_back(store):
    trip = trips.save_trip(UID, make(start=day(30), end=day(33), itinerary="new plan",
                                     previous_itinerary="old plan"))
    assert trips.restore_itinerary(UID, trip.id).itinerary == "old plan"
    assert trips.find_trip(UID, trip.id).previous_itinerary == "new plan"
    plain = trips.save_trip(UID, make(city="Plain", start=day(50), end=day(51), itinerary="only plan"))
    assert trips.restore_itinerary(UID, plain.id) is None and trips.restore_itinerary(UID, "nope") is None


@pytest.mark.parametrize("days_ahead, already", [(40, []), (14, [14]), (10, [14]), (7, [14, 7]), (5, [14, 7]),
                                                 (1, [14, 7, 1]), (0, [14, 7, 1]), (-3, [14, 7, 1])])
def test_milestones_already_reached_when_a_trip_is_saved_post_no_heads_up(store, days_ahead, already):
    trip = trips.save_trip(UID, make(start=day(days_ahead), end=day(days_ahead + 3)))
    assert trip.reminded == already


def test_moving_the_first_day_counts_down_afresh_and_other_edits_do_not(store):
    trip = trips.save_trip(UID, make(start=day(5), end=day(9)))
    assert trip.reminded == [14, 7]
    trip.reminded = [14, 7, 1]
    trip.interests = "food"
    assert trips.save_trip(UID, trip).reminded == [14, 7, 1]       # an ordinary edit keeps what was posted
    trip.start, trip.end = day(60), day(64)
    assert trips.save_trip(UID, trip).reminded == []               # moved far out: all three will come
    assert trips.save_trip(UID, make(city="Someday")).reminded == []


def test_the_daily_build_counter_forgets_other_days(store):
    assert trips.builds_today() == 0
    trips.note_build()
    trips.note_build()
    assert trips.builds_today() == 2
    data = on_disk(store)
    data["builds"] = {"2020-01-01": 9}
    store.write_text(json.dumps(data), encoding="utf-8")
    assert trips.builds_today() == 0
    trips.note_build()
    assert on_disk(store)["builds"] == {TODAY.isoformat(): 1}


# ---------------------------------------------------------------- what a Trip says about itself
def test_status_and_countdown_words():
    today = date(2026, 11, 26)
    assert make(start="2027-03-03", end="2027-03-10").countdown(today) == "in 97 days"
    assert make(start="2026-11-27", end="2026-11-30").countdown(today) == "tomorrow"
    assert make(start="2026-11-26", end="2026-11-30").countdown(today) == "starts today"
    assert make(start="2026-11-25", end="2026-12-01").countdown(today) == "day 2 of 7"
    assert make(start="2026-11-13", end="2026-11-19").countdown(today) == "ended 7 days ago"
    assert make(start="2026-11-20", end="2026-11-25").countdown(today) == "ended yesterday"
    assert make().countdown(today) == "dates not set" and make().status(today) == "undated"
    assert make(start="2026-11-20").status(today) == "now"          # started, open end
    assert make(start="2026-09-01").status(today) == "past"         # ... but not for ever
    assert make(start="2027-03-03").days_until(today) == 97 and make().days_until(today) is None


def test_titles_read_well():
    assert make(city="Tokyo", country="Japan").title() == "Tokyo, Japan"
    typed = Trip(destination="tokyo", city="Tokyo", country="Japan", country_code="JP", lat=1, lon=1)
    assert typed.title() == "Tokyo, Japan"
    more = Trip(destination="Shibuya, Tokyo", city="Tokyo", country="Japan", country_code="JP", lat=1, lon=1)
    assert more.title() == "Shibuya, Tokyo"
    lower = Trip(destination="amalfi coast", city="Unknown City", country="Italy", country_code="IT", lat=1, lon=1)
    assert lower.title() == "Amalfi Coast"


def test_a_trip_from_json_forgives_what_it_does_not_know():
    raw = asdict(make(start="2027-03-03", end="2027-03-10"))
    raw.update({"added_in_a_later_version": 1, "notes": None, "reminded": [14, "x", True], "end": "not-a-date",
                "lat": "52.5"})
    trip = Trip.from_dict(raw)
    assert trip.notes == [] and trip.reminded == [14] and trip.end is None and trip.lat == 52.5
    assert trip.start == "2027-03-03"
    for bad in (None, [], "berlin", {"destination": "No coordinates"}, {**raw, "lat": "north"}):
        with pytest.raises(ValueError):
            Trip.from_dict(bad)


# ---------------------------------------------------------------- on a trip, here, now
def test_on_a_trip_means_there_and_then():
    berlin = make(start="2026-11-13", end="2026-11-19")
    here = (52.50, 13.40)
    assert trips.is_on_trip(berlin, *here, today=date(2026, 11, 14))
    assert trips.is_on_trip(berlin, *here, today=date(2026, 11, 12))          # arrived a day early
    assert trips.is_on_trip(berlin, *here, today=date(2026, 11, 20))          # a day of slack for time zones
    assert not trips.is_on_trip(berlin, *here, today=date(2026, 11, 22))      # over
    assert not trips.is_on_trip(berlin, *here, today=date(2026, 9, 1))        # months away: not "on" it yet
    assert not trips.is_on_trip(berlin, 47.6, -122.3, today=date(2026, 11, 14))   # in Seattle
    assert not trips.is_on_trip(berlin, 0.0, 0.0, today=date(2026, 11, 14))   # no GPS fix
    assert not trips.is_on_trip(None, *here) and not trips.is_on_trip(berlin, None, None)
    assert trips.is_on_trip(make(), *here, today=date(2026, 11, 14))          # no dates: being there is enough


def test_the_trip_you_are_on_is_found_whichever_trip_is_the_focus(store):
    trips.save_trip(UID, make(city="Berlin", start=day(-1), end=day(3)))
    trips.save_trip(UID, make(city="Tokyo", country="Japan", cc="JP", lat=35.68, lon=139.76,
                              start=day(90), end=day(97)))                     # planned later: the focus
    assert trips.get_trip(UID).city == "Tokyo"
    assert trips.active_trip_here(UID, 52.50, 13.40).city == "Berlin"
    assert trips.active_trip_here(UID, 35.68, 139.76) is None                  # Tokyo is months away
    assert trips.active_trip_here(UID, 47.6, -122.3) is None
    assert trips.active_trip_here(UID, None, None) is None


# ---------------------------------------------------------------- the old file, and a damaged one
V1_TRIP = {"destination": "Berlin, Germany", "city": "Berlin", "country": "Germany", "country_code": "DE",
           "lat": 52.52, "lon": 13.405, "start": "2026-11-13", "end": "2026-11-19", "interests": "techno",
           "itinerary": "**Fri Nov 13** ...", "searched": ["top sights"], "places": [{"name": "Tresor"}],
           "created_at": 1.0, "updated_at": 2.0}


def test_a_version_1_file_moves_over_whole_and_keeps_a_copy(store):
    store.parent.mkdir(parents=True)
    old = {str(UID): V1_TRIP, "saved_threads": {str(UID): [{"name": "Berlin", "thread_id": 1, "url": "u"}]}}
    store.write_text(json.dumps(old), encoding="utf-8")
    trip = trips.get_trip(UID)
    assert trip.id == "berlin-nov-2026" and trip.itinerary == "**Fri Nov 13** ..." and trip.places == [{"name": "Tresor"}]
    data = on_disk(store)
    assert data["version"] == 2 and str(UID) not in data and data["selected"][str(UID)] == "berlin-nov-2026"
    assert trips.list_saved_threads(UID)[0]["name"] == "Berlin"
    assert json.loads((store.parent / "trips.v1.bak.json").read_text(encoding="utf-8")) == old
    assert len(trips.list_trips(UID)) == 1                        # reading twice does not copy it twice


def test_a_trip_an_older_nines_wrote_after_a_rollback_is_picked_up(store):
    trips.save_trip(UID, make(city="Tokyo", country="Japan", start=day(90), end=day(97)))
    data = on_disk(store)
    data[str(UID)] = V1_TRIP                                      # what 1.4.0's save_trip would add
    store.write_text(json.dumps(data), encoding="utf-8")
    assert sorted(t.city for t in trips.list_trips(UID)) == ["Berlin", "Tokyo"]
    assert str(UID) not in on_disk(store)
    assert trips.get_trip(UID).city == "Tokyo"                    # the focus is not hijacked


def test_an_older_nines_reads_a_version_2_file_as_no_trip(store):
    trips.save_trip(UID, make(start=day(30), end=day(33)))
    assert on_disk(store).get(str(UID)) is None                   # all 1.4.0 does: _read(file).get(str(user_id))


def test_a_damaged_file_is_set_aside_not_overwritten(store):
    store.parent.mkdir(parents=True)
    store.write_text("{ this is not json", encoding="utf-8")
    assert trips.list_trips(UID) == []
    (aside,) = list(store.parent.glob("trips.unreadable-*.json"))
    assert aside.read_text(encoding="utf-8") == "{ this is not json"
    trips.save_trip(UID, make(start=day(30), end=day(33)))        # and life goes on with a new file
    assert len(trips.list_trips(UID)) == 1


def test_one_unreadable_entry_does_not_hide_the_others_and_is_not_deleted(store):
    trips.save_trip(UID, make(city="Good", start=day(30), end=day(33)))
    data = on_disk(store)
    data["trips"][str(UID)].append({"id": "from-the-future", "shape": "unknown"})
    store.write_text(json.dumps(data), encoding="utf-8")
    assert [t.city for t in trips.list_trips(UID)] == ["Good"]
    trips.save_trip(UID, make(city="Another", start=day(40), end=day(43)))
    assert {"id": "from-the-future", "shape": "unknown"} in on_disk(store)["trips"][str(UID)]


def test_saved_threads_still_work(store):
    trips.add_saved_thread(UID, "✈️ Berlin · Nov 13–19", 123, "https://discord.test/thread")
    (item,) = trips.list_saved_threads(UID)
    assert item["name"] == "✈️ Berlin · Nov 13–19" and item["thread_id"] == 123 and item["saved_at"] > 0
    assert trips.list_saved_threads(7) == []
