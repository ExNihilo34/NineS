"""2.11.0: the photos and videos the owner takes with the phone, tied to time and place for the digests.

The phone's camera roll reaches the Photos library on the Oracle computer through iCloud. NineS reads
that library's own index over SSH (read-only, never the originals' full files), keeps only what the
phone's camera took (no screenshots, no saved or received images), and matches every shot to a place:

- the shot's own GPS tag when it has one, named after the nearest point of NineS's own GPS trail;
- otherwise the trail point closest in time (within 45 minutes).

Shots taken close together at one place become one "moment". For the biggest moments, Oracle's model
looks at a small preview of the best shot and writes one line about it, so the digest can say what the
day looked like. Those lines are kept in data/photo_captions.json, so each photo is looked at once.
Nothing leaves home: the previews go from the Oracle computer to this PC and back to Oracle.

Settings in .env: PHONE_PHOTOS=on|off (on when ORACLE_SSH is set), PHOTOS_SSH (default ORACLE_SSH),
PHOTOS_LIBRARY (default the Mac's ~/Pictures/Photos Library.photoslibrary).
"""
from __future__ import annotations

import asyncio
import base64
import bisect
import json
import logging
import math
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("nines.photos")

APPLE_EPOCH = 978307200          # Photos counts seconds from 2001-01-01
DEFAULT_LIBRARY = "$HOME/Pictures/Photos Library.photoslibrary"
MOMENT_GAP_S = 45 * 60
TRAIL_MATCH_S = 45 * 60
NEAR_TRAIL_M = 1500
CELL = 0.02                      # degrees; about 1.4 miles north to south
CAPTION_PROMPT = ("Describe what this phone photo shows in one plain sentence of at most 20 words: the scene, "
                  "food, place or activity. Do not guess names of people or exact places.")

# Only the phone's own camera (back = 1, front = 2), no screenshots, nothing in the trash or hidden.
QUERY = """select a.ZUUID uuid, a.ZDATECREATED + {epoch} ts, a.ZKIND kind, a.ZLATITUDE lat, a.ZLONGITUDE lon,
 a.ZDURATION dur, a.ZDIRECTORY dir, a.ZFAVORITE fav, coalesce(a.ZOVERALLAESTHETICSCORE, 0) score
 from ZASSET a join ZADDITIONALASSETATTRIBUTES b on b.ZASSET = a.Z_PK
 where a.ZTRASHEDSTATE = 0 and a.ZHIDDEN = 0 and a.ZISDETECTEDSCREENSHOT = 0 and a.ZKINDSUBTYPE != 10
 and b.ZIMPORTEDBY in (1, 2) and a.ZDATECREATED between {since} and {until}
 order by a.ZDATECREATED {order} limit {limit};"""
BLOCKED = ("The Mac doesn't let NineS see the photos yet. On the Mac, open System Settings, General, Sharing, press the i next to "
           "Remote Login and turn on \"Allow full disk access for remote users\". That lets everyone who may sign in to "
           "the Mac from afar read all its files, so only do it if that is just you.")
ASLEEP = "The Mac with your photos doesn't answer. It may be asleep; try again when it's on."


def why_not(exc: Exception) -> str:
    """What to tell the owner when the library can't be read (macOS guards it: support.apple.com/guide/mac-help/mchlp1066)."""
    return BLOCKED if "authorization denied" in str(exc) or "not permitted" in str(exc) else ASLEEP


SAFE_ID = re.compile(r"[0-9A-Fa-f-]{8,64}")             # ids and folders go into a command line: nothing else may
SAFE_DIR = re.compile(r"[0-9A-Za-z]{1,4}")
THUMBS_KEPT = 600                # small pictures kept in memory (about 25 kB each)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


@dataclass
class Shot:
    uuid: str
    ts: float
    video: bool
    lat: Optional[float]
    lon: Optional[float]
    seconds: float = 0.0
    directory: str = ""
    favorite: bool = False
    score: float = 0.0
    place: str = ""

    @classmethod
    def from_row(cls, row: dict) -> "Shot":
        lat, lon = row.get("lat"), row.get("lon")
        has_gps = isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 \
            and -180 < lon <= 180 and not (lat == 0 and lon == 0)
        return cls(uuid=str(row["uuid"]), ts=float(row["ts"]), video=int(row.get("kind") or 0) == 1,
                   lat=float(lat) if has_gps else None, lon=float(lon) if has_gps else None,
                   seconds=float(row.get("dur") or 0), directory=str(row.get("dir") or ""),
                   favorite=bool(row.get("fav")), score=float(row.get("score") or 0))


@dataclass
class Moment:
    place: str
    start: float
    end: float
    shots: list[Shot] = field(default_factory=list)
    caption: str = ""

    @property
    def photos(self) -> int:
        return sum(not s.video for s in self.shots)

    @property
    def videos(self) -> int:
        return sum(s.video for s in self.shots)

    @property
    def video_seconds(self) -> int:
        return int(sum(s.seconds for s in self.shots if s.video))

    def best(self) -> Shot:
        return max(self.shots, key=lambda s: (s.favorite, not s.video, s.score))

    def line(self, local: Callable[[float], str]) -> str:
        bits = []
        if self.photos:
            bits.append(f"{self.photos} photo{'s' if self.photos != 1 else ''}")
        if self.videos:
            m, s = divmod(self.video_seconds, 60)
            bits.append(f"{self.videos} video{'s' if self.videos != 1 else ''} ({m}:{s:02d})")
        text = f"{local(self.start)} @ {self.place or 'an unknown place'}: {', '.join(bits)}"
        if self.caption:
            text += f". One of them shows: {self.caption}"
        return text


def label_of(point: dict) -> str:
    hood, city = point.get("neighborhood") or "", point.get("city") or ""
    return f"{hood}, {city}" if hood and city and hood != city else (hood or city)


def place_shots(shots: list[Shot], trail: list[dict]) -> None:
    """Give every shot a place name from NineS's own GPS trail (see the module note)."""
    named = [p for p in trail if label_of(p)]
    # Only the points around a shot are measured: a year of trail and hundreds of shots would take minutes otherwise.
    cells: dict[tuple[int, int], dict[tuple, dict]] = {}
    for p in named:
        spot = (round(p["latitude"], 4), round(p["longitude"], 4))
        cells.setdefault((math.floor(spot[0] / CELL), math.floor(spot[1] / CELL)), {})[spot] = p
    named.sort(key=lambda p: float(p["recorded_at"]))
    times = [float(p["recorded_at"]) for p in named]
    for s in shots:
        s.place = ""
        if not named:
            continue
        if s.lat is not None:
            row, col = math.floor(s.lat / CELL), math.floor(s.lon / CELL)
            wide = min(20, math.ceil(1 / max(0.05, math.cos(math.radians(s.lat)))))
            around = [p for r in (-1, 0, 1) for c in range(-wide, wide + 1) for p in cells.get((row + r, col + c), {}).values()]
            near = min(around, key=lambda p: haversine_m(s.lat, s.lon, p["latitude"], p["longitude"]), default=None)
            if near and haversine_m(s.lat, s.lon, near["latitude"], near["longitude"]) <= NEAR_TRAIL_M:
                s.place = label_of(near)
                continue
        at = bisect.bisect(times, s.ts)
        when = min(named[max(0, at - 1):at + 1], key=lambda p: abs(float(p["recorded_at"]) - s.ts))
        if abs(float(when["recorded_at"]) - s.ts) <= TRAIL_MATCH_S and s.lat is None:
            s.place = label_of(when)


def group_moments(shots: list[Shot]) -> list[Moment]:
    moments: list[Moment] = []
    for s in sorted(shots, key=lambda x: x.ts):
        cur = moments[-1] if moments else None
        if cur and s.ts - cur.end <= MOMENT_GAP_S and s.place == cur.place:
            cur.shots.append(s)
            cur.end = s.ts
        else:
            moments.append(Moment(place=s.place, start=s.ts, end=s.ts, shots=[s]))
    return moments


class PhonePhotos:
    """Reads the phone's shots for a period and turns them into digest lines (and preview pictures)."""

    def __init__(self, link: Any, library: str = DEFAULT_LIBRARY, captions_path: Optional[Path] = None,
                 describer: Any = None) -> None:
        self.link = link                    # services.oracle.OracleLink (anything with async run(cmd, timeout))
        self.library = library or DEFAULT_LIBRARY
        self.describer = describer          # async (jpeg, instruction) -> str, e.g. OracleBackend.describe_image
        self.captions_path = captions_path
        self._captions: dict[str, str] = {}
        self._lock = threading.Lock()
        self.last_error = ""
        self.last_count: Optional[int] = None
        self.known: dict[str, Shot] = {}    # shots the desktop has been told about; only these can be asked for
        self._thumbs: dict[str, bytes] = {}
        if captions_path and captions_path.exists():
            try:
                self._captions = json.loads(captions_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                logger.warning("photo_captions.json could not be read; starting it again")

    def _db(self) -> str:
        return f'file:{self.library}/database/Photos.sqlite?immutable=1'

    async def shots(self, since_ts: float, until_ts: float, newest: int = 0) -> list[Shot]:
        """The period's shots, oldest first. With `newest`, only that many, counted back from the end."""
        sql = QUERY.format(epoch=APPLE_EPOCH, since=float(since_ts) - APPLE_EPOCH, until=float(until_ts) - APPLE_EPOCH,
                           order="desc" if newest else "asc", limit=int(newest) or 2000)
        sql = " ".join(sql.split())
        try:
            raw = await self.link.run(f"sqlite3 -readonly -json \"{self._db()}\" '{sql}'", timeout=40)
        except Exception as exc:
            self.last_error = str(exc)[:200]        # the health page tells it too, whoever asked (3.15.2)
            raise
        self.last_error = ""
        text = raw.decode("utf-8", "replace").strip()
        rows = json.loads(text) if text else []
        return sorted((Shot.from_row(r) for r in rows), key=lambda s: s.ts)

    async def preview(self, shot: Shot) -> bytes:
        """The small JPEG preview Photos keeps for the shot (videos too: their first frame)."""
        d, u, lib = shot.directory, shot.uuid, self.library
        cmd = (f'f="{lib}/resources/derivatives/{d}/{u}_1_105_c.jpeg"; '
               f'[ -f "$f" ] || f="{lib}/resources/derivatives/masters/{d}/{u}_4_5005_c.jpeg"; '
               '[ -f "$f" ] && base64 -i "$f"')
        try:
            data = await self.link.run(cmd, timeout=30)
        except Exception:
            return b""
        try:
            return base64.b64decode(data) if data.strip() else b""
        except ValueError:
            return b""

    # - for the desktop program (3.6.0) -
    async def page(self, until_ts: float, trail_since: Callable, count: int = 300) -> tuple[list[Moment], float]:
        """The newest `count` shots before `until_ts` as moments, newest first, and where the next page starts (0 = none).
        Nothing is described here: only descriptions the digests already made are shown."""
        shots = await self.shots(0, until_ts, newest=count)
        if not shots:
            return [], 0.0
        more = shots[0].ts - 1 if len(shots) >= count else 0.0
        trail = await trail_since(shots[0].ts - TRAIL_MATCH_S)
        await asyncio.to_thread(place_shots, shots, trail)
        self.known.update((s.uuid, s) for s in shots)
        moments = group_moments(shots)
        for m in moments:
            m.caption = next((self._captions[s.uuid] for s in m.shots if s.uuid in self._captions), "")
        return moments[::-1], more

    async def thumbs(self, ids: list[str]) -> dict[str, bytes]:
        """The small pictures for shots the desktop was told about, all fetched in one go."""
        want = [self.known[i] for i in ids if i in self.known and i not in self._thumbs]
        want = [s for s in want if SAFE_ID.fullmatch(s.uuid) and SAFE_DIR.fullmatch(s.directory)]
        if want:
            here = f'{self.library}/resources/derivatives'
            names = " ".join(f"{s.directory}/{s.uuid}" for s in want)
            raw = await self.link.run(
                f'for p in {names}; do echo "@${{p#*/}}"; f="{here}/masters/${{p}}_4_5005_c.jpeg"; '
                f'[ -f "$f" ] || f="{here}/${{p}}_1_105_c.jpeg"; [ -f "$f" ] && base64 -i "$f"; done; true', timeout=40)
            for part in raw.decode("ascii", "replace").split("@")[1:]:
                name, _, body = part.partition("\n")
                try:
                    picture = base64.b64decode(body) if body.strip() else b""
                except ValueError:
                    picture = b""
                if picture:
                    self._thumbs[name.strip()] = picture
            while len(self._thumbs) > THUMBS_KEPT:
                self._thumbs.pop(next(iter(self._thumbs)))
        return {i: self._thumbs[i] for i in ids if i in self._thumbs}

    def _save_captions(self) -> None:
        if not self.captions_path:
            return
        with self._lock:
            tmp = self.captions_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._captions, indent=0), encoding="utf-8")
            tmp.replace(self.captions_path)

    async def caption(self, shot: Shot) -> str:
        if shot.uuid in self._captions:
            return self._captions[shot.uuid]
        if self.describer is None:
            return ""
        jpeg = await self.preview(shot)
        if not jpeg:
            return ""
        try:
            text = " ".join((await self.describer(jpeg, CAPTION_PROMPT)).split())[:200]
        except Exception as exc:
            logger.info("No description for a photo (%s)", exc)
            return ""
        if text:
            self._captions[shot.uuid] = text
            self._save_captions()
        return text

    async def moments(self, since_ts: float, until_ts: float, trail: list[dict], max_captions: int = 6,
                      place_filter: Optional[Callable[[Shot], bool]] = None) -> list[Moment]:
        """The period's moments, oldest first, the biggest ones described. [] when photos are off or
        unreachable (the reason is kept in last_error for /health)."""
        try:
            shots = await self.shots(since_ts, until_ts)
        except Exception as exc:
            self.last_error = str(exc)[:200]
            logger.warning("Phone photos could not be read (%s); the digest goes without them", exc)
            return []
        self.last_error = ""
        place_shots(shots, trail)
        if place_filter is not None:
            shots = [s for s in shots if place_filter(s)]
        self.last_count = len(shots)
        moments = group_moments(shots)
        for m in sorted(moments, key=lambda x: (-len(x.shots), x.start))[:max_captions]:
            m.caption = await self.caption(m.best())
        return moments

    async def previews_for(self, moments: list[Moment], limit: int = 4) -> list[tuple[str, bytes]]:
        """Up to `limit` preview pictures for the post: the best shot of the biggest described moments."""
        out: list[tuple[str, bytes]] = []
        for i, m in enumerate(sorted((m for m in moments if m.caption), key=lambda x: -len(x.shots))[:limit]):
            jpeg = await self.preview(m.best())
            if jpeg:
                out.append((f"moment_{i + 1}.jpg", jpeg))
        return out


def photo_lines(moments: list[Moment], local: Callable[[float], str], limit: int = 30) -> str:
    if not moments:
        return "none"
    lines = [m.line(local) for m in moments]
    if len(lines) > limit:                        # keep the biggest moments, still in time order
        keep = set(id(m) for m in sorted(moments, key=lambda x: -len(x.shots))[:limit])
        lines = [m.line(local) for m in moments if id(m) in keep]
    total_p = sum(m.photos for m in moments)
    total_v = sum(m.videos for m in moments)
    return f"{total_p} photos and {total_v} videos in all.\n" + "\n".join(lines)


def photo_footer(moments: list[Moment]) -> str:
    """The small line under a digest that carries preview pictures."""
    p = sum(m.photos for m in moments)
    v = sum(m.videos for m in moments)
    parts = [f"{p} photo{'s' if p != 1 else ''}"] + ([f"{v} video{'s' if v != 1 else ''}"] if v else [])
    places = len({m.place for m in moments if m.place})
    where = f" at {places} place{'s' if places != 1 else ''}" if places else ""
    return f"From your phone: {' and '.join(parts)}{where}. A few are below."
