"""Uses the real desktop window like a person would: clicks, types and presses keys by what is written on things.

    python tools/desk_drive.py <home folder> <output folder> script.txt [--size 1340x880] [--light]

One step per line:  click Save | type hello | key Return | key Ctrl+K | wait 2 | until Saved | see Saved | gone Saved
                    | shot name | page trips | click Save #2 (the second one) | into City and country (clicks a field by its placeholder) | scroll -5 | print
`until` waits up to 40 s for a text. Stops with exit code 1 at the first step that can't be done, and prints Qt's complaints."""
import argparse
import faulthandler
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication, QKeyEvent, QKeySequence, QMouseEvent, QWheelEvent  # noqa: E402
from PySide6.QtQml import QQmlExpression  # noqa: E402

from desktop import app as desk  # noqa: E402

# Pictures are taken while the map may be painting. Drawing on one thread keeps grabWindow from waiting on Python's lock.
os.environ.setdefault("QSG_RENDER_LOOP", "basic")


class Driver:
    def __init__(self, home: str, size: str, light: bool) -> None:
        self.app = QGuiApplication(["NineS"])
        self.engine, self.shell, self.link = desk.build(Path(home).resolve(), self.app)
        self.shell.setPref("notify", False)              # a rehearsal never puts a message on the real desktop
        if not self.engine.rootObjects():
            raise SystemExit("\n".join(desk.QML_MESSAGES))
        self.win = self.engine.rootObjects()[0]
        w, h = (int(x) for x in size.split("x"))
        self.win.setProperty("width", w)
        self.win.setProperty("height", h)
        self.win.setPosition(-w - 400, 60)
        self.js(f"Theme.look = '{'light' if light else 'dark'}'")
        self.spin(1.6)

    def js(self, code: str) -> None:
        QQmlExpression(self.engine.contextForObject(self.win), self.win, code).evaluate()

    def spin(self, seconds: float) -> None:
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            self.app.processEvents()
            time.sleep(0.004)

    def items(self):
        """Every item on screen, topmost last, with its shown text."""
        root = self.win.contentItem().parentItem() or self.win.contentItem()
        stack = [(root, 1.0)]
        while stack:
            item, seen = stack.pop()
            if not item.isVisible() or seen * item.opacity() < 0.2:
                continue
            yield item
            stack.extend((c, seen * item.opacity()) for c in reversed(item.childItems()))

    @staticmethod
    def label(item) -> list[str]:
        return [str(item.property(k) or "") for k in ("text", "tip", "placeholderText", "name", "source") if isinstance(item.property(k), str)]

    def find(self, text: str):
        text, _, nth = text.partition(" #")            # "click Not set #1": the first of several
        want, near, exact, hits = text.lower(), None, None, []
        for item in self.items():
            for shown in self.label(item):
                low = shown.lower()
                if want == low or want in low:
                    p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
                    if not (0 <= p.x() <= self.win.width() and 0 <= p.y() <= self.win.height()) and len(low) < 200:
                            continue
                    if want == low:
                        exact = item
                        hits.append(item)
                    else:
                        near = item
        return hits[int(nth) - 1] if nth and len(hits) >= int(nth) else exact or near

    def click(self, item) -> None:
        p = item.mapToScene(QPointF(min(item.width() / 2, 60) if item.property("placeholderText") else item.width() / 2, item.height() / 2))
        for kind, held in ((QEvent.Type.MouseMove, False), (QEvent.Type.MouseButtonPress, True), (QEvent.Type.MouseButtonRelease, False)):
            button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
            self.app.postEvent(self.win, QMouseEvent(kind, p, self.win.mapToGlobal(p), button, Qt.MouseButton.LeftButton if held else Qt.MouseButton.NoButton,
                                                     Qt.KeyboardModifier.NoModifier))
            self.spin(0.06)
        self.spin(0.35)

    def key(self, key: int, mods, text: str = "") -> None:
        """Posted, like Windows does it. (QTest's own clicks hold Python's lock while the map is painting: a deadlock.)"""
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            self.app.postEvent(self.win, QKeyEvent(kind, key, mods, text))
        self.spin(0.02)

    def step(self, verb: str, rest: str, out: Path) -> bool:
        if verb in ("click", "into", "see"):
            for _ in range(8):
                item = self.find(rest)
                if item is not None:
                    if verb != "see":
                        self.click(item)
                    return True
                self.spin(0.25)
            return False
        if verb == "gone":
            end = time.time() + 40
            self.spin(0.4)
            while self.find(rest) is not None and time.time() < end:
                self.spin(0.25)
            return self.find(rest) is None
        if verb == "until":
            end = time.time() + 40
            while time.time() < end:
                if self.find(rest) is not None:
                    return True
                self.spin(0.25)
            return False
        if verb == "type":
            for ch in rest:
                self.key(0, Qt.KeyboardModifier.NoModifier, ch)
            self.spin(0.2)
        elif verb == "key":
            combo = QKeySequence(rest)[0]
            shown = {"Return": "\r", "Space": " "}.get(rest, "")
            self.key(combo.key(), combo.keyboardModifiers(), shown)
            self.spin(0.3)
        elif verb == "wait":
            self.spin(float(rest))
        elif verb == "page":
            self.js(f"open('{rest}')")
            self.spin(0.9)
        elif verb == "js":                      # for what a mouse can't do here, such as dropping a file on the window
            self.js(rest)
            self.spin(0.4)
        elif verb == "scroll":
            at = QPointF(self.win.width() * 0.6, self.win.height() * 0.6)
            for _ in range(abs(int(rest))):
                event = QWheelEvent(at, self.win.mapToGlobal(at), QPoint(), QPoint(0, 120 if int(rest) > 0 else -120), Qt.MouseButton.NoButton,
                                    Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
                self.app.postEvent(self.win, event)
                self.spin(0.06)
            self.spin(0.4)
        elif verb == "shot":
            out.mkdir(parents=True, exist_ok=True)
            self.win.grabWindow().save(str(out / f"{rest}.png"))
        elif verb == "print":
            print("   ", sorted({t for i in self.items() for t in self.label(i) if 1 < len(t) < 80}))
        else:
            return False
        return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("home")
    parser.add_argument("out")
    parser.add_argument("script")
    parser.add_argument("--size", default="1340x880")
    parser.add_argument("--light", action="store_true")
    args = parser.parse_args()
    qInstallMessageHandler(desk._qt_message)
    faulthandler.dump_traceback_later(100, exit=True)          # says where it hangs instead of hanging
    driver, bad = Driver(args.home, args.size, args.light), 0
    for line in Path(args.script).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        verb, _, rest = line.partition(" ")
        started = time.time()
        ok = driver.step(verb, rest.strip(), Path(args.out))
        print("ok  " if ok else "FAIL", line, f"({time.time() - started:.1f} s)" if verb == "until" else "", flush=True)
        if not ok:
            driver.step("shot", "failed_" + Path(args.script).stem, Path(args.out))
            driver.step("print", "", Path(args.out))
            bad = 1
            break
    print("Messages:", *(desk.QML_MESSAGES or ["none"]), sep="\n  ")
    driver.shell.close()
    return bad


if __name__ == "__main__":
    sys.exit(main())
