"""Can the desktop window be used with the keyboard and a screen reader? Tabs through every page and lists what is wrong.

    .venv-desk\\Scripts\\python.exe tools\\desk_access.py <NineS folder>"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")     # a hidden window on the real desktop loses the keyboard to others

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QAccessible, QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from desk_drive import Driver  # noqa: E402

PAGES = ("today", "ask", "map", "nearby", "trips", "journal", "toolkit", "engine", "settings")


def spoken(item) -> str:
    face = QAccessible.queryAccessibleInterface(item)
    return (face.text(QAccessible.Text.Name) or "").strip() if face else ""


def contrast(a: str, b: str) -> float:
    def light(color: str) -> float:
        c = QColor(color)
        parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def main() -> int:
    driver, wrong = Driver(sys.argv[1], "1340x880", False), 0
    win = driver.win
    QAccessible.setActive(True)                      # as when a screen reader runs: Qt then fills in the names
    for page in PAGES:
        driver.js(f"win.open('{page}')")
        driver.spin(2.5)
        seen, lost = [], []
        for _ in range(160):
            QTest.keyClick(win, Qt.Key.Key_Tab)
            driver.spin(0.05)
            item = win.activeFocusItem()
            if item is None or item in seen[:1]:
                break
            if item in seen:
                lost.append(f"Tab goes in a circle at “{spoken(item)}”")
                break
            seen.append(item)
            driver.spin(0.22)                          # the page glides to it
            middle = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
            if not spoken(item):
                lost.append(f"no name: {item.metaObject().className()} at {middle.x():.0f},{middle.y():.0f}")
            if not (0 <= middle.x() <= win.width() and 0 <= middle.y() <= win.height()):
                lost.append(f"off screen: “{spoken(item)}” at {middle.x():.0f},{middle.y():.0f}")
        print(f"{page}: {len(seen)} stops" + "".join("\n    " + x for x in dict.fromkeys(lost)))
        wrong += len(lost)
    for look in ("dark", "light"):
        driver.js(f"Theme.look = '{look}'; win.colors = [Theme.text, Theme.text2, Theme.muted, Theme.accent, Theme.good, Theme.warn, Theme.bad, Theme.card, Theme.cardHi, Theme.inset, Theme.bg].map(String)")
        c = [str(x) for x in win.property("colors").toVariant()]
        for name, ink in zip(("text", "text2", "muted", "accent", "good", "warn", "bad"), c):
            worst = min(contrast(ink, ground) for ground in c[7:])
            wrong += worst < 4.5
            print(f"{look} {name}: {worst:.1f} to 1" + (" TOO LOW (4.5 needed)" if worst < 4.5 else ""))
    print(f"{wrong} things to fix")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
