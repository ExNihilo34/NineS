"""Opens the real desktop window off the edge of the screen and photographs its pages, to look every one over.

    python tools/desk_shots.py <home folder> <output folder> [--light] [--size 1340x880] [--pages today,map] [--do JS]

Uses the graphics card like the real program. Prints everything Qt complains about."""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QElapsedTimer, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from desktop import app as desk  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("home")
    parser.add_argument("out")
    parser.add_argument("--light", action="store_true")
    parser.add_argument("--size", default="1340x880")
    parser.add_argument("--pages", default="today,ask,map,nearby,trips,journal,toolkit,engine,settings")
    parser.add_argument("--wait", type=float, default=2.2)
    parser.add_argument("--do", default="", help="a QML expression run on the window before each picture")
    parser.add_argument("--tag", default="")
    args = parser.parse_args()
    qInstallMessageHandler(desk._qt_message)
    app = QGuiApplication(["NineS"])
    engine, shell, link = desk.build(Path(args.home).resolve(), app)
    shell.setPref("notify", False)                       # a rehearsal never puts a message on the real desktop
    if not engine.rootObjects():
        print("\n".join(desk.QML_MESSAGES))
        return 1
    win = engine.rootObjects()[0]
    from PySide6.QtQml import QQmlExpression
    width, height = (int(x) for x in args.size.split("x"))

    def js(code: str):
        e = QQmlExpression(engine.contextForObject(win), win, code)
        value = e.evaluate()
        if e.hasError():
            print("JS:", e.error().toString())
        return value

    def spin(seconds: float) -> None:
        clock = QElapsedTimer()
        clock.start()
        while clock.elapsed() < seconds * 1000:
            app.processEvents()
            time.sleep(0.004)
    win.setProperty("width", width)
    win.setProperty("height", height)
    win.setPosition(-width - 400, 60)
    js(f"Theme.look = '{'light' if args.light else 'dark'}'")
    spin(1.5)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for page in args.pages.split(","):
        js(f"open('{page}')")
        spin(0.4)
        if args.do:
            js(args.do)
        spin(args.wait)
        name = f"{page}{'_light' if args.light else ''}{args.tag}.png"
        win.grabWindow().save(str(out / name))
        print(name)
    print("Messages:", *(desk.QML_MESSAGES or ["none"]), sep="\n  ")
    del engine
    return 0


if __name__ == "__main__":
    sys.exit(main())
