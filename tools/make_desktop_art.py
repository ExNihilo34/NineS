"""Draws the desktop program's own art into desktop/assets: the icon file and the soft background glows.
Needs PySide6 (the desktop's own environment):  python tools/make_desktop_art.py"""
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QRadialGradient
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).resolve().parent.parent / "desktop" / "assets"


def png(image: QImage) -> bytes:
    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(raw.data())


def main() -> None:
    app = QGuiApplication(["art", "-platform", "offscreen"])
    mark = QSvgRenderer(str(ASSETS / "mark.svg"))
    pictures = []
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        mark.render(painter)
        painter.end()
        pictures.append((size, png(image)))
    offset, head, body = 6 + 16 * len(pictures), struct.pack("<HHH", 0, 1, len(pictures)), b""
    for size, data in pictures:
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset + len(body))
        body += data
    (ASSETS / "nines.ico").write_bytes(head + body)
    for name, color in (("blue", "#6ea8ff"), ("violet", "#9b7bff"), ("green", "#41c98a")):
        image = QImage(384, 384, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        glow = QRadialGradient(192, 192, 192)
        for i in range(17):                              # a smooth fall-off instead of a visible disc
            t = i / 16
            c = QColor(color)
            c.setAlphaF(0.5 * (1 - t) ** 2 * (1 + 2 * t))
            glow.setColorAt(t, c)
        painter = QPainter(image)
        painter.fillRect(image.rect(), glow)
        painter.end()
        (ASSETS / f"glow_{name}.png").write_bytes(png(image))
    del app
    print("Drawn:", ", ".join(sorted(p.name for p in ASSETS.iterdir() if p.is_file())))


if __name__ == "__main__":
    sys.exit(main())
