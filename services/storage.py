from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import aiosqlite


def _dist_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


@dataclass
class UserLocationState:
    user_id: int
    latitude: float
    longitude: float
    neighborhood: str
    city: str
    region: str
    country: str
    country_code: str
    formatted_address: str
    accuracy_m: float | None
    updated_at: float
    last_notified_lat: float | None
    last_notified_lon: float | None
    last_notified_neighborhood: str | None
    last_notified_at: float | None
    proactive_enabled: bool
    active_destination: str | None
    departure_date: str | None
    trip_notes: str | None
    dwell_anchor_lat: float | None = None
    dwell_anchor_lon: float | None = None
    dwell_started_at: float | None = None
    active_stop_id: int | None = None
    hotel_name: str | None = None
    hotel_address: str | None = None
    hotel_lat: float | None = None
    hotel_lon: float | None = None

    @property
    def current_dwell_minutes(self) -> float:
        if self.dwell_started_at is None:
            return 0.0
        return max(0.0, (self.updated_at - self.dwell_started_at) / 60.0)


@dataclass
class TripStop:
    id: int
    user_id: int
    latitude: float
    longitude: float
    neighborhood: str
    city: str
    country: str
    country_code: str
    formatted_address: str
    arrived_at: float
    last_seen_at: float
    duration_minutes: float


@dataclass
class JournalEntry:
    id: int
    user_id: int
    entry_type: str
    title: str
    body: str
    latitude: float
    longitude: float
    neighborhood: str
    city: str
    country: str
    country_code: str
    weather_summary: str
    media_url: str | None
    rating: int | None
    created_at: float


@dataclass
class StrategyProfile:
    user_id: int
    learned_preferences: list[str] = field(default_factory=list)
    communication_rules: list[str] = field(default_factory=list)
    preferred_walk_miles: float = 0.75
    effective_distance_meters: float | None = None
    effective_dwell_minutes: int | None = None
    effective_cooldown_minutes: int | None = None
    last_reflection_at: float | None = None
    reflection_summary: str = ""
    signal_count_since_reflection: int = 0


class CompanionStorage:
    """Async SQLite store for GPS state, dwell stops, travel journal, and self-improving strategy."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    async def init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            await db.execute("PRAGMA synchronous=NORMAL")
            await db.execute("PRAGMA busy_timeout=10000")
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS user_state (
                    user_id INTEGER PRIMARY KEY,
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    neighborhood TEXT DEFAULT '',
                    city TEXT DEFAULT '',
                    region TEXT DEFAULT '',
                    country TEXT DEFAULT '',
                    country_code TEXT DEFAULT '',
                    formatted_address TEXT DEFAULT '',
                    accuracy_m REAL,
                    updated_at REAL NOT NULL,
                    last_notified_lat REAL,
                    last_notified_lon REAL,
                    last_notified_neighborhood TEXT,
                    last_notified_at REAL,
                    proactive_enabled INTEGER DEFAULT 1,
                    active_destination TEXT,
                    departure_date TEXT,
                    trip_notes TEXT,
                    dwell_anchor_lat REAL,
                    dwell_anchor_lon REAL,
                    dwell_started_at REAL,
                    active_stop_id INTEGER,
                    hotel_name TEXT,
                    hotel_address TEXT,
                    hotel_lat REAL,
                    hotel_lon REAL
                )
                """
            )
            for col_def in (
                "dwell_anchor_lat REAL",
                "dwell_anchor_lon REAL",
                "dwell_started_at REAL",
                "active_stop_id INTEGER",
                "hotel_name TEXT",
                "hotel_address TEXT",
                "hotel_lat REAL",
                "hotel_lon REAL",
            ):
                try:
                    await db.execute(f"ALTER TABLE user_state ADD COLUMN {col_def}")
                except Exception:
                    pass

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS location_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    neighborhood TEXT,
                    city TEXT,
                    country TEXT,
                    source TEXT DEFAULT 'gps',
                    recorded_at REAL NOT NULL
                )
                """
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_user_time "
                "ON location_history (user_id, recorded_at)"
            )
            # 2.1.0: which device sent the point (OwnTracks' two-letter tracker id or device name), so two
            # phones on one link can be told apart. Older rows stay NULL.
            try:
                await db.execute("ALTER TABLE location_history ADD COLUMN device TEXT")
            except Exception:
                pass

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_stops (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    neighborhood TEXT DEFAULT '',
                    city TEXT DEFAULT '',
                    country TEXT DEFAULT '',
                    country_code TEXT DEFAULT '',
                    formatted_address TEXT DEFAULT '',
                    arrived_at REAL NOT NULL,
                    last_seen_at REAL NOT NULL,
                    duration_minutes REAL NOT NULL DEFAULT 0
                )
                """
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_stops_user_time "
                "ON trip_stops (user_id, arrived_at)"
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS travel_journal (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    entry_type TEXT NOT NULL DEFAULT 'note',
                    title TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL DEFAULT '',
                    latitude REAL DEFAULT 0.0,
                    longitude REAL DEFAULT 0.0,
                    neighborhood TEXT DEFAULT '',
                    city TEXT DEFAULT '',
                    country TEXT DEFAULT '',
                    country_code TEXT DEFAULT '',
                    weather_summary TEXT DEFAULT '',
                    media_url TEXT,
                    rating INTEGER,
                    created_at REAL NOT NULL
                )
                """
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_journal_user_time "
                "ON travel_journal (user_id, created_at)"
            )
            # 4.3.0: entries taken out of the journal wait here, so taking one out can be undone.
            await db.execute("CREATE TABLE IF NOT EXISTS travel_journal_removed AS SELECT * FROM travel_journal WHERE 0")

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS recommendation_outcomes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    place_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    distance_miles REAL NOT NULL,
                    maps_url TEXT DEFAULT '',
                    recommended_at REAL NOT NULL,
                    visited INTEGER DEFAULT 0,
                    visited_at REAL
                )
                """
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_rec_user_time "
                "ON recommendation_outcomes (user_id, recommended_at)"
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS feedback_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    sentiment TEXT NOT NULL,
                    emoji TEXT NOT NULL,
                    message_excerpt TEXT DEFAULT '',
                    neighborhood TEXT DEFAULT '',
                    city TEXT DEFAULT '',
                    created_at REAL NOT NULL
                )
                """
            )

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS user_strategy_profile (
                    user_id INTEGER PRIMARY KEY,
                    learned_preferences_json TEXT DEFAULT '[]',
                    communication_rules_json TEXT DEFAULT '[]',
                    preferred_walk_miles REAL DEFAULT 0.75,
                    effective_distance_meters REAL,
                    effective_dwell_minutes INTEGER,
                    effective_cooldown_minutes INTEGER,
                    last_reflection_at REAL,
                    reflection_summary TEXT DEFAULT '',
                    signal_count_since_reflection INTEGER DEFAULT 0
                )
                """
            )
            # Conversation memory: every question and answer, so NineS still remembers the
            # chat after the background service restarts it. Older turns get folded into a
            # running summary (conversation_summary) instead of being resent every time.
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_conversation_user ON conversation_turns (user_id, id)"
            )
            # One full neighborhood report per neighborhood visited: when each one was last briefed.
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS neighborhood_briefings (
                    user_id INTEGER NOT NULL,
                    place_key TEXT NOT NULL,
                    briefed_at REAL NOT NULL,
                    PRIMARY KEY (user_id, place_key)
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_summary (
                    user_id INTEGER PRIMARY KEY,
                    summary TEXT NOT NULL DEFAULT '',
                    through_turn_id INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL
                )
                """
            )
            # 1.3.0: where the last strategy reflection stood (time and newest chat turn), so the
            # nightly review can tell whether anything was said since. Additive; an existing
            # database simply gains the empty table (see get_reflection_state for the fallback).
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS reflection_state (
                    user_id INTEGER PRIMARY KEY,
                    last_reflected_at REAL NOT NULL DEFAULT 0,
                    last_reflected_turn_id INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            await db.commit()

    # -------------------------------------------------------------------------
    # Reflection bookkeeping (1.3.0)
    # -------------------------------------------------------------------------
    async def latest_conversation_turn_id(self, user_id: int) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT MAX(id) FROM conversation_turns WHERE user_id = ?", (user_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return int(row[0] or 0) if row else 0

    async def get_reflection_state(self, user_id: int) -> tuple[float, int] | None:
        """(when the last reflection ran, id of the newest chat turn it had seen), or None when
        no reflection has been recorded since 1.3.0."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT last_reflected_at, last_reflected_turn_id FROM reflection_state WHERE user_id = ?",
                (user_id,),
            ) as cursor:
                row = await cursor.fetchone()
                return (float(row[0] or 0.0), int(row[1] or 0)) if row else None

    async def save_reflection_state(self, user_id: int, turn_id: int, at: float | None = None) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO reflection_state (user_id, last_reflected_at, last_reflected_turn_id)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    last_reflected_at = excluded.last_reflected_at,
                    last_reflected_turn_id = excluded.last_reflected_turn_id
                """,
                (user_id, time.time() if at is None else at, int(turn_id)),
            )
            await db.commit()

    async def count_chat_turns_since_reflection(self, user_id: int) -> int:
        """Questions the traveler asked (user rows in conversation_turns) since the last strategy
        reflection. GPS stops, visits and reactions are not counted here. A database from before
        1.3.0 has no reflection_state row yet: then turns newer than the strategy profile's
        last_reflection_at count (all of them if there never was a reflection)."""
        state = await self.get_reflection_state(user_id)
        async with aiosqlite.connect(self.db_path) as db:
            if state is not None:
                query = ("SELECT COUNT(*) FROM conversation_turns WHERE user_id = ? AND role = 'user' AND id > ?")
                args: tuple[Any, ...] = (user_id, state[1])
            else:
                async with db.execute(
                    "SELECT last_reflection_at FROM user_strategy_profile WHERE user_id = ?", (user_id,)
                ) as cursor:
                    prof_row = await cursor.fetchone()
                since = float(prof_row[0] or 0.0) if prof_row else 0.0
                query = ("SELECT COUNT(*) FROM conversation_turns WHERE user_id = ? AND role = 'user' "
                         "AND created_at > ?")
                args = (user_id, since)
            async with db.execute(query, args) as cursor:
                row = await cursor.fetchone()
                return int(row[0]) if row else 0

    # -------------------------------------------------------------------------
    # Conversation memory
    # -------------------------------------------------------------------------
    async def add_conversation_turns(self, user_id: int, question: str, answer: str) -> int:
        """Store one exchange (two rows) and return the id of the answer row."""
        now = time.time()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO conversation_turns (user_id, role, content, created_at) VALUES (?, 'user', ?, ?)",
                (user_id, question, now),
            )
            cur = await db.execute(
                "INSERT INTO conversation_turns (user_id, role, content, created_at) VALUES (?, 'assistant', ?, ?)",
                (user_id, answer, now),
            )
            await db.commit()
            return cur.lastrowid or 0

    async def get_conversation_turns(
        self, user_id: int, after_id: int = 0, limit: int = 16
    ) -> list[dict[str, Any]]:
        """The newest `limit` turns after `after_id`, oldest first."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT id, role, content, created_at FROM conversation_turns
                WHERE user_id = ? AND id > ?
                ORDER BY id DESC LIMIT ?
                """,
                (user_id, after_id, limit),
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in reversed(rows)]

    async def count_conversation_turns(self, user_id: int, after_id: int = 0) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT COUNT(*) FROM conversation_turns WHERE user_id = ? AND id > ?",
                (user_id, after_id),
            ) as cursor:
                row = await cursor.fetchone()
                return int(row[0]) if row else 0

    async def get_conversation_summary(self, user_id: int) -> tuple[str, int]:
        """(running summary of older turns, id of the last turn it covers)."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT summary, through_turn_id FROM conversation_summary WHERE user_id = ?",
                (user_id,),
            ) as cursor:
                row = await cursor.fetchone()
                return (row[0] or "", int(row[1] or 0)) if row else ("", 0)

    async def save_conversation_summary(self, user_id: int, summary: str, through_turn_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO conversation_summary (user_id, summary, through_turn_id, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    summary = excluded.summary,
                    through_turn_id = excluded.through_turn_id,
                    updated_at = excluded.updated_at
                """,
                (user_id, summary, through_turn_id, time.time()),
            )
            await db.commit()

    async def clear_conversation(self, user_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM conversation_turns WHERE user_id = ?", (user_id,))
            await db.execute("DELETE FROM conversation_summary WHERE user_id = ?", (user_id,))
            await db.commit()

    async def prune_conversations(self, keep_days: int = 30, keep_turns: int = 400) -> int:
        """Drop turns older than `keep_days` (their gist lives on in the summary), and never
        keep more than `keep_turns` per user."""
        cutoff = time.time() - keep_days * 86400
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("DELETE FROM conversation_turns WHERE created_at < ?", (cutoff,))
            removed = cur.rowcount or 0
            cur = await db.execute(
                """
                DELETE FROM conversation_turns WHERE id IN (
                    SELECT id FROM (
                        SELECT id, ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY id DESC) AS rn
                        FROM conversation_turns
                    ) WHERE rn > ?
                )
                """,
                (keep_turns,),
            )
            removed += cur.rowcount or 0
            await db.commit()
            return removed

    async def prune_history(self, keep_days: int) -> int:
        if keep_days <= 0:
            return 0
        cutoff = time.time() - keep_days * 86400
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "DELETE FROM location_history WHERE recorded_at < ?", (cutoff,)
            )
            await db.commit()
            return cursor.rowcount or 0

    async def get_user_state(self, user_id: int) -> UserLocationState | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM user_state WHERE user_id = ?", (user_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if not row:
                    return None
                return self._row_to_state(row)

    async def upsert_location(
        self,
        user_id: int,
        latitude: float,
        longitude: float,
        neighborhood: str,
        city: str,
        region: str,
        country: str,
        country_code: str,
        formatted_address: str,
        accuracy_m: float | None = None,
        source: str = "gps",
        dwell_minutes_threshold: int = 15,
        dwell_radius_meters: float = 120.0,
        recorded_at: float | None = None,
        device: str | None = None,
    ) -> UserLocationState:
        # When the phone sent this point (OwnTracks queues points while offline),
        # falling back to now. Dwell times and the trip timeline use it.
        now = recorded_at if recorded_at else time.time()
        prev = await self.get_user_state(user_id)

        anchor_lat = latitude
        anchor_lon = longitude
        started_at = now
        active_stop_id: int | None = None

        if (
            prev is not None
            and prev.dwell_anchor_lat is not None
            and prev.dwell_anchor_lon is not None
            and prev.dwell_started_at is not None
        ):
            dist = _dist_meters(prev.dwell_anchor_lat, prev.dwell_anchor_lon, latitude, longitude)
            if dist <= dwell_radius_meters:
                anchor_lat = prev.dwell_anchor_lat
                anchor_lon = prev.dwell_anchor_lon
                started_at = prev.dwell_started_at
                active_stop_id = prev.active_stop_id

        dwell_mins = max(0.0, (now - started_at) / 60.0)
        new_stop_created = False

        async with aiosqlite.connect(self.db_path) as db:
            if dwell_mins >= dwell_minutes_threshold:
                if active_stop_id is None:
                    cur = await db.execute(
                        """
                        INSERT INTO trip_stops (
                            user_id, latitude, longitude, neighborhood, city,
                            country, country_code, formatted_address,
                            arrived_at, last_seen_at, duration_minutes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            user_id,
                            anchor_lat,
                            anchor_lon,
                            neighborhood,
                            city,
                            country,
                            country_code,
                            formatted_address,
                            started_at,
                            now,
                            round(dwell_mins, 1),
                        ),
                    )
                    active_stop_id = cur.lastrowid
                    new_stop_created = True
                else:
                    await db.execute(
                        """
                        UPDATE trip_stops
                        SET last_seen_at = ?,
                            duration_minutes = ?
                        WHERE id = ? AND user_id = ?
                        """,
                        (now, round(dwell_mins, 1), active_stop_id, user_id),
                    )

            await db.execute(
                """
                INSERT INTO user_state (
                    user_id, latitude, longitude, neighborhood, city, region,
                    country, country_code, formatted_address, accuracy_m,
                    updated_at, proactive_enabled,
                    dwell_anchor_lat, dwell_anchor_lon, dwell_started_at, active_stop_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    latitude = excluded.latitude,
                    longitude = excluded.longitude,
                    neighborhood = excluded.neighborhood,
                    city = excluded.city,
                    region = excluded.region,
                    country = excluded.country,
                    country_code = excluded.country_code,
                    formatted_address = excluded.formatted_address,
                    accuracy_m = excluded.accuracy_m,
                    updated_at = excluded.updated_at,
                    dwell_anchor_lat = excluded.dwell_anchor_lat,
                    dwell_anchor_lon = excluded.dwell_anchor_lon,
                    dwell_started_at = excluded.dwell_started_at,
                    active_stop_id = excluded.active_stop_id
                """,
                (
                    user_id,
                    latitude,
                    longitude,
                    neighborhood,
                    city,
                    region,
                    country,
                    country_code,
                    formatted_address,
                    accuracy_m,
                    now,
                    anchor_lat,
                    anchor_lon,
                    started_at,
                    active_stop_id,
                ),
            )

            await db.execute(
                """
                INSERT INTO location_history (
                    user_id, latitude, longitude, neighborhood, city, country, source, recorded_at, device
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, latitude, longitude, neighborhood, city, country, source, now,
                 (device or None) and str(device)[:40]),
            )
            await db.commit()

        # Check if this location matches any recently recommended place (within 180m)
        await self.match_visited_recommendations(user_id, latitude, longitude)
        if new_stop_created:
            await self.increment_strategy_signal(user_id)

        state = await self.get_user_state(user_id)
        assert state is not None
        return state

    async def set_hotel_base(
        self,
        user_id: int,
        hotel_name: str,
        hotel_address: str,
        hotel_lat: float,
        hotel_lon: float,
    ) -> None:
        existing = await self.get_user_state(user_id)
        now = time.time()
        async with aiosqlite.connect(self.db_path) as db:
            if existing is None:
                await db.execute(
                    """
                    INSERT INTO user_state (
                        user_id, latitude, longitude, updated_at,
                        hotel_name, hotel_address, hotel_lat, hotel_lon
                    ) VALUES (?, 0.0, 0.0, ?, ?, ?, ?, ?)
                    """,
                    (user_id, now, hotel_name, hotel_address, hotel_lat, hotel_lon),
                )
            else:
                await db.execute(
                    """
                    UPDATE user_state
                    SET hotel_name = ?,
                        hotel_address = ?,
                        hotel_lat = ?,
                        hotel_lon = ?
                    WHERE user_id = ?
                    """,
                    (hotel_name, hotel_address, hotel_lat, hotel_lon, user_id),
                )
            await db.commit()

    @staticmethod
    def _place_key(neighborhood: str, city: str) -> str:
        return f"{(neighborhood or '').strip().lower()}|{(city or '').strip().lower()}"

    async def mark_proactive_notified(
        self,
        user_id: int,
        latitude: float,
        longitude: float,
        neighborhood: str,
        city: str = "",
    ) -> None:
        now = time.time()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                UPDATE user_state
                SET last_notified_lat = ?,
                    last_notified_lon = ?,
                    last_notified_neighborhood = ?,
                    last_notified_at = ?
                WHERE user_id = ?
                """,
                (latitude, longitude, neighborhood, now, user_id),
            )
            if neighborhood or city:
                await db.execute(
                    """
                    INSERT INTO neighborhood_briefings (user_id, place_key, briefed_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, place_key) DO UPDATE SET briefed_at = excluded.briefed_at
                    """,
                    (user_id, self._place_key(neighborhood, city), now),
                )
            await db.commit()

    async def was_briefed_recently(
        self, user_id: int, neighborhood: str, city: str, within_hours: float
    ) -> bool:
        """True if this neighborhood already got its full report within the window, so a
        second visit the same day (back from lunch, out of the metro again) stays quiet."""
        if not (neighborhood or city):
            return False
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT briefed_at FROM neighborhood_briefings WHERE user_id = ? AND place_key = ?",
                (user_id, self._place_key(neighborhood, city)),
            ) as cursor:
                row = await cursor.fetchone()
        return bool(row) and (time.time() - float(row[0])) < within_hours * 3600

    async def set_proactive_enabled(self, user_id: int, enabled: bool) -> None:
        existing = await self.get_user_state(user_id)
        async with aiosqlite.connect(self.db_path) as db:
            if existing is None:
                await db.execute(
                    """
                    INSERT INTO user_state (
                        user_id, latitude, longitude, updated_at, proactive_enabled
                    ) VALUES (?, 0.0, 0.0, ?, ?)
                    """,
                    (user_id, time.time(), 1 if enabled else 0),
                )
            else:
                await db.execute(
                    "UPDATE user_state SET proactive_enabled = ? WHERE user_id = ?",
                    (1 if enabled else 0, user_id),
                )
            await db.commit()

    async def set_trip_details(
        self,
        user_id: int,
        destination: str,
        departure_date: str | None = None,
        trip_notes: str | None = None,
    ) -> None:
        existing = await self.get_user_state(user_id)
        async with aiosqlite.connect(self.db_path) as db:
            if existing is None:
                await db.execute(
                    """
                    INSERT INTO user_state (
                        user_id, latitude, longitude, updated_at,
                        active_destination, departure_date, trip_notes
                    ) VALUES (?, 0.0, 0.0, ?, ?, ?, ?)
                    """,
                    (user_id, time.time(), destination, departure_date, trip_notes),
                )
            else:
                await db.execute(
                    """
                    UPDATE user_state
                    SET active_destination = ?,
                        departure_date = COALESCE(?, departure_date),
                        trip_notes = COALESCE(?, trip_notes)
                    WHERE user_id = ?
                    """,
                    (destination, departure_date, trip_notes, user_id),
                )
            await db.commit()

    # -------------------------------------------------------------------------
    # Travel Log & Journal Methods
    # -------------------------------------------------------------------------
    async def add_journal_entry(
        self,
        user_id: int,
        entry_type: str,
        title: str,
        body: str,
        latitude: float = 0.0,
        longitude: float = 0.0,
        neighborhood: str = "",
        city: str = "",
        country: str = "",
        country_code: str = "",
        weather_summary: str = "",
        media_url: str | None = None,
        rating: int | None = None,
        created_at: float | None = None,
    ) -> JournalEntry:
        # 1.6.0: `created_at` back-dates an entry ("/log ... when:"); left out, it is now, as before.
        now = float(created_at) if created_at else time.time()
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO travel_journal (
                    user_id, entry_type, title, body,
                    latitude, longitude, neighborhood, city, country, country_code,
                    weather_summary, media_url, rating, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    entry_type,
                    title,
                    body,
                    latitude,
                    longitude,
                    neighborhood,
                    city,
                    country,
                    country_code,
                    weather_summary,
                    media_url,
                    rating,
                    now,
                ),
            )
            entry_id = cur.lastrowid or 0
            await db.commit()
        if rating is not None:
            await self.increment_strategy_signal(user_id)
        return JournalEntry(
            id=entry_id,
            user_id=user_id,
            entry_type=entry_type,
            title=title,
            body=body,
            latitude=latitude,
            longitude=longitude,
            neighborhood=neighborhood,
            city=city,
            country=country,
            country_code=country_code,
            weather_summary=weather_summary,
            media_url=media_url,
            rating=rating,
            created_at=now,
        )

    async def change_journal_entry(self, user_id: int, entry_id: int, body: str, rating: int | None) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("UPDATE travel_journal SET body = ?, rating = ? WHERE id = ? AND user_id = ?",
                                   (body, rating, entry_id, user_id))
            await db.commit()
            return cur.rowcount > 0

    async def set_journal_weather(self, user_id: int, entry_id: int, weather: str) -> None:
        """5.1.0: the weather of a note comes after the note itself is safe."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE travel_journal SET weather_summary = ? WHERE id = ? AND user_id = ?", (weather, entry_id, user_id))
            await db.commit()

    async def move_journal_entry(self, user_id: int, entry_id: int, back: bool = False) -> bool:
        """Takes an entry out of the journal (or, with `back`, puts it back as it was). One transaction: it is never in both or neither."""
        names = ("id, user_id, entry_type, title, body, latitude, longitude, neighborhood, city, country, country_code, "
                 "weather_summary, media_url, rating, created_at")
        old, new = "travel_journal", "travel_journal_removed"
        if back:
            old, new = new, old
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(f"INSERT INTO {new} ({names}) SELECT {names} FROM {old} WHERE id = ? AND user_id = ?", (entry_id, user_id))
            if cur.rowcount != 1:
                await db.rollback()
                return False
            await db.execute(f"DELETE FROM {old} WHERE id = ? AND user_id = ?", (entry_id, user_id))
            await db.commit()
            return True

    async def get_journal_entries(
        self, user_id: int, since_ts: float | None = None, limit: int = 50
    ) -> list[JournalEntry]:
        query = "SELECT * FROM travel_journal WHERE user_id = ?"
        params: list[Any] = [user_id]
        if since_ts is not None:
            query += " AND created_at >= ?"
            params.append(since_ts)
        query += " ORDER BY created_at ASC LIMIT ?"
        params.append(limit)

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, tuple(params)) as cursor:
                rows = await cursor.fetchall()
                return [
                    JournalEntry(
                        id=r["id"],
                        user_id=r["user_id"],
                        entry_type=r["entry_type"] or "note",
                        title=r["title"] or "",
                        body=r["body"] or "",
                        latitude=r["latitude"] or 0.0,
                        longitude=r["longitude"] or 0.0,
                        neighborhood=r["neighborhood"] or "",
                        city=r["city"] or "",
                        country=r["country"] or "",
                        country_code=r["country_code"] or "",
                        weather_summary=r["weather_summary"] or "",
                        media_url=r["media_url"],
                        rating=r["rating"],
                        created_at=r["created_at"],
                    )
                    for r in rows
                ]

    # -------------------------------------------------------------------------
    # Autonomous Strategy & Feedback Methods
    # -------------------------------------------------------------------------
    async def log_recommendations(
        self,
        user_id: int,
        places: list[dict[str, Any]],
    ) -> None:
        if not places:
            return
        now = time.time()
        async with aiosqlite.connect(self.db_path) as db:
            for p in places:
                await db.execute(
                    """
                    INSERT INTO recommendation_outcomes (
                        user_id, place_name, category, latitude, longitude,
                        distance_miles, maps_url, recommended_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        p["name"],
                        p["category"],
                        p["lat"],
                        p["lon"],
                        p["distance_miles"],
                        p.get("maps_url", ""),
                        now,
                    ),
                )
            await db.commit()

    async def match_visited_recommendations(
        self, user_id: int, lat: float, lon: float, match_radius_m: float = 180.0
    ) -> list[str]:
        """Mark recently recommended places (last 12h) as visited if user's GPS comes within 180m."""
        cutoff = time.time() - 12 * 3600
        now = time.time()
        matched_names: list[str] = []
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT id, place_name, latitude, longitude
                FROM recommendation_outcomes
                WHERE user_id = ? AND visited = 0 AND recommended_at >= ?
                """,
                (user_id, cutoff),
            ) as cursor:
                rows = await cursor.fetchall()

            for r in rows:
                d = _dist_meters(lat, lon, r["latitude"], r["longitude"])
                if d <= match_radius_m:
                    await db.execute(
                        "UPDATE recommendation_outcomes SET visited = 1, visited_at = ? WHERE id = ?",
                        (now, r["id"]),
                    )
                    matched_names.append(r["place_name"])
            if matched_names:
                await db.commit()
        if matched_names:
            await self.increment_strategy_signal(user_id, len(matched_names))
        return matched_names

    async def log_feedback(
        self,
        user_id: int,
        sentiment: str,
        emoji: str,
        message_excerpt: str,
        neighborhood: str = "",
        city: str = "",
    ) -> int:
        now = time.time()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO feedback_events (
                    user_id, sentiment, emoji, message_excerpt, neighborhood, city, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, sentiment, emoji, message_excerpt[:400], neighborhood, city, now),
            )
            await db.commit()
        return await self.increment_strategy_signal(user_id)

    async def increment_strategy_signal(self, user_id: int, delta: int = 1) -> int:
        prof = await self.get_strategy_profile(user_id)
        new_count = prof.signal_count_since_reflection + delta
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO user_strategy_profile (user_id, signal_count_since_reflection)
                VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    signal_count_since_reflection = ?
                """,
                (user_id, new_count, new_count),
            )
            await db.commit()
        return new_count

    async def get_strategy_profile(self, user_id: int) -> StrategyProfile:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM user_strategy_profile WHERE user_id = ?", (user_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if not row:
                    return StrategyProfile(user_id=user_id)
                try:
                    prefs = json.loads(row["learned_preferences_json"] or "[]")
                except Exception:
                    prefs = []
                try:
                    rules = json.loads(row["communication_rules_json"] or "[]")
                except Exception:
                    rules = []
                return StrategyProfile(
                    user_id=user_id,
                    learned_preferences=prefs if isinstance(prefs, list) else [],
                    communication_rules=rules if isinstance(rules, list) else [],
                    preferred_walk_miles=float(row["preferred_walk_miles"] or 0.75),
                    effective_distance_meters=row["effective_distance_meters"],
                    effective_dwell_minutes=row["effective_dwell_minutes"],
                    effective_cooldown_minutes=row["effective_cooldown_minutes"],
                    last_reflection_at=row["last_reflection_at"],
                    reflection_summary=row["reflection_summary"] or "",
                    signal_count_since_reflection=int(row["signal_count_since_reflection"] or 0),
                )

    async def save_strategy_profile(self, profile: StrategyProfile) -> None:
        now = time.time()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO user_strategy_profile (
                    user_id, learned_preferences_json, communication_rules_json,
                    preferred_walk_miles, effective_distance_meters,
                    effective_dwell_minutes, effective_cooldown_minutes,
                    last_reflection_at, reflection_summary, signal_count_since_reflection
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                ON CONFLICT(user_id) DO UPDATE SET
                    learned_preferences_json = excluded.learned_preferences_json,
                    communication_rules_json = excluded.communication_rules_json,
                    preferred_walk_miles = excluded.preferred_walk_miles,
                    effective_distance_meters = excluded.effective_distance_meters,
                    effective_dwell_minutes = excluded.effective_dwell_minutes,
                    effective_cooldown_minutes = excluded.effective_cooldown_minutes,
                    last_reflection_at = excluded.last_reflection_at,
                    reflection_summary = excluded.reflection_summary,
                    signal_count_since_reflection = 0
                """,
                (
                    profile.user_id,
                    json.dumps(profile.learned_preferences[:12]),
                    json.dumps(profile.communication_rules[:12]),
                    round(profile.preferred_walk_miles, 2),
                    profile.effective_distance_meters,
                    profile.effective_dwell_minutes,
                    profile.effective_cooldown_minutes,
                    now,
                    profile.reflection_summary[:1000],
                ),
            )
            await db.commit()

    async def reset_strategy_profile(self, user_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM user_strategy_profile WHERE user_id = ?", (user_id,))
            await db.commit()

    async def get_strategy_telemetry(self, user_id: int) -> dict[str, Any]:
        """Gather recent feedback events, recommendation visit rates, and top rated journal entries."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT sentiment, emoji, message_excerpt, neighborhood, city, created_at
                FROM feedback_events
                WHERE user_id = ?
                ORDER BY created_at DESC LIMIT 15
                """,
                (user_id,),
            ) as cur1:
                feedback = [dict(r) for r in await cur1.fetchall()]

            async with db.execute(
                """
                SELECT place_name, category, distance_miles, visited
                FROM recommendation_outcomes
                WHERE user_id = ?
                ORDER BY recommended_at DESC LIMIT 30
                """,
                (user_id,),
            ) as cur2:
                recs = [dict(r) for r in await cur2.fetchall()]

            async with db.execute(
                """
                SELECT title, body, neighborhood, city, rating
                FROM travel_journal
                WHERE user_id = ? AND rating IS NOT NULL
                ORDER BY created_at DESC LIMIT 15
                """,
                (user_id,),
            ) as cur3:
                rated_entries = [dict(r) for r in await cur3.fetchall()]

        return {
            "feedback": feedback,
            "recommendations": recs,
            "rated_journal_entries": rated_entries,
        }

    async def get_recent_history(self, user_id: int, limit: int = 5) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT latitude, longitude, neighborhood, city, country, source, recorded_at
                FROM location_history
                WHERE user_id = ?
                ORDER BY recorded_at DESC
                LIMIT ?
                """,
                (user_id, limit),
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def has_phone_points(self, user_id: int) -> bool:
        """3.15.2: has a phone ever sent a place (anything that is not a check-in by hand)?"""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT 1 FROM location_history WHERE user_id = ? AND source NOT LIKE '%checkin' "
                                  "AND source != 'discord_link' LIMIT 1", (user_id,)) as cursor:
                return await cursor.fetchone() is not None

    async def last_point_info(self, user_id: int) -> dict | None:
        """2.1.0: when the newest stored point was recorded, by which device and how it arrived. No position."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT recorded_at, source, device FROM location_history WHERE user_id = ? "
                "ORDER BY recorded_at DESC LIMIT 1",
                (user_id,),
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def get_stops_since(self, user_id: int, since_ts: float) -> list[TripStop]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM trip_stops
                WHERE user_id = ? AND last_seen_at >= ?
                ORDER BY arrived_at ASC
                """,
                (user_id, since_ts),
            ) as cursor:
                rows = await cursor.fetchall()
                return [
                    TripStop(
                        id=r["id"],
                        user_id=r["user_id"],
                        latitude=r["latitude"],
                        longitude=r["longitude"],
                        neighborhood=r["neighborhood"] or "",
                        city=r["city"] or "",
                        country=r["country"] or "",
                        country_code=r["country_code"] or "",
                        formatted_address=r["formatted_address"] or "",
                        arrived_at=r["arrived_at"],
                        last_seen_at=r["last_seen_at"],
                        duration_minutes=r["duration_minutes"],
                    )
                    for r in rows
                ]

    async def get_history_since(self, user_id: int, since_ts: float) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT latitude, longitude, neighborhood, city, country, source, recorded_at
                FROM location_history
                WHERE user_id = ? AND recorded_at >= ?
                ORDER BY recorded_at ASC
                """,
                (user_id, since_ts),
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    # -------------------------------------------------------------------------
    # 1.6.0: what is on record NEAR A PLACE (for questions about somewhere the traveler is not right now)
    # -------------------------------------------------------------------------
    @staticmethod
    def _near_box(lat: float, lon: float, radius_m: float) -> tuple[float, float, float, float]:
        """A latitude/longitude box that contains the circle; rows in it are then checked exactly."""
        d_lat = radius_m / 111_320.0
        d_lon = radius_m / (111_320.0 * max(1e-6, math.cos(math.radians(lat))))
        if d_lon >= 180.0 or lon - d_lon < -180.0 or lon + d_lon > 180.0:
            # Near a pole or across the date line: take every longitude (the exact check sorts it out).
            return lat - d_lat, lat + d_lat, -180.0, 180.0
        return lat - d_lat, lat + d_lat, lon - d_lon, lon + d_lon

    async def get_stops_near(
        self, user_id: int, lat: float, lon: float, radius_m: float, limit: int = 40
    ) -> list[TripStop]:
        """The traveler's recorded stops within radius_m of a point, newest first."""
        lat_lo, lat_hi, lon_lo, lon_hi = self._near_box(lat, lon, radius_m)
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM trip_stops
                WHERE user_id = ? AND latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?
                ORDER BY arrived_at DESC
                """,
                (user_id, lat_lo, lat_hi, lon_lo, lon_hi),
            ) as cursor:
                rows = await cursor.fetchall()
        stops: list[TripStop] = []
        for r in rows:
            if _dist_meters(lat, lon, r["latitude"], r["longitude"]) > radius_m:
                continue
            stops.append(
                TripStop(
                    id=r["id"],
                    user_id=r["user_id"],
                    latitude=r["latitude"],
                    longitude=r["longitude"],
                    neighborhood=r["neighborhood"] or "",
                    city=r["city"] or "",
                    country=r["country"] or "",
                    country_code=r["country_code"] or "",
                    formatted_address=r["formatted_address"] or "",
                    arrived_at=r["arrived_at"],
                    last_seen_at=r["last_seen_at"],
                    duration_minutes=r["duration_minutes"],
                )
            )
            if len(stops) >= limit:
                break
        return stops

    async def get_journal_entries_near(
        self,
        user_id: int,
        lat: float,
        lon: float,
        radius_m: float,
        limit: int = 40,
        include_digests: bool = False,
    ) -> list[JournalEntry]:
        """Journal entries written within radius_m of a point, newest first. Entries saved without a
        location (0, 0) are never "near" anything."""
        lat_lo, lat_hi, lon_lo, lon_hi = self._near_box(lat, lon, radius_m)
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM travel_journal
                WHERE user_id = ? AND latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?
                ORDER BY created_at DESC
                """,
                (user_id, lat_lo, lat_hi, lon_lo, lon_hi),
            ) as cursor:
                rows = await cursor.fetchall()
        entries: list[JournalEntry] = []
        for r in rows:
            e_lat, e_lon = r["latitude"] or 0.0, r["longitude"] or 0.0
            if e_lat == 0.0 and e_lon == 0.0:
                continue
            if not include_digests and (r["entry_type"] or "note") == "digest":
                continue
            if _dist_meters(lat, lon, e_lat, e_lon) > radius_m:
                continue
            entries.append(
                JournalEntry(
                    id=r["id"],
                    user_id=r["user_id"],
                    entry_type=r["entry_type"] or "note",
                    title=r["title"] or "",
                    body=r["body"] or "",
                    latitude=e_lat,
                    longitude=e_lon,
                    neighborhood=r["neighborhood"] or "",
                    city=r["city"] or "",
                    country=r["country"] or "",
                    country_code=r["country_code"] or "",
                    weather_summary=r["weather_summary"] or "",
                    media_url=r["media_url"],
                    rating=r["rating"],
                    created_at=r["created_at"],
                )
            )
            if len(entries) >= limit:
                break
        return entries

    async def get_known_place_names(self, user_id: int, limit: int = 300) -> list[str]:
        """Cities and neighborhoods the traveler has stopped in or written a journal note in (lowercase,
        most recent first). 1.6.0: lets "what did I do in munich" be noticed without a capital letter."""
        names: list[str] = []
        seen: set[str] = set()
        async with aiosqlite.connect(self.db_path) as db:
            for sql in (
                "SELECT city, neighborhood FROM trip_stops WHERE user_id = ? ORDER BY arrived_at DESC LIMIT 2000",
                "SELECT city, neighborhood FROM travel_journal WHERE user_id = ? ORDER BY created_at DESC LIMIT 2000",
            ):
                async with db.execute(sql, (user_id,)) as cur:
                    async for row in cur:
                        for value in row:
                            name = " ".join(str(value or "").lower().split())
                            if len(name) >= 4 and not name.startswith("unknown") and name not in seen:
                                seen.add(name)
                                names.append(name)
        return names[:limit]

    async def get_visits_near(
        self,
        user_id: int,
        lat: float,
        lon: float,
        radius_m: float,
        gap_hours: float = 36.0,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """When the traveler was within radius_m of a point, as visits: [{"first_ts", "last_ts", "points",
        "stops"}], newest first. Built from the GPS log and the recorded stops (the GPS log is pruned after a
        while, stops are kept); two sightings more than gap_hours apart are two visits."""
        lat_lo, lat_hi, lon_lo, lon_hi = self._near_box(lat, lon, radius_m)
        spans: list[tuple[float, float, int, int]] = []   # (from, to, gps points, stops)
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT latitude, longitude, recorded_at FROM location_history
                WHERE user_id = ? AND latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?
                ORDER BY recorded_at ASC
                """,
                (user_id, lat_lo, lat_hi, lon_lo, lon_hi),
            ) as cursor:
                async for r in cursor:
                    if _dist_meters(lat, lon, r["latitude"], r["longitude"]) <= radius_m:
                        spans.append((r["recorded_at"], r["recorded_at"], 1, 0))
            async with db.execute(
                """
                SELECT latitude, longitude, arrived_at, last_seen_at FROM trip_stops
                WHERE user_id = ? AND latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?
                """,
                (user_id, lat_lo, lat_hi, lon_lo, lon_hi),
            ) as cursor:
                async for r in cursor:
                    if _dist_meters(lat, lon, r["latitude"], r["longitude"]) <= radius_m:
                        spans.append((r["arrived_at"], max(r["arrived_at"], r["last_seen_at"] or 0), 0, 1))
        spans.sort(key=lambda sp: sp[0])
        gap = gap_hours * 3600.0
        visits: list[dict[str, Any]] = []
        for start, end, points, stops in spans:
            if visits and start - visits[-1]["last_ts"] <= gap:
                last = visits[-1]
                last["last_ts"] = max(last["last_ts"], end)
                last["points"] += points
                last["stops"] += stops
            else:
                visits.append({"first_ts": start, "last_ts": end, "points": points, "stops": stops})
        visits.reverse()
        return visits[:limit]

    @staticmethod
    def _row_to_state(row: aiosqlite.Row) -> UserLocationState:
        keys = row.keys()
        return UserLocationState(
            user_id=row["user_id"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            neighborhood=row["neighborhood"] or "",
            city=row["city"] or "",
            region=row["region"] or "",
            country=row["country"] or "",
            country_code=row["country_code"] or "",
            formatted_address=row["formatted_address"] or "",
            accuracy_m=row["accuracy_m"],
            updated_at=row["updated_at"],
            last_notified_lat=row["last_notified_lat"],
            last_notified_lon=row["last_notified_lon"],
            last_notified_neighborhood=row["last_notified_neighborhood"],
            last_notified_at=row["last_notified_at"],
            proactive_enabled=bool(row["proactive_enabled"]),
            active_destination=row["active_destination"],
            departure_date=row["departure_date"],
            trip_notes=row["trip_notes"],
            dwell_anchor_lat=row["dwell_anchor_lat"] if "dwell_anchor_lat" in keys else None,
            dwell_anchor_lon=row["dwell_anchor_lon"] if "dwell_anchor_lon" in keys else None,
            dwell_started_at=row["dwell_started_at"] if "dwell_started_at" in keys else None,
            active_stop_id=row["active_stop_id"] if "active_stop_id" in keys else None,
            hotel_name=row["hotel_name"] if "hotel_name" in keys else None,
            hotel_address=row["hotel_address"] if "hotel_address" in keys else None,
            hotel_lat=row["hotel_lat"] if "hotel_lat" in keys else None,
            hotel_lon=row["hotel_lon"] if "hotel_lon" in keys else None,
        )
