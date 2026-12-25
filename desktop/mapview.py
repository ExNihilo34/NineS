"""The map: a native Qt Quick item that draws OpenStreetMap picture tiles, the trail and the markers with QPainter.

Tile rules followed (operations.osmfoundation.org/policies/tiles): the official https address, an honest name in the
User-Agent, a disk cache that obeys the server's caching headers, only the tiles in view (never a bulk download), and
the credit line always visible on the map. NINES_TILE_URL can point at another tile server.
"""
from __future__ import annotations

import bisect
import json
import math
import os
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Property, QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QRadialGradient, qRgb
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkDiskCache, QNetworkReply, QNetworkRequest
from PySide6.QtQuick import QQuickPaintedItem

TILE = 256
MAX_LAT = 85.05112878
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


def world_x(lon: float) -> float:
    return (lon + 180.0) / 360.0


def world_y(lat: float) -> float:
    lat = max(-MAX_LAT, min(MAX_LAT, lat))
    s = math.sin(math.radians(lat))
    return 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)


def lat_of(y: float) -> float:
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y))))


def color_table(stops: list[tuple[int, str]]) -> list[int]:
    """256 colors from a few (grey level, color) stops: how a map tile is redrawn in NineS's own colors."""
    out = []
    marks = [(g, QColor(c)) for g, c in stops]
    for g in range(256):
        lo = max((m for m in marks if m[0] <= g), key=lambda m: m[0], default=marks[0])
        hi = min((m for m in marks if m[0] >= g), key=lambda m: m[0], default=marks[-1])
        t = 0.0 if hi[0] == lo[0] else (g - lo[0]) / (hi[0] - lo[0])
        a, b = lo[1], hi[1]
        out.append(qRgb(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                        round(a.blue() + (b.blue() - a.blue()) * t)))
    return out


# In OpenStreetMap's standard style land is ~240, water ~200, white roads 255, big roads 170-215, names below 120.
DARK = [(0, "#d5e0f7"), (90, "#a9badb"), (140, "#5d7098"), (172, "#3f5688"), (196, "#0b1730"), (204, "#0b1730"),
        (212, "#1a2740"), (224, "#152139"), (238, "#101a2e"), (244, "#111c31"), (249, "#1d2b49"), (255, "#2c3f66")]
LIGHT = [(0, "#33415e"), (110, "#6b7a99"), (160, "#a9b8d6"), (190, "#bfd3f2"), (204, "#c5d8f5"), (212, "#dce4f1"),
         (238, "#edf1f8"), (245, "#f1f4fa"), (255, "#ffffff")]


def ink_on(color: QColor) -> QColor:
    """White on deep colours, dark on light ones, so a number on a marker can always be read (as `Theme.ink`)."""
    def part(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    light = 0.2126 * part(color.redF()) + 0.7152 * part(color.greenF()) + 0.0722 * part(color.blueF())
    return QColor("#0b1220" if light > 0.19 else "#ffffff")


class Tiles(QObject):
    """One shared store of tiles: memory, then disk, then the network."""
    arrived = Signal()
    wanted = Signal(int, int, int, bool)          # painting happens on Qt Quick's drawing thread, downloads on the main one

    def __init__(self, cache_dir: Path, version: str, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.net = QNetworkAccessManager(self)
        disk = QNetworkDiskCache(self)
        disk.setCacheDirectory(str(cache_dir))
        disk.setMaximumCacheSize(256 * 1024 * 1024)
        self.net.setCache(disk)
        self.agent = f"NineS-Desktop/{version} (native travel companion)"
        self.url = os.environ.get("NINES_TILE_URL") or TILE_URL
        self.tables = {True: color_table(DARK), False: color_table(LIGHT)}
        self.images: OrderedDict[tuple, QImage] = OrderedDict()
        self.pending: dict[tuple, QNetworkReply] = {}
        self.failed: dict[tuple, int] = {}
        self.offline = os.environ.get("NINES_NO_TILES") == "1"
        self.lock = threading.Lock()
        self.wanted.connect(self._want, Qt.ConnectionType.QueuedConnection)

    def recolor(self, image: QImage, dark: bool) -> QImage:
        grey = image.convertToFormat(QImage.Format.Format_Grayscale8)
        indexed = QImage(grey.constBits(), grey.width(), grey.height(), grey.bytesPerLine(), QImage.Format.Format_Indexed8).copy()
        indexed.setColorTable(self.tables[dark])
        return indexed.convertToFormat(QImage.Format.Format_RGB32)

    def get(self, z: int, x: int, y: int, dark: bool, fetch: bool = True) -> Optional[QImage]:
        key = (z, x, y, dark)
        with self.lock:
            hit = self.images.get(key)
            if hit is not None:
                self.images.move_to_end(key)
                return hit
        if fetch and not self.offline and key not in self.pending and self.failed.get(key, 0) < 3:
            self.wanted.emit(z, x, y, dark)
        return None

    @Slot(int, int, int, bool)
    def _want(self, z: int, x: int, y: int, dark: bool) -> None:
        key = (z, x, y, dark)
        if key in self.pending or key in self.images or len(self.pending) >= 96:              # one very wide screen full
            return
        request = QNetworkRequest(QUrl(self.url.format(z=z, x=x, y=y)))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, self.agent)
        request.setTransferTimeout(15000)
        reply = self.net.get(request)
        self.pending[key] = reply

        def done() -> None:
            self.pending.pop(key, None)
            image = QImage()
            if reply.error() == QNetworkReply.NetworkError.NoError and image.loadFromData(reply.readAll()):
                ready = self.recolor(image, dark)
                with self.lock:
                    self.images[key] = ready
                    while len(self.images) > 700:
                        self.images.popitem(last=False)
                self.failed.pop(key, None)
                self.arrived.emit()
            else:
                self.failed[key] = self.failed.get(key, 0) + 1
            reply.deleteLater()
        reply.finished.connect(done)


class MapView(QQuickPaintedItem):
    """Properties: lat, lon, zoom, dark, trail (JSON lines), markers (JSON list). Dragging and wheel zoom are wired in QML."""
    tiles: Optional[Tiles] = None
    viewChanged = Signal()
    lookChanged = Signal()
    dataChanged = Signal()
    replayChanged = Signal()

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._lat, self._lon, self._zoom, self._dark = 20.0, 0.0, 2.0, True
        self._trail_json, self._markers_json = "", ""
        self._paths: list[tuple[QPainterPath, float]] = []
        self._markers: list[dict] = []
        self._selected = -1
        self._lines: list[list[list[float]]] = []
        self._pace: list[tuple[float, int, int]] = []           # playback: (weight so far, line, point)
        self._replay = -1.0
        self._accent, self._accent2 = QColor("#6ea8ff"), QColor("#9b7bff")
        self._cover_left = self._cover_right = 0.0
        self._flying = False
        self.setAntialiasing(True)
        self.setRenderTarget(QQuickPaintedItem.RenderTarget.FramebufferObject)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(30)
        self._soon.timeout.connect(self.update)
        if self.tiles is not None:
            self.tiles.arrived.connect(self._later)
        self.widthChanged.connect(self.viewChanged)
        self.heightChanged.connect(self.viewChanged)

    @Slot()
    def _later(self) -> None:
        if self.isVisible() and not self._soon.isActive():
            self._soon.start()

    # - properties -
    def _view(self, name: str, value: float) -> None:
        if getattr(self, name) != value:
            setattr(self, name, value)
            self.viewChanged.emit()
            self.update()

    lat = Property(float, lambda s: s._lat, lambda s, v: s._view("_lat", max(-MAX_LAT, min(MAX_LAT, v))), notify=viewChanged)
    lon = Property(float, lambda s: s._lon, lambda s, v: s._view("_lon", ((v + 180.0) % 360.0) - 180.0), notify=viewChanged)
    zoom = Property(float, lambda s: s._zoom, lambda s, v: s._view("_zoom", max(1.5, min(18.0, v))), notify=viewChanged)

    def _set_dark(self, value: bool) -> None:
        if value != self._dark:
            self._dark = value
            self.lookChanged.emit()
            self.update()
    dark = Property(bool, lambda s: s._dark, _set_dark, notify=lookChanged)

    def _set_accent(self, value: QColor) -> None:
        self._accent = QColor(value)
        self.lookChanged.emit()
        self.update()
    accent = Property(QColor, lambda s: s._accent, _set_accent, notify=lookChanged)

    def _set_accent2(self, value: QColor) -> None:
        self._accent2 = QColor(value)
        self.lookChanged.emit()
        self.update()
    accent2 = Property(QColor, lambda s: s._accent2, _set_accent2, notify=lookChanged)

    def _set_trail(self, value: str) -> None:
        self._trail_json = value
        self._paths = []
        try:
            lines = json.loads(value) if value else []
        except ValueError:
            lines = []
        lines = [[(*p, 0.0) if len(p) == 2 else p for p in line] for line in lines]      # a plan has no times
        self._lines = [line for line in lines if len(line) > 1]
        self._pace = self._paced()
        newest = max((line[-1][2] for line in lines if line), default=0.0)
        for line in lines:
            if len(line) < 2:
                continue
            path = QPainterPath()
            last_x = None
            for lat, lon, _ in line:
                x, y = world_x(lon), world_y(lat)
                if last_x is None or abs(x - last_x) > 0.5:        # across the date line: lift the pen
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
                last_x = x
            age = (newest - line[-1][2]) / 86400.0
            self._paths.append((path, max(0.35, 1.0 - age / 60.0)))
        self.dataChanged.emit()
        self.update()
    trail = Property(str, lambda s: s._trail_json, _set_trail, notify=dataChanged)

    # - playing it back -
    def _paced(self) -> list[tuple[float, int, int]]:
        """Playback runs by distance, with a little time for the pauses: a night at home takes a blink, not a minute."""
        out: list[tuple[float, int, int]] = []
        total = 0.0
        for i, line in enumerate(self._lines):
            for j, (lat, lon, at) in enumerate(line):
                if j:
                    before = line[j - 1]
                    step = math.hypot((lat - before[0]) * 111_320, (lon - before[1]) * 111_320 * math.cos(math.radians(lat)))
                    total += math.sqrt(step) * 6 + min(900.0, at - before[2]) * 0.02
                elif i:
                    total += 60.0
                out.append((total, i, j))
        return out

    def _set_replay(self, value: float) -> None:
        value = -1.0 if value < 0 else min(1.0, value)
        if value != self._replay:
            self._replay = value
            self.replayChanged.emit()
            self.update()
    replay = Property(float, lambda s: s._replay, _set_replay, notify=replayChanged)

    def _head(self) -> Optional[tuple[int, int, float, float, float]]:
        """Where the playback is: (line, point behind, lat, lon, time)."""
        if self._replay < 0 or not self._pace:
            return None
        goal = self._replay * self._pace[-1][0]
        k = bisect.bisect_left(self._pace, goal, key=lambda x: x[0])
        weight, i, j = self._pace[min(k, len(self._pace) - 1)]
        b = self._lines[i][j]
        if j == 0:
            return i, 0, *b
        a, start = self._lines[i][j - 1], self._pace[k - 1][0]
        f = (goal - start) / (weight - start) if weight > start else 1.0
        return i, j - 1, *(x + (y - x) * f for x, y in zip(a, b))

    @Slot(result="QVariantMap")
    def head(self) -> dict:
        spot = self._head()
        return {"lat": spot[2], "lon": spot[3], "at": spot[4]} if spot else {}

    def _set_markers(self, value: str) -> None:
        self._markers_json = value
        try:
            self._markers = [m for m in (json.loads(value) if value else []) if m.get("lat") or m.get("lon")]
        except (ValueError, AttributeError):
            self._markers = []
        self._selected = -1
        self.dataChanged.emit()
        self.update()
    markers = Property(str, lambda s: s._markers_json, _set_markers, notify=dataChanged)

    def _set_selected(self, value: int) -> None:
        if value != self._selected:
            self._selected = value
            self.dataChanged.emit()
            self.update()
    selected = Property(int, lambda s: s._selected, _set_selected, notify=dataChanged)

    def _set_cover_left(self, value: float) -> None:
        self._cover_left = value
        self.dataChanged.emit()
    coverLeft = Property(float, lambda s: s._cover_left, _set_cover_left, notify=dataChanged)

    def _set_cover_right(self, value: float) -> None:
        self._cover_right = value
        self.dataChanged.emit()
    coverRight = Property(float, lambda s: s._cover_right, _set_cover_right, notify=dataChanged)

    # - geometry -
    def _scale(self) -> float:
        return TILE * 2.0 ** self._zoom

    def _origin(self) -> tuple[float, float]:
        s = self._scale()
        return world_x(self._lon) * s - self.width() / 2, world_y(self._lat) * s - self.height() / 2

    @Slot(float, float, result=QPointF)
    def project(self, lat: float, lon: float) -> QPointF:
        s, (ox, oy) = self._scale(), self._origin()
        x = world_x(lon) * s - ox
        if x < -s / 2:
            x += s
        elif x > s / 2 + self.width():
            x -= s
        return QPointF(x, world_y(lat) * s - oy)

    @Slot(float, float)
    def pan(self, dx: float, dy: float) -> None:
        s = self._scale()
        y = max(0.0, min(1.0, world_y(self._lat) - dy / s))
        self._lon = (((world_x(self._lon) - dx / s) % 1.0) * 360.0) - 180.0
        self._lat = max(-MAX_LAT, min(MAX_LAT, lat_of(y)))
        self.viewChanged.emit()
        self.update()

    @Slot(float, float, float)
    def zoomAt(self, x: float, y: float, delta: float) -> None:
        """Zoom while the spot under the pointer stays where it is."""
        new = max(1.5, min(18.0, self._zoom + delta))
        if new == self._zoom:
            return
        ox, oy = self._origin()
        s = self._scale()
        wx, wy = (ox + x) / s, (oy + y) / s
        self._zoom = new
        s = self._scale()
        self._lon = (((wx - (x - self.width() / 2) / s) % 1.0) * 360.0) - 180.0
        self._lat = max(-MAX_LAT, min(MAX_LAT, lat_of(max(0.0, min(1.0, wy - (y - self.height() / 2) / s)))))
        self.viewChanged.emit()
        self.update()

    @Slot(str, float, result=str)
    def fit(self, points: str, pad: float) -> str:
        """The view that shows every [lat, lon] of `points`: JSON {lat, lon, zoom}."""
        try:
            spots = [(world_x(p[1]), world_y(p[0])) for p in json.loads(points) if p[0] or p[1]]
        except (ValueError, TypeError, IndexError):
            spots = []
        if not spots or self.width() <= 0:
            return ""
        x0, x1 = min(p[0] for p in spots), max(p[0] for p in spots)
        y0, y1 = min(p[1] for p in spots), max(p[1] for p in spots)
        free = self.width() - self._cover_left - self._cover_right
        w, h = max(60.0, free - 2 * pad), max(60.0, self.height() - 2 * pad)
        zoom = min(math.log2(w / TILE / max(x1 - x0, 1e-9)), math.log2(h / TILE / max(y1 - y0, 1e-9)), 17.0)
        return json.dumps({"lat": lat_of((y0 + y1) / 2), "lon": (x0 + x1) / 2 * 360 - 180, "zoom": max(1.5, zoom)})

    @Slot(float, float, float, result=QPointF)
    def centered(self, lat: float, lon: float, zoom: float) -> QPointF:
        """The view center (x = lon, y = lat) that puts a spot in the middle of what the panels leave free."""
        shift = (self._cover_left - self._cover_right) / 2 / (TILE * 2.0 ** max(1.5, min(18.0, zoom)))
        return QPointF((((world_x(lon) - shift) % 1.0) * 360.0) - 180.0, lat)

    def _set_flying(self, value: bool) -> None:
        if value != self._flying:
            self._flying = value
            self.lookChanged.emit()
            self.update()
    # While the map flies it draws what it has and asks for nothing: the levels in between are gone before they arrive.
    flying = Property(bool, lambda s: s._flying, _set_flying, notify=lookChanged)

    @Slot(float, float, float)
    def expect(self, lat: float, lon: float, zoom: float) -> None:
        """A flight begins: ask for the tiles of the place it lands on, so that they are there when it does."""
        if self.tiles is None:
            return
        zoom = max(1.5, min(18.0, zoom))
        s = TILE * 2.0 ** zoom
        for z, tx, ty, _ in self._grid(self.width(), self.height(), world_x(lon) * s - self.width() / 2, world_y(lat) * s - self.height() / 2, zoom):
            self.tiles.get(z, tx, ty, self._dark)

    @staticmethod
    def _grid(w: float, h: float, ox: float, oy: float, zoom: float) -> list[tuple[int, int, int, QRectF]]:
        """The tiles that cover a view: (level, column, row, where it is drawn)."""
        z = max(1, min(19, round(zoom + 0.15)))
        size = TILE * 2.0 ** (zoom - z)
        n = 2 ** z
        return [(z, tx % n, ty, QRectF(tx * size - ox, ty * size - oy, size + 0.6, size + 0.6))
                for ty in range(max(0, math.floor(oy / size)), min(n - 1, math.floor((oy + h) / size)) + 1)
                for tx in range(math.floor(ox / size), math.floor((ox + w) / size) + 1)]

    @Slot(float, float, result=int)
    def markerAt(self, x: float, y: float) -> int:
        best, found = 18.0 ** 2, -1
        for i, m in enumerate(self._markers):
            p = self.project(m["lat"], m["lon"])
            d = (p.x() - x) ** 2 + (p.y() - y) ** 2
            if d <= best:
                best, found = d, i
        return found

    # - drawing -
    def paint(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(QRectF(0, 0, w, h), QColor("#101a2e" if self._dark else "#edf1f8"))
        s, (ox, oy) = self._scale(), self._origin()
        if self.tiles is not None:
            self._paint_tiles(painter, w, h, ox, oy)
        for wrap in (-1, 0, 1):
            if wrap * s - ox > w or (wrap + 1) * s - ox < 0:
                continue
            painter.save()
            painter.translate(wrap * s - ox, -oy)
            painter.scale(s, s)
            head = self._head()
            paths = self._paths
            if head is not None:
                paths = [(p, 0.16) for p, _ in self._paths] + [(p, 1.0) for p, _ in self._paths[:head[0]]]
                done = QPainterPath()
                line = self._lines[head[0]]
                done.moveTo(world_x(line[0][1]), world_y(line[0][0]))
                for lat, lon, _ in line[1:head[1] + 1]:
                    done.lineTo(world_x(lon), world_y(lat))
                done.lineTo(world_x(head[3]), world_y(head[2]))
                paths.append((done, 1.0))
            for path, strength in paths:
                for width, alpha in ((9.0, 0.10), (5.0, 0.22), (2.2, 0.95)):
                    color = QColor(self._accent)
                    color.setAlphaF(alpha * strength)
                    pen = QPen(color, width)
                    pen.setCosmetic(True)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                    painter.strokePath(path, pen)
            painter.restore()
        now = self._head()
        for i, m in enumerate(self._markers):
            if i != self._selected and (now is None or m.get("at", 0) <= now[4]):
                self._paint_marker(painter, m, False)
        if 0 <= self._selected < len(self._markers):
            self._paint_marker(painter, self._markers[self._selected], True)
        if now is not None:
            self._paint_marker(painter, {"lat": now[2], "lon": now[3], "size": 8.0, "color": self._accent}, True)

    def _paint_tiles(self, painter: QPainter, w: float, h: float, ox: float, oy: float) -> None:
        for z, tx, ty, target in self._grid(w, h, ox, oy, self._zoom):
            image = self.tiles.get(z, tx, ty, self._dark, fetch=not self._flying)
            if image is not None:
                painter.drawImage(target, image)
                continue
            for up in range(1, 5):                               # a blurry parent is better than a hole
                if z - up < 1:
                    break
                parent = self.tiles.get(z - up, tx >> up, ty >> up, self._dark, fetch=False)
                if parent is not None:
                    part = TILE / 2 ** up
                    painter.drawImage(target, parent, QRectF((tx % 2 ** up) * part, (ty % 2 ** up) * part, part, part))
                    break

    def _paint_marker(self, painter: QPainter, m: dict, chosen: bool) -> None:
        p = self.project(m["lat"], m["lon"])
        if not (-40 < p.x() < self.width() + 40 and -40 < p.y() < self.height() + 40):
            return
        color = QColor(m.get("color") or self._accent2)
        r = float(m.get("size") or 6.0) * (1.35 if chosen else 1.0)
        glow = QRadialGradient(p, r * 2.8)
        soft, clear = QColor(color), QColor(color)
        soft.setAlphaF(0.55 if chosen else 0.32)
        clear.setAlphaF(0.0)
        glow.setColorAt(0.0, soft)
        glow.setColorAt(1.0, clear)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(p, r * 2.8, r * 2.8)
        painter.setPen(QPen(QColor("#ffffff"), 2.0 if chosen else 1.5))
        painter.setBrush(color)
        painter.drawEllipse(p, r, r)
        label = m.get("label")
        if label:
            painter.setPen(ink_on(color))
            font = painter.font()
            font.setPixelSize(max(9, round(r * 1.15)))
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QRectF(p.x() - r, p.y() - r, 2 * r, 2 * r), Qt.AlignmentFlag.AlignCenter, str(label))
