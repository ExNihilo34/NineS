"""Starts the native NineS window. Run through NineS's own shortcut, or: python -m desktop --home <NineS folder>."""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import logging
import logging.handlers
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (Property, QBuffer, QByteArray, QDateTime, QIODevice, QLocale, QObject, QPoint, QRect, QRunnable,
                            QStandardPaths, Qt, QThreadPool, QTimeZone, QUrl, Signal, Slot, qInstallMessageHandler)
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QImage, QImageReader
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuickControls2 import QQuickStyle

from desktop import book, native, richtext
from desktop.link import EngineLink
from desktop.mapview import MapView, Tiles

HERE = Path(__file__).resolve().parent
logger = logging.getLogger("desktop")
PHOTO_SIDE = 1568                     # the longest side a picture is sent with
SIZES = (100, 110, 125, 150)          # percent, for text, buttons and everything else in the window
SMALLEST = (960, 580)                 # the smallest window the pages are made for (Main.qml)
AGAIN = 77                            # the event loop ends with this when the window should come back in another size
PLAIN = "NINES_PLAIN_SIZE"            # set for one start when the chosen size does not fit the screen


def program_version() -> str:
    try:
        return (HERE.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "?"


class _Job(QRunnable):
    def __init__(self, work: Any) -> None:
        super().__init__()
        self.work = work

    def run(self) -> None:
        try:
            self.work()
        except Exception:
            logger.exception("A background job failed")


class Shell(QObject):
    """What the QML side can ask of the program and of Windows."""
    toast = Signal(str, str)                    # text, kind ("ok" or "bad")
    prefsChanged = Signal()
    startFinished = Signal(str)
    schemeChanged = Signal()
    raiseRequested = Signal()

    def __init__(self, home: Path, version: str) -> None:
        super().__init__()
        self.home, self._version = home, version
        self.data_dir = home / "data"
        self._prefs_file = self.data_dir / "desk_prefs.json"
        self._screen_file = self.data_dir / "desk_screen.json"
        self._prefs = self._read_prefs()
        self._player = native.Player()
        self.window: Any = None
        self.size = 100
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda _: self.schemeChanged.emit())

    # - text -
    @Slot(str, str, str, str, result=str)
    def html(self, text: str, accent: str, muted: str, code: str) -> str:
        return richtext.to_html(text, accent, muted, code)

    @Slot(str, result=str)
    def plain(self, text: str) -> str:
        return richtext.plain(text)

    @Slot(str, result=str)
    def preview(self, text: str) -> str:
        return richtext.preview(text)

    @Slot(str, result=str)
    def timeIn(self, zone: str) -> str:
        """The clock at another place; QML's own dates know only this computer's time zone."""
        there = QTimeZone(zone.encode("ascii", "ignore")) if zone else QTimeZone.systemTimeZone()
        now = QDateTime.currentDateTime()
        return (now.toTimeZone(there) if there.isValid() else now).toString("h:mm AP")

    @Slot(str, float, result=str)
    def timeAt(self, zone: str, seconds: float) -> str:
        """A moment on the clock of another place."""
        there = QTimeZone(zone.encode("ascii", "ignore")) if zone else QTimeZone.systemTimeZone()
        moment = QDateTime.fromSecsSinceEpoch(int(seconds))
        return (moment.toTimeZone(there) if there.isValid() else moment).toString("h:mm AP")

    @Slot(str, float, str, result=str)
    def stamp(self, zone: str, seconds: float, form: str) -> str:
        """A moment written in Qt's date format, on the clock of another place ("" = this PC's)."""
        there = QTimeZone(zone.encode("ascii", "ignore")) if zone else QTimeZone.systemTimeZone()
        moment = QDateTime.fromSecsSinceEpoch(int(seconds))
        return QLocale(QLocale.Language.English).toString(moment.toTimeZone(there) if there.isValid() else moment, form)

    @Slot(str, result=str)
    def code(self, text: str) -> str:
        """A QR code of `text` as a picture made here, on this PC ("" when the maker isn't installed)."""
        try:
            import segno
        except ImportError:
            return ""
        return segno.make(text, error="m", micro=False).png_data_uri(scale=8, border=3, dark="#0b1220", light="#ffffff")

    @Slot(str, str)
    def copy(self, text: str, what: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.toast.emit(what or "Copied", "ok")

    @Slot(str)
    def openLink(self, url: str) -> None:
        target = QUrl(url)
        if target.scheme() in ("http", "https", "mailto", "tel"):
            QDesktopServices.openUrl(target)

    # - looks and memory of the window -
    def _read_prefs(self) -> dict:
        try:
            got = json.loads(self._prefs_file.read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    @Slot(str, result="QVariant")
    def pref(self, key: str) -> Any:
        return self._prefs.get(key)

    @Slot(str, "QVariant")
    def setPref(self, key: str, value: Any) -> None:
        value = value.toVariant() if hasattr(value, "toVariant") else value
        if self._prefs.get(key) == value:
            return
        self._prefs[key] = value
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            tmp = self._prefs_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._prefs, indent=1), encoding="utf-8")
            tmp.replace(self._prefs_file)
        except OSError:
            logger.warning("The window's preferences could not be saved")
        self.prefsChanged.emit()

    # - text and button size: Qt reads it once, before the first window, so the window closes and comes back -
    @Slot(result=int)
    def textSize(self) -> int:
        return self.size

    @Slot(result="QVariantList")
    def textSizes(self) -> list[int]:
        """The sizes that leave room for the smallest window on this screen; [] when Windows or the user scales Qt already."""
        screen = self.window.screen() if self.window is not None else QGuiApplication.primaryScreen()
        if screen is None or (self.size == 100 and os.environ.get("QT_SCALE_FACTOR")):
            return []
        room = screen.availableGeometry()
        return [s for s in SIZES if s == self.size or fits(room.width(), room.height(), self.size, s)]

    @Slot(int, str)
    def setTextSize(self, size: int, page: str) -> None:
        if size not in self.textSizes() or size == self.size:
            return
        win, old = self.window, self.pref("window") or {}
        if win is not None:
            full = bool(win.windowStates() & Qt.WindowState.WindowMaximized)
            x, y, w, h = ((old.get(k) or d) for k, d in (("x", 80), ("y", 60), ("w", 1340), ("h", 880))) if full else (win.x(), win.y(), win.width(), win.height())
            f = self.size / size                             # the same spot and the same outside on the screen
            self.setPref("window", {"x": round(x * f), "y": round(y * f), "w": max(SMALLEST[0], round(w * f)), "h": max(SMALLEST[1], round(h * f)), "max": full})
        self.setPref("size", size)
        self.setPref("reopen", page)
        QGuiApplication.exit(AGAIN)

    # The last Today screen, so the next start shows something at once instead of an empty page.
    @Slot(str)
    def keepScreen(self, overview: str) -> None:
        try:
            tmp = self._screen_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"at": time.time(), "overview": json.loads(overview)}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._screen_file)
        except (OSError, ValueError):
            logger.warning("The last screen could not be kept")

    @Slot(result=str)
    def lastScreen(self) -> str:
        """The kept screen as JSON, "" when there is none or it is older than half a day."""
        try:
            kept = json.loads(self._screen_file.read_text(encoding="utf-8"))
            fresh = 0 <= time.time() - float(kept["at"]) < 12 * 3600
            return json.dumps(kept["overview"]) if fresh and isinstance(kept["overview"], dict) else ""
        except (OSError, ValueError, KeyError, TypeError):
            return ""

    @Property(bool, notify=schemeChanged)
    def systemDark(self) -> bool:
        return QGuiApplication.styleHints().colorScheme() != Qt.ColorScheme.Light

    @Property(bool, constant=True)
    def native(self) -> bool:
        """A real window on Windows (not a test or a picture taken without a screen)."""
        return QGuiApplication.platformName() == "windows"

    @Property(str, constant=True)
    def version(self) -> str:
        return self._version

    @Slot(bool, str, str)
    def tint(self, dark: bool, background: str, text: str) -> None:
        if self.window is not None and QGuiApplication.platformName() == "windows":
            native.tint_title_bar(int(self.window.winId()), dark, background, text)

    @Slot(int, int, int, int, result=bool)
    def onScreen(self, x: int, y: int, w: int, h: int) -> bool:
        """Whether a remembered window position is still on a connected screen."""
        frame = QRect(x, y, w, h)
        return any(s.availableGeometry().intersected(frame).width() > 200
                   and s.availableGeometry().contains(QPoint(x + w // 2, y + 10)) for s in QGuiApplication.screens())

    # - files -
    @Slot(QUrl, result=str)
    def picture(self, url: QUrl) -> str:
        """A picture file made small enough to send: JSON {name, type, data, thumb}; "" when it is no picture."""
        path = url.toLocalFile()
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        return self._pack(reader.read(), Path(path).name) if path else ""

    @Slot(result=str)
    def pastedPicture(self) -> str:
        return self._pack(QGuiApplication.clipboard().image(), "Pasted picture")

    @staticmethod
    def _pack(image: QImage, name: str) -> str:
        if image.isNull():
            return ""
        if max(image.width(), image.height()) > PHOTO_SIDE:
            image = image.scaled(PHOTO_SIDE, PHOTO_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        raw = QByteArray()
        buffer = QBuffer(raw)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.convertToFormat(QImage.Format.Format_RGB888).save(buffer, "JPEG", 88)
        data = base64.b64encode(bytes(raw.data())).decode("ascii")
        return json.dumps({"name": name, "type": "image/jpeg", "data": data})

    @Slot(str, QUrl, result=bool)
    def saveText(self, text: str, where: QUrl) -> bool:
        try:
            Path(where.toLocalFile()).write_text(text.replace("\r\n", "\n"), encoding="utf-8")       # Windows writes its own line ends
        except OSError:
            self.toast.emit("That file could not be written. Try another folder.", "bad")
            return False
        self.toast.emit("Saved", "ok")
        return True

    @Slot(str, QUrl, result=bool)
    def saveBook(self, story: str, where: QUrl) -> bool:
        """A trip as a PDF, with its map."""
        target = Path(where.toLocalFile())
        try:
            told = json.loads(story)
            done = book.write(told, book.chart(told), target if target.suffix.lower() == ".pdf" else target.with_name(target.name + ".pdf"))
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("The booklet could not be written (%s)", type(exc).__name__)
            done = False
        self.toast.emit("The booklet is saved" if done else "That file could not be written. Is it open in another program?", "ok" if done else "bad")
        return done

    @Slot(str, result=QUrl)
    def suggestFile(self, name: str) -> QUrl:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        return QUrl.fromLocalFile(str(Path(folder or Path.home()) / native.safe_name(name)))

    # - sound -
    @Slot(str, result=bool)
    def play(self, mp3_base64: str) -> bool:
        try:
            ok = self._player.play(base64.b64decode(mp3_base64))
        except ValueError:
            ok = False
        if not ok:
            self.toast.emit("Windows couldn't play that sound.", "bad")
        return ok

    # - Windows -
    @Slot()
    def startNines(self) -> None:
        QThreadPool.globalInstance().start(_Job(lambda: self.startFinished.emit(native.start_nines())))

    @Slot()
    def addToDesktop(self) -> None:
        def work() -> None:
            launcher = self.home / "windows" / "open_nines.pyw"
            exe = self.home / ".venv-desk" / "Scripts" / "pythonw.exe"
            ok = launcher.is_file() and exe.is_file() and native.make_shortcut(
                native.desktop_folder() / "NineS.lnk", exe, f'"{launcher}"', self.home,
                self.home / "windows" / "nines.ico" if (self.home / "windows" / "nines.ico").is_file()
                else HERE / "assets" / "nines.ico")
            self.toast.emit("NineS is on your desktop now" if ok else "The shortcut could not be made.",
                            "ok" if ok else "bad")
        QThreadPool.globalInstance().start(_Job(work))

    def close(self) -> None:
        self._player.stop()


def _log_to(home: Path) -> None:
    try:
        (home / "logs").mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = logging.handlers.RotatingFileHandler(
            home / "logs" / "desktop.log", maxBytes=500_000, backupCount=2, encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


QML_MESSAGES: list[str] = []


def _qt_message(kind: Any, context: Any, text: str) -> None:
    QML_MESSAGES.append(text)
    logger.warning("Qt: %s", text)
    if os.environ.get("NINES_DESK_DEBUG"):
        print(text, file=sys.stderr, flush=True)


def fits(width: int, height: int, now: int, wanted: int) -> bool:
    """Whether a screen of this size, measured at `now` percent, still holds the smallest window at `wanted` percent."""
    return width * now / wanted >= SMALLEST[0] and height * now / wanted >= SMALLEST[1] + 32


def use_size(home: Path) -> int:
    """Before the first window: hand the chosen size to Qt. A scale somebody set for Qt themselves is left alone."""
    if os.environ.get("QT_SCALE_FACTOR") or os.environ.get(PLAIN):
        return 100
    try:
        size = json.loads((home / "data" / "desk_prefs.json").read_text(encoding="utf-8")).get("size")
    except (OSError, ValueError, AttributeError):
        return 100
    if size not in SIZES or size == 100:
        return 100
    os.environ["QT_SCALE_FACTOR"] = str(size / 100)
    return size


def _start_again(size: int, plain: bool = False) -> None:
    env = {k: v for k, v in os.environ.items() if k != PLAIN and not (size != 100 and k == "QT_SCALE_FACTOR")}
    if plain:
        env[PLAIN] = "1"
    subprocess.Popen([sys.executable, *sys.orig_argv[1:]], env=env)


def _already_open(name: str) -> bool:
    """True when another NineS window took over (it comes to the front)."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(300):
        return False
    socket.write(b"show")
    socket.waitForBytesWritten(500)
    socket.disconnectFromServer()
    return True


def build(home: Path, app: QGuiApplication, size: int = 100) -> tuple[QQmlApplicationEngine, Shell, EngineLink]:
    """Everything but the event loop, so tests and the screenshot tool can use the real window."""
    version = program_version()
    QQuickStyle.setStyle("Basic")
    shell, link = Shell(home, version), EngineLink(home / "data")
    shell.size = size
    MapView.tiles = Tiles(home / "data" / "map_cache", version, app)
    qmlRegisterType(MapView, "NineSNative", 1, 0, "MapView")
    engine = QQmlApplicationEngine()
    shell.setParent(engine)
    link.setParent(engine)
    engine.addImportPath(str(HERE / "qml"))
    context = engine.rootContext()
    context.setContextProperty("Shell", shell)
    context.setContextProperty("Link", link)
    context.setContextProperty("Assets", QUrl.fromLocalFile(str(HERE / "assets") + os.sep))
    engine.load(QUrl.fromLocalFile(str(HERE / "qml" / "Main.qml")))
    if engine.rootObjects():
        shell.window = engine.rootObjects()[0]
        shell.window.applyTint()
        link.start()
    return engine, shell, link


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="NineS")
    parser.add_argument("--home", default=os.environ.get("NINES_HOME") or str(HERE.parent))
    args, rest = parser.parse_known_args((argv or sys.argv)[1:])
    home = Path(args.home).resolve()
    _log_to(home)
    qInstallMessageHandler(_qt_message)
    started = time.perf_counter()
    if native.WINDOWS:                                # its own taskbar button instead of Python's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NineS.Desktop")
    size = use_size(home)
    app = QGuiApplication([sys.argv[0], *rest])
    app.setApplicationName("NineS")
    app.setWindowIcon(QIcon(str(HERE / "assets" / "nines.ico")))
    name = f"NineS-Desktop-{getpass.getuser()}"
    if _already_open(name):
        return 0
    if size != 100 and app.screens() and not any(fits(s.availableGeometry().width(), s.availableGeometry().height(), 100, 100) for s in app.screens()):
        logger.info("Size %d %% does not fit this screen; starting at 100 %%", size)
        _start_again(size, plain=True)
        return 0
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)
    engine, shell, link = build(home, app, size)
    if not engine.rootObjects():
        logger.error("The window could not be built")
        return 1

    def second_start() -> None:
        connection = server.nextPendingConnection()
        if connection is not None:
            connection.disconnected.connect(connection.deleteLater)
        shell.raiseRequested.emit()
    server.newConnection.connect(second_start)
    logger.info("NineS desktop %s open after %.2f s", program_version(), time.perf_counter() - started)
    code = app.exec()
    shell.close()
    del engine
    if code == AGAIN:
        server.close()                                # the next window must not find this one and step back
        QLocalServer.removeServer(name)
        _start_again(size)
        return 0
    return code
