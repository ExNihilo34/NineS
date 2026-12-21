"""NineS 2.10.0: draws the app's home-screen icons (web/static/icon-180.png, icon-512.png) with the standard
library only. A blue-to-violet square with a white and red compass needle. Run it again after changing the look:

    python tools/make_app_icon.py
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "web" / "static"
TOP = (0x4f, 0x8c, 0xff)       # blue, top left
BOTTOM = (0x8b, 0x5c, 0xf6)    # violet, bottom right
NORTH = (0xff, 0x5a, 0x6a)     # red half of the needle
SOUTH = (0xff, 0xff, 0xff)


def _png(size: int, rows: list[bytes]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + row for row in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _in_diamond(x: float, y: float, tip: tuple[float, float], waist: float, length: float) -> bool:
    """Is (x, y) inside the half-needle that runs from the centre (0, 0) to `tip`?"""
    tx, ty = tip
    along = (x * tx + y * ty) / (length * length)          # 0 at the centre, 1 at the tip
    if not 0.0 <= along <= 1.0:
        return False
    across = abs(x * -ty + y * tx) / length
    return across <= waist * (1.0 - along)


def draw(size: int, samples: int = 3) -> bytes:
    c = size / 2
    length = size * 0.34
    waist = size * 0.085
    angle = math.radians(-35)                               # the needle leans to the north-west
    tip = (math.sin(angle) * length, -math.cos(angle) * length)
    ring_r, ring_w = size * 0.40, size * 0.022
    rows = []
    for py in range(size):
        row = bytearray()
        for px in range(size):
            acc = [0.0, 0.0, 0.0]
            for sy in range(samples):
                for sx in range(samples):
                    x = px + (sx + 0.5) / samples - c
                    y = py + (sy + 0.5) / samples - c
                    t = ((x + c) + (y + c)) / (2 * size)
                    col = [TOP[i] + (BOTTOM[i] - TOP[i]) * t for i in range(3)]
                    r = math.hypot(x, y)
                    if abs(r - ring_r) <= ring_w / 2:          # faint ring
                        col = [v + (255 - v) * 0.35 for v in col]
                    if _in_diamond(x, y, tip, waist, length):
                        col = list(NORTH)
                    elif _in_diamond(x, y, (-tip[0], -tip[1]), waist, length):
                        col = list(SOUTH)
                    if r <= size * 0.03:                       # hub
                        col = [0x1b, 0x23, 0x3a]
                    for i in range(3):
                        acc[i] += col[i]
            n = samples * samples
            row += bytes(int(round(v / n)) for v in acc)
        rows.append(bytes(row))
    return _png(size, rows)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for size in (180, 512):
        (OUT / f"icon-{size}.png").write_bytes(draw(size))
        print("wrote", OUT / f"icon-{size}.png")
