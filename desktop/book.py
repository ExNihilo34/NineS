"""A trip as a booklet (5.6.0): the map, the days and the notes of `trip_story` on paper. Qt writes the PDF, no program is needed for it."""
from __future__ import annotations

import html
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QCoreApplication, QEventLoop, QMarginsF, QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument

from desktop.mapview import MapView

INK, SOFT, ACCENT = "#17233c", "#56647d", "#2f5fd0"
WIDE, HIGH = 940, 500                  # the map on paper, in points of the screen; drawn at twice that


def chart(story: dict, patience: float = 6.0) -> Optional[QImage]:
    """The whole trip on a light map, whatever the window looks like. Waits a moment for map pictures that are not here
    yet; without a connection the way is drawn on what is there. None when the trip has no way and no places."""
    lines = [line for day in story["days"] for line in day["lines"]]
    pins = [{"lat": p["lat"], "lon": p["lon"], "size": 11, "label": str(n)} for n, day in enumerate(story["days"], 1) for p in day["seen"]]
    spots = [[p[0], p[1]] for line in lines for p in line] + [[p["lat"], p["lon"]] for p in pins]
    if not spots:
        return None
    view = MapView()
    view.setSize(QSizeF(WIDE, HIGH))
    view.setProperty("dark", False)
    view.setProperty("accent", QColor(ACCENT))
    view.setProperty("accent2", QColor("#6a3fd8"))
    view.setProperty("trail", json.dumps(lines))
    view.setProperty("markers", json.dumps(pins))
    for name, value in json.loads(view.fit(json.dumps(spots), 46.0)).items():
        view.setProperty(name, min(value, 15.5) if name == "zoom" else value)
    out = QImage(WIDE * 2, HIGH * 2, QImage.Format.Format_RGB32)
    end = time.monotonic() + patience
    asked: list[tuple] = []

    def note(z: int, x: int, y: int, dark: bool) -> None:
        asked.append((z, x, y, dark))
    if view.tiles is not None:
        view.tiles.wanted.connect(note, Qt.ConnectionType.DirectConnection)
    while True:
        asked.clear()
        brush = QPainter(out)
        brush.scale(2, 2)
        view.paint(brush)
        brush.end()
        if not asked or time.monotonic() > end:
            break
        here = view.tiles
        while time.monotonic() < end and any(k not in here.images and here.failed.get(k, 0) < 1 for k in asked):
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents | QEventLoop.ProcessEventsFlag.WaitForMoreEvents, 100)
        if all(k not in here.images for k in asked):          # no connection: the way alone
            break
    if view.tiles is not None:
        view.tiles.wanted.disconnect(note)
    view.deleteLater()
    return out


def _e(text: Any) -> str:
    return html.escape(str(text or "")).replace("\n", "<br>")


def _many(n: int, one: str, more: str = "") -> str:
    return f"{n} {one if n == 1 else more or one + 's'}"


def page(story: dict, picture: bool) -> str:
    """The booklet as Qt's rich text. Everything that was typed by hand is escaped."""
    facts = [_many(len(story["days"]), "day")]
    if story["miles"] >= 0.1:
        facts.append(f"{story['miles']:,.1f} miles")
    if story["seen"]:
        facts.append(_many(story["seen"], "place") + " of the plan")
    if story["notes"]:
        facts.append(_many(story["notes"], "note"))
    if story["usd"] is not None:
        facts.append(f"${story['usd']:,.0f}")
    out = [f"<p style='color:{ACCENT};font-size:10pt;font-weight:600'>{_e(story['dates'])}</p>",
           f"<h1 style='font-size:30pt;margin:0'>{_e(story['title'])}</h1>",
           f"<p style='font-size:12pt;color:{SOFT}'>{_e(' · '.join(facts))}</p>"]
    if picture:
        out.append(f"<p style='margin-bottom:0'><img src='map' width='620'></p><p style='font-size:7pt;color:{SOFT};margin-top:2px'>Map: © OpenStreetMap contributors</p>")
    for n, day in enumerate(story["days"], 1):
        if not (day["miles"] >= 0.1 or day["seen"] or day["notes"] or day["usd"]):
            continue
        out.append(f"<h2 style='font-size:16pt;margin-top:22px;margin-bottom:0'>{n}. {_e(day['title'] or day['label'])}</h2>")
        line = [day["label"]] if day["title"] else []
        if day["miles"] >= 0.1:
            line.append(f"{day['miles']:,.1f} miles")
        if day["usd"]:
            line.append(f"${day['usd']:,.2f}")
        out.append(f"<p style='color:{ACCENT};font-size:9pt;font-weight:600;margin-top:2px'>{_e(' · '.join(line))}</p>")
        names = [p["name"] for p in day["seen"]] or day["stops"]
        if names:
            out.append(f"<p style='color:{SOFT}'>{_e(' · '.join(names))}</p>")
        for note in day["notes"]:
            stars = "★" * int(note["rating"] or 0)
            head = " ".join(x for x in (f"<b>{_e(note['title'])}</b>" if note["title"] else "", f"<span style='color:#b07a10'>{stars}</span>" if stars else "") if x)
            out.append(f"<p style='margin-left:14px'>{head + '<br>' if head else ''}{_e(note['body'])}</p>")
    out.append(f"<p style='color:{SOFT};font-size:8pt;margin-top:28px'>Put together by NineS on {datetime.now():%B} {datetime.now().day}, {datetime.now().year}, from saved places and notes.</p>")
    return f"<div style='color:{INK}'>" + "".join(out) + "</div>"


def write(story: dict, picture: Optional[QImage], where: Path) -> bool:
    """The PDF, written beside its final name first, so a failed attempt never leaves half a file under it."""
    draft = where.with_name(where.name + ".part")
    paper = QPdfWriter(str(draft))
    paper.setPageSize(QPageSize(QPageSize.PageSizeId.Letter))
    paper.setPageMargins(QMarginsF(18, 18, 18, 20), QPageLayout.Unit.Millimeter)
    paper.setResolution(96)
    paper.setTitle(str(story["title"]))
    paper.setCreator("NineS")
    doc = QTextDocument()
    font = QFont("Segoe UI")
    font.setPointSizeF(10.5)
    doc.setDefaultFont(font)
    doc.setDocumentMargin(0)
    has = picture is not None and not picture.isNull()
    if has:
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl("map"), picture)
    area = paper.pageLayout().paintRectPixels(96)
    size = QSizeF(area.width(), area.height() - 26)
    doc.documentLayout().setPaintDevice(paper)
    doc.setPageSize(size)
    doc.setHtml(page(story, has))
    brush = QPainter()
    if not brush.begin(paper):
        return False
    try:
        small = QFont("Segoe UI")
        small.setPointSizeF(8)
        pages = doc.pageCount()
        for n in range(pages):
            if n:
                paper.newPage()
            brush.save()
            brush.translate(0, -n * size.height())
            doc.drawContents(brush, QRectF(0, n * size.height(), size.width(), size.height() - 3))
            brush.restore()
            brush.setFont(small)
            brush.setPen(QColor(SOFT))
            brush.drawText(QRectF(0, size.height() + 8, size.width(), 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{n + 1} / {pages}")
    finally:
        brush.end()
    del paper
    if not draft.is_file() or draft.stat().st_size < 500:
        return False
    draft.replace(where)
    return True
