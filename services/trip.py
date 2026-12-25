"""Trip planning: itineraries for places you're GOING, not just where you are.

Flow for "I'll be in Berlin 11/13-11/19, what should I do?":
  1. route()  - a cheap classifier call decides: new trip / revise itinerary / question / other
  2. plan()   - geocode Berlin, search Google Places THERE for your interests, get the EUR
                rate, the forecast (if within 16 days), web-search events on your dates,
                then Sonnet writes a day-by-day itinerary
  3. the trip is saved (data/trips.json) so follow-ups, /itinerary show and live
     briefings while you're in Berlin all know the plan
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import unicodedata
from dataclasses import asdict, dataclass, field, fields
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from services import bookings, checklist, keeps, spending
from services import today as today_plan
from services import usual as past_weather
from services.live_config import DATA_DIR, _lock, _write, get_setting
from services.location import NearbyPlace, build_directions_url, haversine_meters
from services.websearch import look_up

if TYPE_CHECKING:
    from services.agent import TravelCompanionAgent

logger = logging.getLogger("nines.trip")

TRIPS_FILE = DATA_DIR / "trips.json"
MAX_TRIP_DAYS = 21
MAX_PLACES = 30                    # places of a trip the writer of plans is told about
MAX_PLACE_SEARCHES = 6          # Google Places calls per new itinerary
PLACES_PER_SEARCH = 5
SEARCH_RADIUS_M = 8000          # whole-city radius
ON_TRIP_RADIUS_M = 60_000       # "you're in Berlin now" if within ~37 miles


# ----------------------------------------------------------------------------
# Saved trips (1.6.0: as many trips as you like; data/trips.json, store version 2)
# ----------------------------------------------------------------------------
STORE_VERSION = 2
MAX_TRIPS = 30                  # saved trips per traveler (the trash is not counted)
MAX_TRASH = 20                  # removed trips kept for /trip restore
MAX_NOTES = 20                  # notes kept per trip (the newest)
MAX_NOTE_CHARS = 300
MAX_BUILDS_PER_DAY = 12         # day-by-day itineraries built per day (each one is a long model call)
REMINDER_DAYS = (14, 7, 1)      # countdown heads-ups: days before a trip starts
SAVED_KEY = "saved_threads"
_MONTH_ABBR = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_unreadable_logged: set[str] = set()


class TripLimit(ValueError):
    """Raised by save_trip when the traveler already has MAX_TRIPS trips and none of them is over."""


@dataclass
class Trip:
    destination: str
    city: str
    country: str
    country_code: str
    lat: float
    lon: float
    start: str | None = None      # ISO dates
    end: str | None = None
    interests: str = ""
    itinerary: str = ""
    searched: list[str] = field(default_factory=list)
    places: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = 0.0
    updated_at: float = 0.0
    # --- 1.6.0 ---
    id: str = ""                  # "berlin-nov-2026": given once by save_trip, never changed afterwards
    notes: list[str] = field(default_factory=list)       # the traveler's own notes and to-dos
    reminded: list[int] = field(default_factory=list)    # countdown heads-ups already posted (days before)
    previous_itinerary: str = ""  # the itinerary before the last rebuild (one step of undo)
    todo: list[dict[str, Any]] = field(default_factory=list)    # 3.7.0: the "get ready" list (services/checklist.py)
    bookings: list[dict[str, Any]] = field(default_factory=list)    # 4.6.0: flights, stays, tables (services/bookings.py)
    spent: list[dict[str, Any]] = field(default_factory=list)       # 4.9.0: what it cost (services/spending.py)
    budget: float = 0.0           # in dollars; 0 is none
    been: dict[str, bool] = field(default_factory=dict)  # 4.5.0: stops of the plan ticked by hand (services/today.py)

    @classmethod
    def from_dict(cls, raw: Any) -> "Trip":
        """A saved trip from its JSON form. Unknown keys are ignored and missing optional ones get their
        defaults, so a file written by an older or a newer NineS still loads. ValueError when `raw` is
        not a trip at all."""
        if not isinstance(raw, dict):
            raise ValueError("not a trip")
        known = {f.name for f in fields(cls)}
        try:
            trip = cls(**{k: v for k, v in raw.items() if k in known})
            trip.lat, trip.lon = float(trip.lat), float(trip.lon)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"unreadable trip ({exc})") from None
        for name in ("destination", "city", "country", "country_code", "interests", "itinerary", "id",
                     "previous_itinerary"):
            value = getattr(trip, name)
            setattr(trip, name, value if isinstance(value, str) else ("" if value is None else str(value)))
        for name in ("start", "end"):                     # a date that cannot be read counts as not set
            value = getattr(trip, name)
            try:
                setattr(trip, name, date.fromisoformat(str(value)).isoformat() if value else None)
            except ValueError:
                setattr(trip, name, None)
        trip.todo = checklist.clean(trip.todo)
        trip.been = today_plan.clean(trip.been)
        trip.bookings = bookings.clean(trip.bookings)
        trip.spent = spending.clean(trip.spent)
        trip.budget = spending.number(trip.budget) or 0.0
        trip.searched = [str(x) for x in trip.searched] if isinstance(trip.searched, list) else []
        trip.places = [x for x in trip.places if isinstance(x, dict)] if isinstance(trip.places, list) else []
        trip.notes = [str(x) for x in trip.notes if x] if isinstance(trip.notes, list) else []
        trip.reminded = ([int(x) for x in trip.reminded if isinstance(x, (int, float)) and not isinstance(x, bool)]
                         if isinstance(trip.reminded, list) else [])
        for name in ("created_at", "updated_at"):
            try:
                setattr(trip, name, float(getattr(trip, name) or 0.0))
            except (TypeError, ValueError):
                setattr(trip, name, 0.0)
        return trip

    @property
    def start_date(self) -> date | None:
        return date.fromisoformat(self.start) if self.start else None

    @property
    def end_date(self) -> date | None:
        return date.fromisoformat(self.end) if self.end else None

    def date_label(self) -> str:
        s, e = self.start_date, self.end_date
        if s and e:
            return f"{s:%a %b} {s.day} – {e:%a %b} {e.day}, {e.year}"
        if s:
            return f"from {s:%a %b} {s.day}, {s.year}"
        return "dates not set"

    def is_active(self, today: date | None = None) -> bool:
        today = today or date.today()
        return self.end_date is None or self.end_date >= today

    def day_number(self, today: date | None = None) -> int | None:
        today = today or date.today()
        s, e = self.start_date, self.end_date
        if s and e and s <= today <= e:
            return (today - s).days + 1
        return None

    # --- 1.6.0 ---
    def title(self) -> str:
        """The trip's name in a list: "Berlin, Germany". What the traveler typed is kept when it says
        more than the city ("Shibuya, Tokyo"), tidied when it was typed in lower case."""
        typed = " ".join((self.destination or "").split())
        city = self.city if self.city and self.city != "Unknown City" else ""
        country = self.country if self.country and self.country != "Unknown Country" else ""
        full = ", ".join(x for x in (city, country) if x)
        if full and (not typed or typed.lower() in full.lower()):
            return full
        if typed and typed == typed.lower():
            return typed.title()
        return typed or full or "Trip"

    def days_until(self, today: date | None = None) -> int | None:
        """Days until the first day (0 on the day, negative after it); None when no date is set."""
        s = self.start_date
        return (s - (today or date.today())).days if s else None

    def status(self, today: date | None = None) -> str:
        """"now" (in progress), "upcoming", "past" or "undated"."""
        today = today or date.today()
        s, e = self.start_date, self.end_date
        if s is None and e is None:
            return "undated"
        if s is not None and s > today:
            return "upcoming"
        if e is not None:
            return "past" if e < today else ("now" if s is not None else "upcoming")
        return "now" if (today - s).days < MAX_TRIP_DAYS else "past"       # started, no end date given

    def countdown(self, today: date | None = None) -> str:
        """"in 97 days", "tomorrow", "starts today", "day 2 of 7", "ended 3 days ago", "dates not set"."""
        today = today or date.today()
        state = self.status(today)
        s, e = self.start_date, self.end_date
        if state == "undated":
            return "dates not set"
        if state == "upcoming":
            if s is None:
                return "dates not set"
            d = (s - today).days
            return "tomorrow" if d == 1 else f"in {d} days"
        if state == "now":
            if s == today:
                return "starts today"
            if s is not None and e is not None:
                return f"day {(today - s).days + 1} of {(e - s).days + 1}"
            return "in progress"
        last = e or s
        d = (today - last).days if last else 0
        return "ended yesterday" if d == 1 else f"ended {d} days ago"


def _slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def _new_id(trip: Trip, taken: set[str]) -> str:
    """"berlin-nov-2026" (city, month and year of the first day), "berlin" without dates; "-2", "-3" when
    that name is taken. Plain lower-case letters, digits and dashes, so it is easy to type and to read."""
    city = trip.city if trip.city and trip.city != "Unknown City" else ""
    base = (_slug(city) or _slug(trip.destination) or "trip")[:24].strip("-") or "trip"
    s = trip.start_date
    if s:
        base = f"{base}-{_MONTH_ABBR[s.month - 1]}-{s.year}"
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def _premark_reminders(trip: Trip, today: date | None = None) -> None:
    """A heads-up is for a milestone that is still ahead. The ones already reached when the trip is saved
    (or its first day moves) are ticked off, so saving a trip that starts in 5 days posts no "7 days to go"."""
    d = trip.days_until(today)
    trip.reminded = [] if d is None else [t for t in REMINDER_DAYS if t >= d]


# --- the file -----------------------------------------------------------------------------------
def _read_store() -> dict[str, Any]:
    """trips.json as it is on disk ({} when there is none). A file that exists but is not JSON is set
    aside under another name first, so the next save cannot destroy what was in it. A file that cannot be
    opened right now (locked by another program) raises OSError: better no answer than an overwrite."""
    try:
        text = TRIPS_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    try:
        raw = json.loads(text)
    except ValueError as exc:
        aside = TRIPS_FILE.with_name(f"trips.unreadable-{time.strftime('%Y%m%d-%H%M%S')}.json")
        try:
            TRIPS_FILE.replace(aside)
            logger.error("data/trips.json could not be read (%s); it was set aside as %s and a new one "
                         "is started", exc, aside.name)
        except OSError:
            logger.error("data/trips.json could not be read (%s) and could not be set aside", exc)
            raise OSError("trips.json is unreadable and could not be set aside") from None
        return {}
    return raw if isinstance(raw, dict) else {}


def _load() -> tuple[dict[str, Any], bool]:
    """The store in its version 2 shape, and whether that differs from the file (the caller, who holds
    `_lock`, then saves it). Version 1 kept ONE trip per traveler as a top-level "<user id>" key; any such
    key is moved into the traveler's list. That also heals a file an older NineS wrote into after a
    rollback. Before the first such move the old file is copied to trips.v1.bak.json."""
    raw = _read_store()
    changed = bool(raw) and raw.get("version") != STORE_VERSION
    data: dict[str, Any] = {k: v for k, v in raw.items() if not k.isdigit()}
    data["version"] = STORE_VERSION
    for key in ("trips", "selected", SAVED_KEY, "trash", "builds"):
        if not isinstance(data.get(key), dict):
            changed = changed or key in data
            data[key] = {}
    legacy = {k: v for k, v in raw.items() if k.isdigit()}
    if legacy:
        changed = True
        backup = TRIPS_FILE.with_name("trips.v1.bak.json")
        try:
            if not backup.exists():
                backup.write_bytes(TRIPS_FILE.read_bytes())
        except OSError as exc:
            logger.warning("Could not keep a copy of the old trips file (%s)", exc)
        for uid, item in legacy.items():
            try:
                trip = Trip.from_dict(item)
            except ValueError as exc:
                logger.warning("An old saved trip for %s could not be read and was left out (%s)", uid, exc)
                continue
            bucket = data["trips"].get(uid)
            if not isinstance(bucket, list):
                bucket = data["trips"][uid] = []
            same = [x for x in bucket if isinstance(x, dict)
                    and str(x.get("destination", "")).lower() == trip.destination.lower()
                    and x.get("start") == trip.start and x.get("end") == trip.end]
            if same:
                continue                                   # that trip is already in the list
            trip.id = _new_id(trip, {str(x.get("id")) for x in bucket if isinstance(x, dict)})
            bucket.append(asdict(trip))
            data["selected"].setdefault(uid, trip.id)
            logger.info("Moved the saved trip to %s into the new trips list as '%s'", trip.destination, trip.id)
    for uid, bucket in list(data["trips"].items()):          # every trip has an id
        if not isinstance(bucket, list):
            data["trips"][uid] = []
            changed = True
            continue
        taken = {str(x.get("id")) for x in bucket if isinstance(x, dict) and x.get("id")}
        for item in bucket:
            if isinstance(item, dict) and not item.get("id"):
                try:
                    item["id"] = _new_id(Trip.from_dict(item), taken)
                except ValueError:
                    continue
                taken.add(item["id"])
                changed = True
    return data, changed


def _save(data: dict[str, Any]) -> None:
    """Write the store (the caller holds `_lock`). On Windows another program (a virus scanner, a backup)
    can hold the file for a moment; that is tried again a few times before it counts as a failure."""
    for attempt in range(4):
        try:
            _write(TRIPS_FILE, data)
            return
        except PermissionError:
            if attempt == 3:
                raise
            time.sleep(0.1)


def _load_synced() -> dict[str, Any]:
    """Load, and write back once when the file was in an older shape (the caller holds `_lock`)."""
    data, changed = _load()
    if changed:
        try:
            _save(data)
        except OSError as exc:
            logger.warning("Could not save the migrated trips file (%s); it is migrated again next time", exc)
    return data


def _trips_in(data: dict[str, Any], user_id: int) -> list[Trip]:
    out: list[Trip] = []
    for item in data["trips"].get(str(user_id)) or []:
        try:
            out.append(Trip.from_dict(item))
        except ValueError as exc:
            mark = f"{user_id}:{str(item)[:60]}"
            if mark not in _unreadable_logged:
                _unreadable_logged.add(mark)
                logger.warning("Skipping a saved trip of %s that cannot be read (%s)", user_id, exc)
    return out


def _ordered(trips: list[Trip], today: date | None = None) -> list[Trip]:
    """In progress first, then coming up (soonest first), then trips without dates (newest first), then
    past ones (most recent first)."""
    today = today or date.today()

    def key(t: Trip) -> tuple[int, str, float]:
        state = t.status(today)
        if state == "now":
            return (0, t.start or "", 0.0)
        if state == "upcoming":
            return (1, t.start or t.end or "", 0.0)
        if state == "undated":
            return (2, "", -t.updated_at)
        last = t.end_date or t.start_date
        return (3, "", -float(last.toordinal()) if last else 0.0)

    return sorted(trips, key=key)


# --- reading ------------------------------------------------------------------------------------
def list_trips(user_id: int, include_past: bool = True, today: date | None = None) -> list[Trip]:
    """Every saved trip of the traveler, ordered as _ordered() says. Never raises: [] when the file
    cannot be read right now."""
    try:
        with _lock:
            data = _load_synced()
    except OSError as exc:
        logger.warning("Saved trips are not readable right now (%s)", exc)
        return []
    trips = _ordered(_trips_in(data, user_id), today)
    if not include_past:
        today = today or date.today()
        trips = [t for t in trips if t.status(today) != "past"]
    return trips


def get_trip(user_id: int) -> Trip | None:
    """The trip NineS is "on about" (the focus trip): the one last planned, shown or picked with
    `/trip use`, unless it ended more than a day ago; otherwise the trip in progress, else the next one
    coming up, else one without dates, else the last one. None when nothing is saved."""
    try:
        with _lock:
            data = _load_synced()
    except OSError as exc:
        logger.warning("Saved trips are not readable right now (%s)", exc)
        return None
    trips = _ordered(_trips_in(data, user_id))
    if not trips:
        return None
    chosen = data["selected"].get(str(user_id))
    today = date.today()
    for t in trips:
        if t.id == chosen:
            last = t.end_date
            if last is None or last >= today - timedelta(days=1):
                return t
            break
    return trips[0]


def find_trip(user_id: int, ref: str | None) -> Trip | None:
    """A trip by what the traveler (or the router) called it: its id; else the one trip with that city or
    name; else the one whose id starts with it or whose name contains it (three letters or more). None
    when nothing or more than one fits (of several, a single one that is not over wins)."""
    ref = " ".join((ref or "").lower().split())
    if not ref:
        return None
    trips = list_trips(user_id)
    for t in trips:
        if t.id == ref:
            return t

    def one(found: list[Trip]) -> Trip | None:
        if len(found) == 1:
            return found[0]
        live = [t for t in found if t.status() != "past"]
        return live[0] if len(live) == 1 else None

    exact = [t for t in trips if ref in (t.city.lower(), t.destination.lower(), t.title().lower())]
    if exact:
        return one(exact)
    return one([t for t in trips
                if t.id.startswith(ref)
                or (len(ref) >= 3 and (ref in t.destination.lower() or ref in t.title().lower()))])


def list_saved_threads(user_id: int) -> list[dict[str, Any]]:
    try:
        with _lock:
            data = _load_synced()
    except OSError:
        return []
    items = data[SAVED_KEY].get(str(user_id), [])
    return list(items) if isinstance(items, list) else []


def builds_today() -> int:
    """Itineraries built today (the PC's date), for the daily cap."""
    try:
        with _lock:
            data = _load_synced()
        return int(data["builds"].get(date.today().isoformat(), 0) or 0)
    except (OSError, TypeError, ValueError):
        return 0


# --- writing ------------------------------------------------------------------------------------
def _index_of(bucket: list[Any], trip_id: str) -> int:
    for i, item in enumerate(bucket):
        if isinstance(item, dict) and item.get("id") == trip_id:
            return i
    return -1


def _bucket(data: dict[str, Any], user_id: int) -> list[Any]:
    bucket = data["trips"].get(str(user_id))
    if not isinstance(bucket, list):
        bucket = data["trips"][str(user_id)] = []
    return bucket


def _to_trash(data: dict[str, Any], user_id: int, item: dict[str, Any]) -> None:
    trash = data["trash"].get(str(user_id))
    if not isinstance(trash, list):
        trash = data["trash"][str(user_id)] = []
    trash.append({"trip": item, "removed_at": time.time()})
    del trash[:-MAX_TRASH]


def save_trip(user_id: int, trip: Trip, select: bool = True) -> Trip:
    """Save a new trip or the changes to a saved one (matched by id; a trip without an id gets one).
    `select` makes it the focus trip. A new trip beyond MAX_TRIPS pushes the oldest finished trip into the
    trash; when none is finished, TripLimit is raised and nothing is saved."""
    trip.updated_at = time.time()
    trip.created_at = trip.created_at or trip.updated_at
    trip.notes = [n[:MAX_NOTE_CHARS] for n in trip.notes][-MAX_NOTES:]
    with _lock:
        data, _ = _load()
        bucket = _bucket(data, user_id)
        index = _index_of(bucket, trip.id) if trip.id else -1
        if index < 0:
            if len(bucket) >= MAX_TRIPS:
                done = [(Trip.from_dict(x), i) for i, x in enumerate(bucket) if _is_trip(x)]
                done = [(t, i) for t, i in done if t.status() == "past"]
                if not done:
                    raise TripLimit(f"You already have {MAX_TRIPS} trips saved. Remove one with "
                                    "`/trip remove` first.")
                oldest = min(done, key=lambda pair: pair[0].end or pair[0].start or "")
                _to_trash(data, user_id, bucket.pop(oldest[1]))
            taken = {str(x.get("id")) for x in bucket if isinstance(x, dict)}
            if not trip.id or trip.id in taken:
                trip.id = _new_id(trip, taken)
            _premark_reminders(trip)
            bucket.append(asdict(trip))
        else:
            if bucket[index].get("start") != trip.start:
                _premark_reminders(trip)                     # the first day moved: count down afresh
            bucket[index] = asdict(trip)
        if select:
            data["selected"][str(user_id)] = trip.id
        _save(data)
    return trip


def _is_trip(item: Any) -> bool:
    try:
        Trip.from_dict(item)
        return True
    except ValueError:
        return False


def select_trip(user_id: int, trip_id: str) -> bool:
    """Make a saved trip the focus trip. False when there is no such trip."""
    with _lock:
        data, _ = _load()
        if _index_of(_bucket(data, user_id), trip_id) < 0:
            return False
        data["selected"][str(user_id)] = trip_id
        _save(data)
    return True


def remove_trip(user_id: int, trip_id: str) -> Trip | None:
    """Move a trip to the trash (`restore_trip` brings the last one back). None when there is no such trip."""
    with _lock:
        data, _ = _load()
        bucket = _bucket(data, user_id)
        index = _index_of(bucket, trip_id)
        if index < 0:
            return None
        item = bucket.pop(index)
        _to_trash(data, user_id, item)
        if data["selected"].get(str(user_id)) == trip_id:
            data["selected"].pop(str(user_id), None)
        _save(data)
    try:
        return Trip.from_dict(item)
    except ValueError:
        return None


def restore_trip(user_id: int) -> Trip | None:
    """Bring the trip that was removed last back from the trash, as the focus trip. None when the trash is
    empty (or the list is full)."""
    with _lock:
        data, _ = _load()
        trash = data["trash"].get(str(user_id))
        if not isinstance(trash, list) or not trash:
            return None
        bucket = _bucket(data, user_id)
        if len(bucket) >= MAX_TRIPS:
            return None
        entry = trash.pop()
        try:
            trip = Trip.from_dict(entry.get("trip") if isinstance(entry, dict) else None)
        except ValueError:
            _save(data)                                      # an unreadable entry is dropped
            return None
        taken = {str(x.get("id")) for x in bucket if isinstance(x, dict)}
        if not trip.id or trip.id in taken:
            trip.id = _new_id(trip, taken)
        bucket.append(asdict(trip))
        data["selected"][str(user_id)] = trip.id
        _save(data)
    return trip


def clear_trip(user_id: int) -> bool:
    """Remove the focus trip (what `/itinerary clear` always did; since 1.6.0 it goes to the trash)."""
    trip = get_trip(user_id)
    return bool(trip and remove_trip(user_id, trip.id))


def add_note(user_id: int, trip_id: str, note: str) -> Trip | None:
    """Add a note or to-do to a trip. None when there is no such trip or the note is empty."""
    note = " ".join((note or "").split())[:MAX_NOTE_CHARS]
    if not note:
        return None
    with _lock:
        data, _ = _load()
        bucket = _bucket(data, user_id)
        index = _index_of(bucket, trip_id)
        if index < 0:
            return None
        try:
            trip = Trip.from_dict(bucket[index])
        except ValueError:
            return None
        if note.lower() not in (n.lower() for n in trip.notes):
            trip.notes.append(note)
        trip.notes = trip.notes[-MAX_NOTES:]
        trip.updated_at = time.time()
        bucket[index] = asdict(trip)
        _save(data)
    return trip


def restore_itinerary(user_id: int, trip_id: str) -> Trip | None:
    """Swap a trip's itinerary with the one it had before the last rebuild (calling it again swaps back).
    None when there is no such trip or no earlier itinerary."""
    with _lock:
        data, _ = _load()
        bucket = _bucket(data, user_id)
        index = _index_of(bucket, trip_id)
        if index < 0:
            return None
        try:
            trip = Trip.from_dict(bucket[index])
        except ValueError:
            return None
        if not trip.previous_itinerary:
            return None
        trip.itinerary, trip.previous_itinerary = trip.previous_itinerary, trip.itinerary
        trip.updated_at = time.time()
        bucket[index] = asdict(trip)
        _save(data)
    return trip


def update_trip(user_id: int, trip_id: str, select: bool = False, **changes: Any) -> Trip | None:
    """Change some fields of a saved trip and leave the rest as they are on disk right now (so a note or
    a heads-up mark written a moment ago by another part of NineS is kept). None when there is no such
    trip. Unknown field names are ignored; the id never changes."""
    allowed = {f.name for f in fields(Trip)} - {"id", "created_at", "updated_at"}
    with _lock:
        data, _ = _load()
        bucket = _bucket(data, user_id)
        index = _index_of(bucket, trip_id)
        if index < 0:
            return None
        try:
            before = Trip.from_dict(bucket[index])
            trip = Trip.from_dict({**bucket[index], **{k: v for k, v in changes.items() if k in allowed}})
        except ValueError:
            return None
        trip.notes = [n[:MAX_NOTE_CHARS] for n in trip.notes][-MAX_NOTES:]
        if trip.start != before.start:
            _premark_reminders(trip)                         # the first day moved: count down afresh
        trip.updated_at = time.time()
        bucket[index] = asdict(trip)
        if select:
            data["selected"][str(user_id)] = trip.id
        _save(data)
    return trip


def mark_reminded(user_id: int, trip_id: str, days: list[int]) -> bool:
    """Tick off countdown heads-ups (days before the trip) as posted. False when that could not be
    written, in which case the caller must not post."""
    try:
        with _lock:
            data, _ = _load()
            bucket = _bucket(data, user_id)
            index = _index_of(bucket, trip_id)
            if index < 0:
                return False
            trip = Trip.from_dict(bucket[index])
            trip.reminded = sorted(set(trip.reminded) | {int(d) for d in days}, reverse=True)
            bucket[index] = asdict(trip)
            _save(data)
        return True
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("Could not mark a trip heads-up as posted (%s)", exc)
        return False


last_migration_changed = False      # 2.6.0: whether the last migrate_store() rewrote the file


def migrate_store() -> bool:
    """Bring data/trips.json to the current shape now (called once at start-up, before Discord connects,
    so a problem with the file shows up while the installer is still watching). True when the file is
    readable and current afterwards (also when there is none)."""
    global last_migration_changed
    with _lock:
        data, changed = _load()
        if changed:
            _save(data)
    last_migration_changed = bool(changed)
    return True


def note_build() -> None:
    """Count one itinerary build for today (older days are forgotten)."""
    try:
        with _lock:
            data, _ = _load()
            today = date.today().isoformat()
            data["builds"] = {today: int(data["builds"].get(today, 0) or 0) + 1}
            _save(data)
    except (OSError, TypeError, ValueError) as exc:
        logger.warning("Could not count today's itinerary build (%s)", exc)


def add_saved_thread(user_id: int, name: str, thread_id: int, url: str) -> None:
    """Remember a Discord thread an itinerary was saved to (/itinerary save)."""
    with _lock:
        data, _ = _load()
        saved = data[SAVED_KEY].get(str(user_id))
        if not isinstance(saved, list):
            saved = data[SAVED_KEY][str(user_id)] = []
        saved.append({"name": name, "thread_id": thread_id, "url": url, "saved_at": time.time()})
        _save(data)


# ----------------------------------------------------------------------------
# Dates
# ----------------------------------------------------------------------------
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_SEP = r"\s*(?:-|–|—|to|through|thru|until|till)\s*"


def _mk(year: int | None, month: int, day: int, today: date) -> date | None:
    try:
        if year is not None:
            return date(year if year > 99 else 2000 + year, month, day)
        d = date(today.year, month, day)
        return d if d >= today - timedelta(days=1) else date(today.year + 1, month, day)
    except ValueError:
        return None


def parse_date(text: str, today: date | None = None) -> date | None:
    """One date: 2026-11-13, 11/13, 11/13/2026, Nov 13, 13 November."""
    today = today or date.today()
    t = text.strip().lower()
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
        return _mk(int(m[1]), int(m[2]), int(m[3]), today)
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", t):
        return _mk(int(m[3]) if m[3] else None, int(m[1]), int(m[2]), today)
    if m := re.fullmatch(_MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(\d{4}))?", t):
        return _mk(int(m[3]) if m[3] else None, _MONTHS[m[1][:3]], int(m[2]), today)
    if m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON + r"(?:,?\s*(\d{4}))?", t):
        return _mk(int(m[3]) if m[3] else None, _MONTHS[m[2][:3]], int(m[1]), today)
    return None


def parse_date_range(text: str, today: date | None = None) -> tuple[date | None, date | None]:
    """Find a trip date range in free text ('11/13-11/19', 'Nov 13-19', '13–19 November')."""
    today = today or date.today()
    t = text.lower()
    start = end = None
    if m := re.search(r"(\d{4}-\d{1,2}-\d{1,2})" + _SEP + r"(\d{4}-\d{1,2}-\d{1,2})", t):
        start, end = parse_date(m[1], today), parse_date(m[2], today)
    elif m := re.search(r"(\d{1,2}/\d{1,2}(?:/\d{2,4})?)" + _SEP + r"(\d{1,2}/\d{1,2}(?:/\d{2,4})?)", t):
        start, end = parse_date(m[1], today), parse_date(m[2], today)
    elif m := re.search(_MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?" + _SEP + r"(?:" + _MON + r"\s+)?(\d{1,2})(?:st|nd|rd|th)?", t):
        mon1 = _MONTHS[m[1][:3]]
        mon2 = _MONTHS[m[3][:3]] if m[3] else mon1
        start = _mk(None, mon1, int(m[2]), today)
        end = _mk(start.year if start else None, mon2, int(m[4]), today) if start else None
    elif m := re.search(r"(\d{1,2})(?:st|nd|rd|th)?" + _SEP + r"(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON, t):
        mon = _MONTHS[m[3][:3]]
        start = _mk(None, mon, int(m[1]), today)
        end = _mk(start.year if start else None, mon, int(m[2]), today) if start else None
    if start and end and end < start:
        end = end.replace(year=end.year + 1) if (start - end).days > 180 else None
    if start and end and (end - start).days > MAX_TRIP_DAYS * 3:
        end = None
    return start, end


TRIP_WORDS = re.compile(
    r"\b(trips?|itinerary|itineraries|vacation|holiday|visiting|visit|going to|headed to|heading to|"
    r"flying to|fly to|travel(?:l?ing)? to|traveling|plan(?:ning)? (?:a|my|our)|days? in|"
    r"weekend in|week in|be in|staying in|honeymoon|layover)\b",
    re.I,
)


def has_trip_signal(text: str) -> bool:
    s, _ = parse_date_range(text)
    return bool(s) or bool(TRIP_WORDS.search(text))


# ----------------------------------------------------------------------------
# 1.6.0: does a message talk about a place the traveler is NOT in? (the local gate)
# ----------------------------------------------------------------------------
# These only decide whether the small router model gets a look (about a tenth of a cent). They may be
# generous; they must stay quiet for ordinary questions about here and now.
_LOCAL_NOW = re.compile(
    r"\b(near me|nearby|around me|around here|close by|closest|nearest|right now|near here|"
    r"walking distance|in (?:the|this) (?:area|neighbou?rhood)|in town|from here)\b", re.I)
_PREP_CAP = re.compile(
    r"\b(?i:in|near|around|at|by|outside|from|to|about|on|of|for|like)\s+(?:(?i:the)\s+)?"
    r"([A-ZÀ-Þ][\w'’\-]*)")
_ASK_CAP = re.compile(
    r"\b(?i:what(?:'s|’s| is| was)|how(?:'s|’s| is| was)|tell me about|thoughts on|heard of|been to|"
    r"know about|is|was)\s+(?:(?i:the)\s+)?([A-ZÀ-Þ][\w'’\-]+)(?=\s+(?i:like|safe|worth|expensive|"
    r"cheap|nice|fun|walkable|far)\b|\s*\?|\s*$)")
_PREP_LOW = re.compile(r"\b(?:in|near|around)\s+(?:the\s+)?([a-zà-ÿ][a-zà-ÿ'’\-]{2,})\b", re.I)
_PAST_VISIT = re.compile(
    r"\b(when (?:i|we) (?:was|were|visited|stayed|went)\b|back in [a-zà-ÿ]|last time (?:i|we)\b|"
    r"last time in\b|(?:my|our) (?:time|trip|stay|visit|days?|nights?|weekend|week) (?:in|at|to)\b)", re.I)
_SCAN_WORDS = re.compile(
    r"\b(scan|sweep|report|run-?down|briefing|brief me|fill me in|top spots|best spots)\b", re.I)
_OF_PLACE = re.compile(r"\b(?:of|on|about|for|in|around|near)\s+(?:the\s+)?([a-zà-ÿ][a-zà-ÿ'’\-]{2,})\b", re.I)
_JOURNAL_WORDS = re.compile(r"\b(journal|digest|recap|diary|travelogue)\b", re.I)
_JOURNAL_PREP = re.compile(r"\b(for|from|of|in|at|about|using)\b", re.I)
_WANTS_PLAN = re.compile(
    r"\b(what should (?:i|we) do|what to do|things to do|itinerary|plan (?:it|my|our|a|the|me)|ideas|"
    r"recommend|suggest|day[- ]by[- ]day)\b", re.I)
# Capitalised words after a preposition that are not places.
_NOT_PLACES_CAP = frozenset("""
i i'm i’m i'll i’ll i've i’ve i'd i’d monday tuesday wednesday thursday friday saturday sunday january
february march april may june july august september october november december english german french
spanish italian japanese chinese korean portuguese dutch usd eur gbp jpy uber lyft google maps apple
nines zapp key meowth claudia morpheus discord am pm ok gps wifi atm tv airbnb claude celsius
fahrenheit christmas easter thanksgiving halloween god
""".split())
# Lowercase words after "in / near / around / of / on / about / for" that are not places.
_NOT_PLACES = frozenset("""
the a an my your our his her their this that these those here there it its me you us them him
general particular advance total cash english german french spanish italian japanese chinese usd
dollars euros pounds yen minutes minute mins min hours hour hrs days day weeks week months month
years year time case mind order line front back town walking person public fact addition between
which what how some any one two three four five six seven eight nine ten mi miles mile km
kilometers kilometres meters metres tomorrow today tonight tonite style season need trouble charge
touch bulk terms morning evening afternoon night nights area neighborhood neighbourhood city hotel
hostel airbnb world same middle way mood meantime past future summer winter spring fall autumn rain
sun dark end first last next about and or but so if then when while than all both each every few
more most other such only too very now also around near noon midnight lunchtime lunch dinner
breakfast brunch sunset sunrise dawn dusk celsius fahrenheit budget traffic bed enough stock
detail details short summary brief depth full half part parts turn return response plain simple
words bold red black white blue green cold hot warm heat snow wind fog shade water common love
luck danger pain shape hand hands store stores check real life peace pieces vain since less under
over like kind sort type spite lieu favor favour honor honour sync progress motion play use sight
view range reach question theory practice principle essence effect reality truth tune contrast
comparison relation regards regard respect reference reply exchange place places spot spots
weekend weekday weekdays mornings evenings advance price prices cost costs size length shape
tune trouble transit route routes person people everyone everything anything nothing something
someone anyone dinner drinks food coffee beer wine tea restaurants restaurant bars bar cafes cafe
museums museum clubs club shops shop sights hotels parks park room rooms car bus train plane
flight flights taxi cash card cards minute seconds second while bit little lot bunch couple
pinch hurry rush row loop circles circle pairs pair groups group dollars total pain itinerary
plan plans schedule trip trips journal digest history photos photo pictures notes note list
sure going getting looking thinking trying walking driving doing being having
station airport river lake beach center centre downtown harbor harbour port market mall
church cathedral bridge square plaza venue office apartment house home work school campus
conference building street road corner block lobby queue crowd shower minute
""".split())
_GENERIC_KNOWN = frozenset("""
downtown center centre central midtown uptown old new town city unknown north south east west
market station park beach harbor harbour port airport village square
""".split())
STICKY_SECONDS = 30 * 60        # a short follow-up within this time is still about the same place
STICKY_WORDS = 8


def place_signal(text: str, known: set[str] | frozenset[str] = frozenset()) -> bool:
    """Might this message be about a named place that is not "here"? Local rules only (no model, no
    map): a place word after a preposition ("spots in wedding", "near Shibuya"), "what's Shibuya like",
    a past-visit phrase ("when I was in Munich"), a scan / report or journal request about somewhere,
    or a place the traveler has been to or saved a trip for (`known`, lowercase names)."""
    text = text or ""
    for m in list(_PREP_CAP.finditer(text)) + list(_ASK_CAP.finditer(text)):
        word = m.group(1).lower()
        if word not in _NOT_PLACES_CAP and word not in _NOT_PLACES:
            return True
    lowered = text.lower()
    if known:
        for name in known:
            if len(name) >= 4 and name in lowered and re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", lowered):
                return True
    if _PAST_VISIT.search(text):
        return True
    local_now = bool(_LOCAL_NOW.search(text))
    if not local_now:
        for m in _PREP_LOW.finditer(text):
            if m.group(1).lower() not in _NOT_PLACES:
                return True
    if _SCAN_WORDS.search(text) and any(m.group(1).lower() not in _NOT_PLACES for m in _OF_PLACE.finditer(text)):
        return True
    if _JOURNAL_WORDS.search(text) and _JOURNAL_PREP.search(text):
        return True
    return False


# ----------------------------------------------------------------------------
# Planner
# ----------------------------------------------------------------------------
_FILLER = re.compile(
    r"\b(a bit of everything|a little of everything|everything|with|strong|focus(?:es)? on|"
    r"focused on|especially|mostly|mainly|i (?:really )?(?:like|love|enjoy)|into|plus|also|"
    r"some|lots of|a lot of|and stuff|etc)\b",
    re.I,
)


def interest_queries(interests: str) -> list[str]:
    """'A bit of everything, with strong focuses on WW2 and Cold War history, and EDM'
    -> ['WW2', 'Cold War history', 'EDM']"""
    chunks = re.split(r",|;|/|\band\b|\&|\+", interests or "", flags=re.I)
    out: list[str] = []
    for c in chunks:
        c = _FILLER.sub(" ", c)
        c = re.sub(r"[^\w\s'\-]", " ", c)
        c = " ".join(c.split()).strip(" -")
        if len(c) >= 3 and c.lower() not in (q.lower() for q in out):
            out.append(c)
    # "Cold War history" and "WW2" with "history" split off: keep meaningful ones only.
    return [q for q in out if q.lower() not in {"history", "music", "the", "things", "stuff"}][:5]


INTENTS = ("plan_trip", "revise_itinerary", "trip_question", "trip_note", "list_trips", "place_question", "other")


@dataclass
class RouteDecision:
    intent: str                     # one of INTENTS
    destination: str | None = None
    start: date | None = None
    end: date | None = None
    interests: str | None = None
    # --- 1.6.0 ---
    trip_id: str | None = None      # the saved trip the message is about (a real id, or None)
    wants_itinerary: bool = True    # plan_trip: build the day-by-day plan now, or only save the trip?
    legs: list[dict[str, Any]] = field(default_factory=list)   # 2+ stops: destination, start, end
    place: str | None = None        # place_question: "Wedding, Berlin, Germany"
    past_visit: bool = False        # about the traveler's OWN earlier time at that place
    wants_digest: bool = False      # wants a journal digest of that earlier time
    note: str | None = None         # trip_note: the text to keep


def _short_dates(trip: Trip) -> str:
    """"Mar 3–10, 2027", "Feb 27 – Mar 3, 2027", "from Mar 3, 2027", "no dates yet"."""
    s, e = trip.start_date, trip.end_date
    if s and e:
        if (s.year, s.month) == (e.year, e.month):
            return f"{s:%b} {s.day}–{e.day}, {e.year}"
        return f"{s:%b} {s.day} – {e:%b} {e.day}, {e.year}"
    if s:
        return f"from {s:%b} {s.day}, {s.year}"
    return "no dates yet"


def _dates_fit(trip: Trip, start: date | None, end: date | None) -> bool:
    """Is a request with these dates about this saved trip? Yes when either has no dates, or they overlap."""
    s, e = trip.start_date, trip.end_date
    if s is None or start is None:
        return True
    return start <= (e or s) and (end or start) >= s


class TripPlanner:
    def __init__(self, agent: "TravelCompanionAgent") -> None:
        self.agent = agent
        # When NineS last replied with an itinerary or a trip card, per user (follow-ups are likely about it).
        self.last_itinerary_at: dict[int, float] = {}
        self.last_saved: dict[int, str] = {}     # the id of the trip plan() saved last, per traveler
        # 1.6.0: the place the last answer was about, when it was not where the phone is (time, place).
        self.place_focus: dict[int, tuple[float, str]] = {}
        # 1.6.0: lowercase names of places the traveler has been to (filled by the agent from the journal).
        self.known_places: dict[int, set[str]] = {}

    # --- the place a conversation is on ---------------------------------------
    def note_place(self, user_id: int, place: str) -> None:
        if place:
            self.place_focus[user_id] = (time.time(), place)

    def forget_place(self, user_id: int) -> None:
        self.place_focus.pop(user_id, None)

    def fresh_place(self, user_id: int) -> str | None:
        """The place the last answer was about, while a follow-up is still likely to mean it."""
        at, place = self.place_focus.get(user_id, (0.0, ""))
        return place if place and time.time() - at < STICKY_SECONDS else None

    # --- routing -------------------------------------------------------------
    def should_check(self, user_id: int, prompt: str) -> bool:
        """Cheap local gate, so the classifier only runs for messages that could be about a trip or
        about a place away from the phone."""
        if has_trip_signal(prompt):
            return True
        trip = get_trip(user_id)
        if trip and trip.is_active():
            recent = time.time() - self.last_itinerary_at.get(user_id, 0) < 3 * 3600
            mentions = trip.city and trip.city.lower() in prompt.lower()
            words = re.search(r"\b(itinerary|trip|day \d|monday|tuesday|wednesday|thursday|friday|"
                              r"saturday|sunday|swap|instead|add|remove|replace|rearrange)\b", prompt, re.I)
            # Right after an itinerary, replies are probably about it; but a question about
            # where you are right now ("coffee near me") skips the extra check.
            local_now = re.search(r"\b(near me|nearby|around me|around here|close by|closest|nearest|"
                                  r"right now|near here|walking distance)\b", prompt, re.I)
            if (recent and not local_now) or mentions or words:
                return True
        try:
            return self._place_check(user_id, prompt)
        except Exception:
            logger.warning("The place check of the trip gate failed; treating the message as ordinary chat",
                           exc_info=True)
            return False

    def _place_check(self, user_id: int, prompt: str) -> bool:
        """1.6.0, rules 3 and 4 of the gate: a place away from the phone, or a short follow-up about one."""
        if not get_setting("place_lookup", True):
            return False
        known = set(self.known_places.get(user_id) or ())
        try:
            for t in list_trips(user_id, include_past=False):
                for name in (t.city, t.destination.split(",")[0]):
                    name = " ".join((name or "").lower().split())
                    if name and name not in _GENERIC_KNOWN and name != "unknown city":
                        known.add(name)
        except Exception:
            pass
        if place_signal(prompt, known):
            return True
        if self.fresh_place(user_id) and len(prompt.split()) <= STICKY_WORDS and not _LOCAL_NOW.search(prompt):
            return True
        return False

    async def route(self, user_id: int, prompt: str, previous_answer: str = "") -> RouteDecision:
        client = self.agent._client
        if client is None:
            return RouteDecision("other")
        focus = get_trip(user_id)
        today = date.today()
        try:
            trips = list_trips(user_id, today=today)
        except Exception:
            trips = []
        if focus and focus.id not in {t.id for t in trips}:
            trips.insert(0, focus)
        lookup_on = bool(get_setting("place_lookup", True))
        if trips:
            lines = []
            for t in trips[:12]:
                mark = " (the one last talked about)" if focus and t.id == focus.id and len(trips) > 1 else ""
                lines.append(f"- {t.id or 'trip'} | {t.title()} | {t.date_label()} | {t.countdown(today)} | "
                             f"{'has an itinerary' if t.itinerary else 'no itinerary yet'}{mark}")
            trip_lines = "Saved trips (id | where | dates | when | plan):\n" + "\n".join(lines)
        else:
            trip_lines = "No saved trips."
        here = "unknown (no GPS fix)"
        try:
            state = await self.agent.storage.get_user_state(user_id)
            if state and (getattr(state, "latitude", 0) or getattr(state, "longitude", 0)):
                bits = [getattr(state, "neighborhood", ""), getattr(state, "city", ""), getattr(state, "country", "")]
                here = ", ".join(b for b in bits if b and not str(b).startswith("Unknown")) or here
        except Exception:
            pass
        sticky = self.fresh_place(user_id)
        prompt_text = (
            f"Today is {today:%A, %B %d, %Y}. Classify the traveler's latest message for a travel assistant.\n"
            f"The traveler's phone is in: {here}\n{trip_lines}\n"
            + (f"The previous answer was about this place (not where the phone is): {sticky}\n" if sticky else "")
            + f"Assistant's previous reply (start): {previous_answer[:400]!r}\n"
            f"Latest message: {prompt[:600]!r}\n\n"
            "Return one JSON object with these keys:\n"
            "{\"intent\": \"plan_trip\"|\"revise_itinerary\"|\"trip_question\"|\"trip_note\"|\"list_trips\"|"
            "\"place_question\"|\"other\", \"trip\": a saved trip id or null, \"destination\": \"City, Country\" or "
            "null, \"start_date\": \"YYYY-MM-DD\" or null, \"end_date\": \"YYYY-MM-DD\" or null, \"interests\": short "
            "phrase or null, \"wants_itinerary\": true|false, \"legs\": [{\"destination\": \"City, Country\", "
            "\"start_date\": ..., \"end_date\": ...}] or [], \"place\": \"Neighborhood, City, Country\" or null, "
            "\"past_visit\": true|false, \"wants_digest\": true|false, \"note\": text or null}\n"
            "plan_trip: tells about, or wants plans for, a place they WILL visit (a new trip, or new dates). "
            "wants_itinerary is true only when they ask for ideas, a plan, an itinerary or what to do there; false "
            "when they only mention the trip (\"I'm going to Tokyo March 3-10\"). legs only when the message names "
            "two or more stops.\n"
            "revise_itinerary: wants to change or refine a saved itinerary, is answering the assistant's question "
            "about their interests for it, or says \"plan it\" / \"build the itinerary\" for a saved trip.\n"
            "trip_question: asks about a saved trip (dates, the plan, how long until it) without changing it.\n"
            "trip_note: asks to remember a note or to-do for a saved trip (\"add to my Tokyo trip: book teamLab\"); "
            "put the text in note.\n"
            "list_trips: asks which trips are saved or coming up.\n"
            "place_question: asks about a named place that is NOT where the phone is and is not a request to plan "
            "a trip: spots, food, safety, the vibe, weather, a report or scan of it, \"what was that bar in "
            "Cologne\", \"when I was in Munich\". place must be fully qualified; use the phone's city, the saved "
            "trips and the conversation to pick the right one (a neighborhood of the city the phone is in when "
            "that fits). past_visit is true when it is about their own earlier time there. wants_digest is true "
            "when they ask for a journal digest / recap of that earlier time.\n"
            "other: everything else, including anything about where they are right now, and names of dishes, "
            "people, brands or languages."
        )
        try:
            raw = await client.generate(prompt_text, json_mode=True, temperature=0, max_tokens=400)
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip())
            data = json.loads(raw or "{}")
            if not isinstance(data, dict):
                data = {}
        except Exception as exc:
            logger.warning("Trip routing failed, treating as normal chat: %s", exc)
            return RouteDecision("other")

        def text_of(key: str, limit: int = 200) -> str | None:
            value = data.get(key)
            if value is None or isinstance(value, (dict, list, bool)):
                return None
            value = " ".join(str(value).split())[:limit]
            return value if value and value.lower() not in ("null", "none") else None

        intent = str(data.get("intent") or "other")
        if intent not in INTENTS:
            intent = "other"
        destination = text_of("destination")
        trip_id = None
        ref = text_of("trip", 80)
        if ref:
            if focus and focus.id and ref.lower() == focus.id:
                trip_id = focus.id
            else:
                found = find_trip(user_id, ref)
                trip_id = found.id if found else None
        if intent in ("revise_itinerary", "trip_question", "trip_note") and not trips:
            intent = "plan_trip" if destination else "other"
        place = text_of("place")
        if intent == "place_question" and (not place or not lookup_on):
            intent = "other"
        note = text_of("note", MAX_NOTE_CHARS)
        # Dates: trust what's literally in the message first, then the model's reading.
        s, e = parse_date_range(prompt, today)
        s = s or (parse_date(str(data.get("start_date")), today) if data.get("start_date") else None)
        e = e or (parse_date(str(data.get("end_date")), today) if data.get("end_date") else None)
        if s and e and (e < s or (e - s).days >= MAX_TRIP_DAYS):
            e = s + timedelta(days=MAX_TRIP_DAYS - 1) if e >= s else None
        legs: list[dict[str, Any]] = []
        raw_legs = data.get("legs")
        if intent == "plan_trip" and isinstance(raw_legs, list):
            for item in raw_legs[:6]:
                if not isinstance(item, dict) or not item.get("destination"):
                    continue
                ls = parse_date(str(item.get("start_date")), today) if item.get("start_date") else None
                le = parse_date(str(item.get("end_date")), today) if item.get("end_date") else None
                if ls and le and (le < ls or (le - ls).days >= MAX_TRIP_DAYS):
                    le = ls + timedelta(days=MAX_TRIP_DAYS - 1) if le >= ls else None
                legs.append({"destination": " ".join(str(item["destination"]).split())[:120], "start": ls, "end": le})
            if len(legs) < 2:
                legs = []
        wants = data.get("wants_itinerary")
        if not isinstance(wants, bool):
            wants = bool(_WANTS_PLAN.search(prompt))
        return RouteDecision(
            intent, destination, s, e, text_of("interests"),
            trip_id=trip_id, wants_itinerary=wants, legs=legs, place=place if intent == "place_question" else None,
            past_visit=data.get("past_visit") is True, wants_digest=data.get("wants_digest") is True, note=note,
        )

    # --- planning ------------------------------------------------------------
    def _matching_trip(self, user_id: int, destination: str, start: date | None, end: date | None,
                       focus: Trip | None) -> Trip | None:
        """A saved trip this request is about: the same place, and dates that fit (see _dates_fit). A trip
        that is over only counts when the request names dates inside it."""
        want = " ".join(destination.lower().split())
        head = want.split(",")[0].strip()
        candidates = [focus] if focus else []
        try:
            candidates += [t for t in list_trips(user_id) if not (focus and t.id == focus.id)]
        except Exception:
            pass
        for t in candidates:
            names = {t.destination.lower(), t.city.lower(), t.title().lower(), t.destination.lower().split(",")[0].strip()}
            names.discard("")
            if want not in names and head not in names:
                continue
            if t.status() == "past" and not (start and t.start_date and _dates_fit(t, start, end)):
                continue
            if _dates_fit(t, start, end):
                return t
        return None

    async def plan(
        self,
        user_id: int,
        destination: str | None,
        start: date | None,
        end: date | None,
        interests: str | None,
        request: str,
        revise: bool = False,
        trip_id: str | None = None,
        build: bool = True,
    ) -> str:
        """Save a trip (new, or the changes to a saved one) and, with `build`, write its day-by-day
        itinerary. `trip_id` names the saved trip; `revise` means the focus trip; otherwise a saved trip
        to the same place with fitting dates is updated, and anything else becomes a new trip.
        Returns the text to post: the itinerary, or the trip card when nothing was built."""
        agent = self.agent
        loc = agent.location_service
        focus = get_trip(user_id)
        old = find_trip(user_id, trip_id) if trip_id else None
        if old is None and revise:
            old = focus
        if old is not None and (revise or trip_id):
            same = not destination or " ".join(destination.lower().split()) in (
                old.destination.lower(), old.city.lower(), old.title().lower())
            if same:
                destination = old.destination
            start = start or old.start_date
            end = end or old.end_date
            interests = ", ".join(x for x in (old.interests, interests) if x) if interests else old.interests
            if not same:
                old_itinerary, old = old.itinerary, None       # another place: a trip of its own
            else:
                old_itinerary = old.itinerary
        else:
            old_itinerary = ""
            old = self._matching_trip(user_id, destination, start, end, focus) if destination else None
        if not destination:
            return "✈️ Where are you headed? Tell me the city and your dates, e.g. *Berlin, Nov 13–19*."
        if start and end and end < start:
            end = None

        if old is not None:
            trip = old
            trip.start = start.isoformat() if start else trip.start
            trip.end = end.isoformat() if end else trip.end
            if trip.start_date and trip.end_date and trip.end_date < trip.start_date:
                trip.end = None
            trip.interests = interests or trip.interests
        else:
            if loc is None:
                return "⚠️ I can't look places up right now. Try again in a minute."
            geo = await loc.geocode(destination)
            if geo is None:
                return f"❌ I couldn't find **{destination}** on the map. Try *City, Country*."
            trip = Trip(
                destination=destination, city=geo.city, country=geo.country,
                country_code=geo.country_code, lat=geo.latitude, lon=geo.longitude,
                start=start.isoformat() if start else None,
                end=end.isoformat() if end else None, interests=interests or "",
            )

        def store(**extra: Any) -> Trip:
            """Save `trip`: a new one whole; a saved one only in the fields this request owns, so a note
            or a heads-up mark written meanwhile is not overwritten."""
            if trip.id:
                saved = update_trip(user_id, trip.id, start=trip.start, end=trip.end, interests=trip.interests,
                                    searched=trip.searched, places=trip.places, **extra)
                if saved is not None:
                    select_trip(user_id, saved.id)
                    return saved
            for key, value in extra.items():
                setattr(trip, key, value)
            return save_trip(user_id, trip)

        try:
            trip = store()                 # saved before the long model call: a full list is noticed now
        except TripLimit as exc:
            return f"⚠️ {exc}"
        except OSError as exc:
            logger.warning("Could not save the trip (%s)", exc)
            return "⚠️ I couldn't save that trip just now (the trips file is busy). Try again in a moment."
        self.last_saved[user_id] = trip.id
        if not build:
            self.last_itinerary_at[user_id] = time.time()
            return await self.card(user_id, trip, saved=True)
        if builds_today() >= MAX_BUILDS_PER_DAY:
            return (f"⚠️ I've written {MAX_BUILDS_PER_DAY} itineraries today, which is my daily limit. "
                    f"**{trip.title()}** is saved; ask me for its plan tomorrow.\n\n"
                    + await self.card(user_id, trip))

        # 4.2.0: what the traveler kept there comes first, so it is in the plan and not only on a list.
        trip.places = [p for p in trip.places if p.get("query") != KEPT]
        kept = [p for p in keeps.near(trip.lat, trip.lon, keeps.TRIP_MILES) if not p.get("been")][:12] if trip.lat or trip.lon else []

        # Places at the destination. Reuse earlier results and only search what's new:
        # each Google search costs money, and a revision rarely needs fresh ones.
        wanted = interest_queries(trip.interests) or ["museums", "nightlife"]
        queries = ["top sights", "best local restaurants"] + wanted
        new_queries = [q for q in queries if q.lower() not in {x.lower() for x in trip.searched}]
        # First plan: up to 6 searches. Revisions: at most 2 new ones (for newly added interests).
        new_queries = new_queries[: (2 if trip.searched else MAX_PLACE_SEARCHES)]
        if new_queries and loc is not None:
            results = await asyncio.gather(
                *(loc.find_nearby_places(trip.lat, trip.lon, category=f"{q} in {trip.city}",
                                         radius_m=SEARCH_RADIUS_M, limit=PLACES_PER_SEARCH,
                                         raw_query=True) for q in new_queries),
                return_exceptions=True,
            )
            known = {p["name"].lower() for p in trip.places}
            for q, res in zip(new_queries, results):
                if isinstance(res, BaseException):
                    logger.warning("Trip place search %r failed: %s", q, res)
                    continue
                trip.searched.append(q)
                for p in res:
                    if p.name.lower() not in known:
                        known.add(p.name.lower())
                        trip.places.append(_compact_place(p, q))
        names = {p["name"].lower() for p in kept}
        trip.places = ([_kept_place(p) for p in kept] + [p for p in trip.places if p["name"].lower() not in names])[:MAX_PLACES]

        # Money, weather.
        country_ctx, forecast, usual = await asyncio.gather(
            agent.weather_currency.get_country_context(trip.country_code or "US"),
            agent.weather_currency.get_daily_forecast(trip.lat, trip.lon, trip.start_date, trip.end_date)
            if trip.start_date and trip.end_date else _none(),
            self.usual_weather(trip),
        )

        previous = old_itinerary if revise else ""
        prompt = self._itinerary_prompt(trip, country_ctx, forecast, request, previous, usual)
        try:
            prof = await agent.storage.get_strategy_profile(user_id)
            if prof.learned_preferences:
                prompt = f"Known tastes (learned from past trips): {'; '.join(prof.learned_preferences)}\n\n" + prompt
        except Exception:
            pass
        text = await agent._client.generate(
            prompt,
            system=agent.system_prompt(),
            web_search=True,
            max_searches=6,
            search_location={"city": trip.city, "country": trip.country_code},
            long_form=True,
        )
        if not text:
            return ("⚠️ I couldn't put the itinerary together just now. The trip is saved; try `/trip plan` "
                    "again in a minute.")
        text = expand_place_links(text, trip.places)
        header = f"✈️ **{trip.city} itinerary · {trip.date_label()}**\n\n"
        new_itinerary = header + text
        before = trip.itinerary
        try:
            if before and before != new_itinerary:
                trip = store(itinerary=new_itinerary, previous_itinerary=before)
            else:
                trip = store(itinerary=new_itinerary)
        except (TripLimit, OSError) as exc:
            logger.warning("Could not save the new itinerary (%s)", exc)
            return new_itinerary + "\n\n⚠️ I couldn't save this plan just now; ask again to keep it."
        note_build()
        self.last_itinerary_at[user_id] = time.time()
        return trip.itinerary

    def _itinerary_prompt(self, trip: Trip, ctx: Any, forecast: list[dict] | None, request: str,
                          previous: str, usual: str = "") -> str:
        days = []
        if trip.start_date and trip.end_date:
            d = trip.start_date
            while d <= trip.end_date and len(days) < MAX_TRIP_DAYS:
                days.append(f"{d:%a %b} {d.day}")
                d += timedelta(days=1)
        # Places as short IDs (P1, P2...) instead of long Google URLs: far fewer tokens in
        # and out, and links can't get mangled. NineS swaps the real URLs in afterwards.
        place_lines = [
            f"P{i} {p['name']} ({p['category']})"
            + (f" ★{p['rating']}" if p.get("rating") else "")
            + (f" {p['price']}" if p.get("price") else "")
            + (f" | {p['address']}" if p.get("address") else "")
            + f" | found for: {p['query']}"
            for i, p in enumerate(trip.places, 1)
        ]
        rate = (f"$1 = {ctx.usd_to_local_rate:.2f} {ctx.currency_code}"
                if getattr(ctx, "usd_to_local_rate", None) and ctx.currency_code else "rate unavailable")
        weather = (
            "\n".join(f"- {f['date']}: {f['condition']}, {f['high_f']}°F/{f['high_c']}°C high, "
                      f"{f['low_f']}°F/{f['low_c']}°C low, rain {f['rain_pct']}%" for f in forecast)
            if forecast else f"No forecast yet. On these dates in past years: {usual}" if usual
            else "No forecast yet (more than ~2 weeks out): describe typical weather for those dates."
        )
        notes = ("Traveler's notes for this trip (work them into the plan where they fit): "
                 + "; ".join(trip.notes[-MAX_NOTES:]) + "\n") if trip.notes else ""
        if trip.bookings:
            notes += ("Already booked, these times are fixed (plan around them, allow time to get there, and say when to leave):\n"
                      + bookings.for_prompt(trip.bookings) + "\n")
        if days:
            shape = ("2. One section per day: '**Fri Nov 13**' then Morning / Afternoon / Evening (Night if clubs). "
                     "Group each day's stops by neighborhood to limit travel; add the transit line or walk time "
                     "between far-apart stops.\n")
        else:
            shape = ("2. The dates are not set yet: write a flexible plan with sections '**Day 1**', '**Day 2**', "
                     "'**Day 3**' (Morning / Afternoon / Evening each), grouped by neighborhood, that works in "
                     "any week; say in one line at the top that it will be fitted to the dates once they are "
                     "known.\n")
        return (
            f"=== TRIP ===\nDestination: {trip.destination} ({trip.city}, {trip.country})\n"
            f"Dates: {trip.date_label()}" + (f" ({len(days)} days: {', '.join(days)})" if days else "") + "\n"
            f"Traveler interests: {trip.interests or 'a bit of everything'}\n"
            + notes +
            f"Local currency: {getattr(ctx, 'currency_code', '')}, live rate {rate}\n"
            f"Tipping: {getattr(ctx, 'tipping_norm', '')}\nPayment: {getattr(ctx, 'payment_norm', '')}\n"
            f"Plugs: {getattr(ctx, 'plug_types', '')}\nEmergency: {getattr(ctx, 'emergency_number', '')}\n\n"
            f"=== WEATHER ===\n{weather}\n\n"
            f"=== VERIFIED PLACES IN {trip.city.upper()} (Google Maps) ===\n"
            + ("\n".join(place_lines) or "(none found)") + "\n\n"
            + (f"=== CURRENT ITINERARY (revise this) ===\n{previous[:6000]}\n\n" if previous else "")
            + (f"Places marked '{KEPT}' were chosen by the traveler: work in every one that fits the days.\n\n"
               if any(p["query"] == KEPT for p in trip.places) else "")
            + f"=== REQUEST ===\n{request}\n\n"
            "Write the itinerary:\n"
            "1. Use web search for EVENTS during these exact dates that match the interests (concerts, "
            "club nights with lineups, exhibitions, anniversaries, markets), and for closures (e.g. museums "
            "closed Mondays). Name real events with date, time and venue.\n"
            + shape +
            "3. Link verified places by ID: write **[Place Name](P3)** then ' · [🧭](D3)' for directions. "
            "Never invent links; for places not in the list (e.g. from search) use the name in bold, with "
            "a source link only if search gave one.\n"
            "4. Prices in local currency with USD, e.g. €12 (~$13). Mention a transit pass if useful.\n"
            "5. Finish with 'Before you go' (3-5 bullets: bookings to make now, cash/cards, apps) and "
            "keep each day to ~120-180 words. No preamble.\n"
            + ("6. This is a REVISION: apply the request, keep the rest of the plan stable, and say in one "
               "line at the top what changed.\n" if previous else "")
            + look_up(*self._event_searches(trip))
        )

    @staticmethod
    def _event_searches(trip: Trip) -> list[str]:
        """What a person would type to find out what is on: the dates, then the interests, then closures."""
        s, e, likes = trip.start_date, trip.end_date, " ".join(re.split(r"[,;]\s*", trip.interests or "")[:3])
        when = "this month"
        if s:
            when = f"{s:%B} {s.day}" + (f"-{e.day}" if e and e.month == s.month and e != s else "") + f" {s.year}"
        month = f"{s:%B %Y}" if s else ""
        return [f"{trip.city} events {when}", f"{trip.city} {likes or 'exhibitions concerts'} {month}",
                f"{trip.city} museums closed days opening hours {month}"]

    # --- 1.6.0: a trip at a glance (no model call) ------------------------------
    async def card(self, user_id: int, trip: Trip, saved: bool = False) -> str:
        """A saved trip in a few lines: where, when, how long until it, the weather when it is close
        enough for a forecast, money facts, the notes, and whether a day-by-day plan exists."""
        facts, usual = await asyncio.gather(self.trip_facts(trip), self.usual_weather(trip))
        return trip_card(trip, *facts, saved=saved, usual=usual)

    async def usual_weather(self, trip: Trip) -> str:
        """What these dates were like in past years, for a trip the forecast doesn't reach yet; "" otherwise."""
        ask, s = getattr(getattr(self.agent, "weather_currency", None), "get_usual_weather", None), trip.start_date
        if ask is None or s is None or (s - date.today()).days <= 15 or (trip.lat == 0 and trip.lon == 0):
            return ""
        try:
            return past_weather.line(await asyncio.wait_for(ask(trip.lat, trip.lon, s, trip.end_date), 12))
        except Exception as exc:
            logger.warning("Past weather for a trip was not available: %s", type(exc).__name__)
            return ""

    async def trip_facts(self, trip: Trip) -> tuple[Any, list[dict[str, Any]] | None]:
        """(country facts, forecast) for a trip's card or heads-up; each None when it cannot be had."""
        service = getattr(self.agent, "weather_currency", None)
        if service is None:
            return None, None

        async def country() -> Any:
            return await service.get_country_context(trip.country_code) if trip.country_code else None

        async def forecast() -> Any:
            s = trip.start_date
            if s is None or (trip.lat == 0 and trip.lon == 0):
                return None
            return await service.get_daily_forecast(trip.lat, trip.lon, s, trip.end_date or s + timedelta(days=4))

        try:
            ctx, days = await asyncio.wait_for(
                asyncio.gather(country(), forecast(), return_exceptions=True), timeout=12)
        except Exception:
            return None, None
        return (None if isinstance(ctx, BaseException) else ctx,
                None if isinstance(days, BaseException) or not days else days)

    def trips_overview(self, user_id: int, today: date | None = None) -> str:
        return trips_overview(user_id, today)


def _forecast_bits(forecast: list[dict[str, Any]] | None, limit: int = 4) -> str:
    bits = []
    for f in (forecast or [])[:limit]:
        try:
            d = date.fromisoformat(str(f["date"]))
            bits.append(f"{d:%a} {f['high_f']}°F/{f['high_c']}°C {str(f['condition']).lower()}")
        except (KeyError, TypeError, ValueError):
            continue
    return " · ".join(bits)


def _money_line(ctx: Any) -> str:
    if ctx is None:
        return ""
    code = getattr(ctx, "currency_code", "") or ""
    rate = getattr(ctx, "usd_to_local_rate", None)
    bits = []
    if code and code != "USD":
        bits.append(f"$1 = {rate:,.2f} {code}" if rate else f"Currency: {code}")
    for label, attr, size in (("Tipping", "tipping_norm", 90), ("Plugs", "plug_types", 60),
                              ("Emergency", "emergency_number", 40)):
        value = " ".join(str(getattr(ctx, attr, "") or "").split())
        if value:
            bits.append(f"{label}: {value[:size]}")
    return " · ".join(bits)


def trip_card(trip: Trip, ctx: Any = None, forecast: list[dict[str, Any]] | None = None,
              saved: bool = False, today: date | None = None, usual: str = "") -> str:
    """The trip card as text (see TripPlanner.card). Pure: testable without any service."""
    today = today or date.today()
    name = trip.title()
    short = (trip.city if trip.city and trip.city != "Unknown City" else name.split(",")[0]).strip()
    lines = [f"✈️ **{'Saved: ' if saved else ''}{name}** · {trip.date_label()}"
             + (f" · {trip.countdown(today)}" if trip.start else "")]
    if trip.interests:
        lines.append(f"🎯 Interests: {trip.interests[:150]}")
    weather = _forecast_bits(forecast)
    if weather:
        lines.append(f"🌦️ {weather}")
    elif trip.status(today) == "upcoming":
        lines.append(f"🌦️ {usual}" if usual else "🌦️ The forecast shows up here about two weeks before you go.")
    money = _money_line(ctx)
    if money:
        lines.append(f"💱 {money}")
    if trip.notes:
        lines.append(f"📝 Notes: {'; '.join(trip.notes[-6:])[:300]}")
    if trip.itinerary:
        lines.append("🗺️ Day-by-day plan ready: `/trip show` · change it by telling me what to swap.")
    elif not trip.start:
        lines.append(f"🗺️ No dates yet: tell me when (*{short}, Mar 3–10*) or use `/trip edit`. "
                     f"I can still sketch a plan: **plan my {short} trip**.")
    else:
        lines.append(f"🗺️ No day-by-day plan yet: say **plan my {short} trip** or use `/trip plan`.")
    return "\n".join(lines)


def trips_overview(user_id: int, today: date | None = None) -> str:
    """Every saved trip, one line each, grouped: now, coming up, no dates yet, past (the last five)."""
    today = today or date.today()
    trips = list_trips(user_id, today=today)
    if not trips:
        return ("🧳 No trips saved yet. Tell me about one (*I'm going to Tokyo March 3–10*) or use "
                "`/trip add`, and I'll keep it, count down to it and plan it with you.")
    focus = get_trip(user_id)
    groups: dict[str, list[str]] = {"now": [], "upcoming": [], "undated": [], "past": []}
    for t in trips:
        state = t.status(today)
        plan = "plan ready" if t.itinerary else "no plan yet"
        star = " ⭐" if focus and t.id == focus.id and len(trips) > 1 else ""
        when = f" · {t.countdown(today)}" if state != "undated" else ""
        notes = f" · {len(t.notes)} note{'s' if len(t.notes) != 1 else ''}" if t.notes else ""
        groups[state].append(f"• **{t.title()}** · {_short_dates(t)}{when} · {plan}{notes} · `{t.id}`{star}")
    out = ["🧳 **Your trips**"]
    for key, title, cap in (("now", "Happening now", 5), ("upcoming", "Coming up", 15),
                            ("undated", "No dates yet", 8), ("past", "Past", 5)):
        if groups[key]:
            out.append(f"__{title}__")
            out += groups[key][:cap]
            if len(groups[key]) > cap:
                out.append(f"… and {len(groups[key]) - cap} more")
    if len(trips) > 1:
        out.append("⭐ = the trip I assume you mean. `/trip show`, `/trip plan`, `/trip note`, `/trip use`.")
    else:
        out.append("`/trip show` · `/trip plan` · `/trip note` · `/trip add` for another one.")
    return "\n".join(out)


def heads_up_due(trip: Trip, today: date) -> list[int]:
    """The countdown milestones (days before the first day) this trip has reached and not yet had a
    heads-up for. [] for a trip without a start date, one that has started, or one already told."""
    d = trip.days_until(today)
    if d is None or d < 0:
        return []
    return [t for t in REMINDER_DAYS if d <= t and t not in trip.reminded]


def trip_heads_up(trip: Trip, days: int, ctx: Any = None, forecast: list[dict[str, Any]] | None = None) -> str:
    """The countdown message posted 14, 7 and 1 days before a trip (no model call)."""
    short = (trip.city if trip.city and trip.city != "Unknown City" else trip.title().split(",")[0]).strip()
    if days <= 0:
        head = f"🧳 **Today's the day: {short}!**"
    elif days == 1:
        head = f"🧳 **Tomorrow: {short}**"
    else:
        head = f"🧳 **{days} days to {short}**"
    lines = [f"{head} · {trip.date_label()}"]
    weather = _forecast_bits(forecast, 3)
    if weather:
        lines.append(f"🌦️ First days: {weather}")
    money = _money_line(ctx)
    if money:
        lines.append(f"💱 {money}")
    if trip.notes:
        lines.append(f"📝 Your notes: {'; '.join(trip.notes[-6:])[:300]}")
    if things := checklist.left(trip.todo):
        lines.append(f"✅ {things}" + ("" if things.endswith("done.") else " (tick off with `/trip ready`)"))
    else:
        lines.append("📋 What to do before you go: `/trip ready` makes a list for this trip.")
    lines.append("🗺️ Day-by-day plan ready: `/trip show`" if trip.itinerary
                 else f"🗺️ No day-by-day plan yet: say **plan my {short} trip**.")
    lines.append("*(`/settings set trip_reminders off` stops these.)*")
    return "\n".join(lines)


async def _none() -> None:
    return None


KEPT = "the traveler KEPT this one"


def _kept_place(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": p["name"], "category": p.get("category") or "place", "rating": p.get("rating") or None, "price": p.get("price") or None,
        "address": ((p.get("address") or "")[:80] + (f" | their note: {p['note'][:120]}" if p.get("note") else "")).strip(" |"),
        "lat": p["lat"], "lon": p["lon"], "place_id": None,
        "maps_url": p.get("maps") or f"https://www.google.com/maps/search/?api=1&query={p['lat']:.6f},{p['lon']:.6f}", "query": KEPT,
    }


def by_hand(p: dict[str, Any]) -> dict[str, Any]:
    """A place the traveler put in the plan, so a later rewrite knows it."""
    return {**_kept_place(p), "query": "put in the plan by the traveler"}


def _compact_place(p: NearbyPlace, query: str) -> dict[str, Any]:
    return {
        "name": p.name, "category": p.category, "rating": p.rating, "price": p.price_level,
        "address": (p.address or "")[:80], "lat": p.latitude, "lon": p.longitude,
        "place_id": p.place_id, "maps_url": p.maps_url, "query": query,
    }


_ID_WAY = re.compile(r"(?:[ \t]*·)?[ \t]*🧭?[ \t]*\[(?P<name>[^\]\n]*)\]\(\s*(?P<kind>D)(?P<n>\d{1,2})\s*\)")
_ID_PLACE = re.compile(r"\[(?P<name>[^\]\n]*)\]\(\s*(?P<kind>P)(?P<n>\d{1,2})\s*\)")


def drop_unknown_ids(text: str, count: int) -> str:
    """The writer sometimes makes up a place ID (only 1 to `count` exist): keep the name, drop the link."""
    def known(m: re.Match[str]) -> str:
        if 1 <= int(m["n"]) <= count:
            return m[0]
        return m["name"] if m["kind"] == "P" else ""
    return _ID_PLACE.sub(known, _ID_WAY.sub(known, text))


def expand_place_links(text: str, places: list[dict[str, Any]]) -> str:
    """Turn (P3)/(D3) placeholders into real Google Maps / transit-directions links."""
    text = drop_unknown_ids(text, len(places))

    def sub(m: re.Match[str]) -> str:
        kind, idx = m[1].upper(), int(m[2]) - 1
        if not (0 <= idx < len(places)):
            return ""
        p = places[idx]
        if kind == "P":
            return f"(<{p['maps_url']}>)"
        return f"(<{build_directions_url(p['name'], p['lat'], p['lon'], p.get('place_id'), mode='transit')}>)"
    text = re.sub(r"\(\s*([PD])(\d{1,2})\s*\)", sub, text)
    return text


# ----------------------------------------------------------------------------
# The saved trip in the chat context (1.3.0: today's section, not the whole trip)
# ----------------------------------------------------------------------------
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_WD = r"(?:mon|tue(?:s)?|wed(?:nes)?|thu(?:r(?:s)?)?|fri|sat(?:ur)?|sun)(?:day)?\.?"
_ORD = r"(?:st|nd|rd|th)?"
# What may stand before a day heading: spaces, list dashes, #, **, __, emoji (anything that is not a word).
_HEAD_LEAD = re.compile(r"^[^\w]*")
# After that lead: "Day 2" and/or a weekday, then a date ("Nov 14th", "14 November", "11/14").
_HEAD_DAY_N = re.compile(r"day\s*(\d{1,2})\b", re.IGNORECASE)
_HEAD_WD = re.compile(_WD + r",?\s+", re.IGNORECASE)
_HEAD_DATE = re.compile(
    r"(?<![a-z\d/])(?:(?P<mon>" + _MON + r")\s+(?P<d>\d{1,2})" + _ORD + r"\b"
    r"|(?P<d2>\d{1,2})" + _ORD + r"\s+(?:of\s+)?(?P<mon2>" + _MON + r")(?![a-z])"
    r"|(?P<m3>\d{1,2})/(?P<d3>\d{1,2})\b(?!/))"
    r"(?:,?\s*\d{4}\b)?",
    re.IGNORECASE,
)
_HEAD_SEP = re.compile(r"^\s*[:·•|,\-–—(*_]")
_AFTER_DAYS = re.compile(r"^[^\w]*before you go\b", re.IGNORECASE)
_LINK = re.compile(r"\[([^\]\n]*)\]\((?:<https?://[^>\n]*>|https?://[^)\s]*)\)")
_BARE_TARGET = re.compile(r"\s*\((?:<https?://[^>\n]*>|https?://[^)\s]*)\)")
TODAY_SECTION_CHARS = 4000        # per day section in the chat context, after link targets are removed
HEADING_TITLE_CHARS = 48          # a heading has little text after its date ("· Mitte & Kreuzberg")
MAX_EXTRA_DAYS = 2                # other days added because the question names them
_unparsed_logged: set[tuple[str, float]] = set()


def _trip_year_date(trip: Trip, month: int, day: int, today: date) -> date | None:
    """month/day as a date in the trip's year(s), preferring one inside the trip's dates."""
    start, end = trip.start_date, trip.end_date
    years = sorted({d.year for d in (start, end) if d} or {today.year})
    fallback: date | None = None
    for year in years:
        try:
            found = date(year, month, day)
        except ValueError:
            continue
        if (start is None or found >= start) and (end is None or found <= end):
            return found
        fallback = fallback or found
    return fallback if len(years) == 1 else None


def _heading_date(line: str, trip: Trip, today: date) -> date | None:
    """The date a line stands for when it is a day heading of the itinerary, else None.
    Headings: "**Fri Nov 13**", "## Friday, November 13th", "🗓️ Saturday, 14 November", "- Sat 11/14",
    "Day 2: Museums", "**Day 2 · Sat Nov 14 · Mitte**". A sentence that merely starts with a date
    ("Monday Nov 16 the museums are closed.") is not one: after the date a heading has nothing, or a
    separator and a short title."""
    if len(line) > 160:
        return None
    lead = _HEAD_LEAD.match(line).group(0)
    marked = "#" in lead or "**" in lead or "__" in lead
    rest = line[len(lead):]
    day_n: int | None = None
    if m := _HEAD_DAY_N.match(rest):
        day_n = int(m.group(1))
        rest = rest[m.end():]
        after_n = rest
        rest = re.sub(r"^\s*[:·•|,\-–—(]*\s*", "", rest)
    has_wd = False
    if m := _HEAD_WD.match(rest):
        has_wd = True
        rest = rest[m.end():]
    found: date | None = None
    if m := _HEAD_DATE.match(rest):
        if m["mon"]:
            month, day = _MONTHS[m["mon"].lower()[:3]], int(m["d"])
        elif m["mon2"]:
            month, day = _MONTHS[m["mon2"].lower()[:3]], int(m["d2"])
        else:
            month, day = int(m["m3"]), int(m["d3"])
            if not (has_wd or marked or day_n):        # a bare "11/14 ..." could be anything
                return None
        tail = rest[m.end():]
        if not 1 <= month <= 12:
            return None
        found = _trip_year_date(trip, month, day, today)
    elif day_n is not None and not has_wd and trip.start_date and 1 <= day_n <= MAX_TRIP_DAYS + 1:
        tail = after_n
        found = trip.start_date + timedelta(days=day_n - 1)
    else:
        return None
    if found is None:
        return None
    title = tail.strip().strip("*_#) ").strip()
    if not title:
        return found
    if not _HEAD_SEP.match(tail) or len(title) > HEADING_TITLE_CHARS:
        return None
    if not marked and title.endswith((".", "!", "?")):   # an unmarked "Sat Nov 14: we sleep in." is prose
        return None
    return found


def itinerary_days(trip: Trip, today: date | None = None) -> list[tuple[date, str]]:
    """The saved itinerary cut into its day sections: (date, text of that day), in order."""
    today = today or date.today()
    days: list[tuple[date, list[str]]] = []
    current: list[str] | None = None
    for line in (trip.itinerary or "").splitlines():
        found = _heading_date(line, trip, today)
        if found is not None:
            current = [line]
            days.append((found, current))
        elif _AFTER_DAYS.match(line):
            current = None
        elif current is not None:
            current.append(line)
    return [(d, "\n".join(lines).strip()) for d, lines in days]


def compact_section(text: str, limit: int = TODAY_SECTION_CHARS) -> str:
    """A day section for the chat context: link targets removed (the visible names stay; a section
    with Google Maps links is mostly URL), and if it is still longer than `limit`, cut after the last
    whole line that fits, never inside a line."""
    text = _LINK.sub(lambda m: m.group(1), text)
    text = _BARE_TARGET.sub("", text)
    text = re.sub(r"[ \t]*·[ \t]*🧭", "", text)           # the directions icon is nothing without its link
    if len(text) <= limit:
        return text
    kept: list[str] = []
    used = 0
    for line in text.splitlines():
        if used + len(line) + 1 > limit:
            break
        kept.append(line)
        used += len(line) + 1
    return "\n".join(kept + ["(rest of this day left out for length: `/itinerary show`)"])


def mentioned_days(prompt: str, trip: Trip, today: date | None = None) -> list[date]:
    """Days other than today that a chat message asks about: "tomorrow", "the day after tomorrow",
    "yesterday", a weekday name, or a date ("Nov 15", "15 November", "11/15", "the 15th")."""
    today = today or date.today()
    text = " ".join((prompt or "").lower().split())
    if not text:
        return []
    section_dates = [d for d, _ in itinerary_days(trip, today)]
    found: list[date] = []

    def add(d: date | None) -> None:
        if d is not None and d != today and d not in found:
            found.append(d)

    if re.search(r"\bday after (?:tomorrow|tmrw|tmr)\b", text):
        add(today + timedelta(days=2))
        text = re.sub(r"\bday after (?:tomorrow|tmrw|tmr)\b", " ", text)
    if re.search(r"\b(?:tomorrow|tmrw|tmr)\b", text):
        add(today + timedelta(days=1))
    if re.search(r"\byesterday\b", text):
        add(today - timedelta(days=1))
    for index, name in enumerate(_WEEKDAYS):
        if re.search(rf"\b{name}s?\b", text):
            same = [d for d in section_dates if d.weekday() == index]
            ahead = [d for d in same if d >= today]
            if ahead or same:
                add((ahead or same)[0])
            else:                                         # no such section: the next such weekday
                add(today + timedelta(days=(index - today.weekday()) % 7 or 7))
    for m in _HEAD_DATE.finditer(text):
        if m["mon"]:
            add(_trip_year_date(trip, _MONTHS[m["mon"][:3]], int(m["d"]), today))
        elif m["mon2"]:
            add(_trip_year_date(trip, _MONTHS[m["mon2"][:3]], int(m["d2"]), today))
        elif 1 <= int(m["m3"]) <= 12:
            add(_trip_year_date(trip, int(m["m3"]), int(m["d3"]), today))
    for m in re.finditer(r"\b(?:the )?(\d{1,2})(?:st|nd|rd|th)\b", text):
        for d in section_dates:
            if d.day == int(m.group(1)):
                add(d)
    return found


def _day_label(d: date) -> str:
    return f"{d:%a %b} {d.day}"


def today_section(trip: Trip, today: date | None = None, prompt: str = "") -> str:
    """The itinerary as ordinary chat gets it: today's section, plus the section of another day
    the message asks about ("tomorrow", "Saturday", "Nov 15"). When today has no section, one line
    saying where the plan picks up. Only when no day sections can be recognised at all does it fall
    back to the start of the whole itinerary (the 1.2.0 behaviour), so the plan is never lost."""
    today = today or date.today()
    if not trip.itinerary:
        return ""
    days = itinerary_days(trip, today)
    if not days:
        key = (trip.destination, trip.updated_at)
        if key not in _unparsed_logged:
            _unparsed_logged.add(key)
            logger.info("No day sections recognised in the %s itinerary; sending its first 5,000 "
                        "characters with chat, as before 1.3.0.", trip.destination)
        return "Itinerary:\n" + trip.itinerary[:5000]
    by_date: dict[date, str] = {}
    for d, text in days:
        by_date.setdefault(d, text)
    parts: list[str] = []
    if today in by_date:
        parts.append("Today's plan (only this part of the itinerary is shown here; the whole one is saved, "
                     "`/itinerary show`):\n" + compact_section(by_date[today]))
    else:
        upcoming = [(d, text) for d, text in days if d > today]
        if upcoming:
            d, text = upcoming[0]
            first = next((ln.strip(" *#_-") for ln in compact_section(text).splitlines()[1:]
                          if ln.strip(" *#_-")), "")
            parts.append(f"The itinerary has no section for today ({_day_label(today)}). Next planned day: "
                         f"{_day_label(d)}" + (f": {first[:140]}" if first else "")
                         + " (whole itinerary: `/itinerary show`).")
        else:
            parts.append(f"The itinerary has no section for today ({_day_label(today)}); the whole plan is "
                         "saved (`/itinerary show`).")
    for d in mentioned_days(prompt, trip, today)[:MAX_EXTRA_DAYS] if prompt else []:
        if d in by_date:
            parts.append(f"The traveler asks about {_day_label(d)}. That day's plan:\n"
                         + compact_section(by_date[d]))
        else:
            parts.append(f"The traveler asks about {_day_label(d)}: the itinerary has no section for that day.")
    return "\n\n".join(parts)


def trip_context(trip: Trip, today: date | None = None, full: bool = False, prompt: str = "") -> str:
    """What a reply should know about a saved trip. Ordinary chat gets today's section of the
    itinerary (`today` is the date where the traveler is) and the section of any other day the
    message (`prompt`) asks about; `full=True`, used for explicit questions about the trip, sends
    the whole itinerary as before 1.3.0."""
    today = today or date.today()
    day = trip.day_number(today)
    head = f"=== SAVED TRIP ===\n{trip.destination}, {trip.date_label()}; interests: {trip.interests or 'n/a'}"
    if day:
        head += f"\nThe traveler is ON this trip now: today is Day {day} ({today:%a %b} {today.day})."
    elif trip.start:
        head += f" ({trip.countdown(today)})"            # 1.6.0: "in 97 days", "ended 3 days ago"
    if trip.notes:
        head += "\nThe traveler's own notes for this trip: " + "; ".join(trip.notes[-8:])[:600]
    if trip.bookings:
        head += "\nBooked for this trip (booking codes are in the NineS window, under Trips):\n" + bookings.for_prompt(trip.bookings)
    if trip.spent or trip.budget:
        head += "\n" + spending.for_prompt(trip.spent, trip.budget)
    if not trip.itinerary:
        return head
    if full:
        return head + "\nItinerary:\n" + trip.itinerary[:5000]
    return head + "\n" + today_section(trip, today, prompt)


def is_on_trip(trip: Trip | None, lat: float | None, lon: float | None, today: date | None = None) -> bool:
    """Is the traveler at this trip's destination, during the trip? Within ~37 miles of it, and (1.6.0)
    not more than a day before the first day or after the last one: a trip that is months away does not
    count just because its destination is close to home. The day of slack covers time zones. `today` is
    the date where the traveler is (default: the PC's date)."""
    if not trip or lat is None or lon is None or (lat == 0 and lon == 0):
        return False
    today = today or date.today()
    first, last = trip.start_date, trip.end_date
    if last is not None and last < today - timedelta(days=1):
        return False
    if first is not None and first > today + timedelta(days=1):
        return False
    return haversine_meters(lat, lon, trip.lat, trip.lon) <= ON_TRIP_RADIUS_M


def active_trip_here(user_id: int, lat: float | None, lon: float | None,
                     today: date | None = None) -> Trip | None:
    """The saved trip the traveler is on right now, whichever trip is the focus: of all their trips, the
    first one (in progress before coming up before undated) that is_on_trip() here. None when there is
    none; never raises."""
    try:
        for trip in list_trips(user_id, today=today):
            if is_on_trip(trip, lat, lon, today):
                return trip
    except Exception:
        logger.warning("Could not check the saved trips against the current location", exc_info=True)
    return None
