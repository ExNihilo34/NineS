"""NineS 3.0.0: the desktop program's parts. The Qt ones run only where PySide6 is installed (.venv-desk)."""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from desktop import native, richtext, saved

ROOT = Path(__file__).resolve().parents[2]
QML = sorted((ROOT / "desktop" / "qml").rglob("*.qml"))
qt = pytest.mark.skipif(importlib.util.find_spec("PySide6") is None, reason="PySide6 is not installed here")


def test_text_from_a_model_or_the_web_never_becomes_markup():
    html = richtext.to_html("**Hi** <img src=x onerror=1> [a](javascript:alert(1)) [ok](https://x.org/a?b=1&c=2)", "#111111", "#222222", "#333333")
    assert "<img" not in html and "javascript:" not in html.split("href")[-1] and 'href="https://x.org/a?b=1&amp;c=2"' in html
    assert "<b>Hi</b>" in html or "font-weight" in html
    assert richtext.plain("**Hi** [ok](https://x.org)") == "Hi ok"


def test_the_window_is_native_and_loads_nothing_from_the_web():
    code = "\n".join(p.read_text(encoding="utf-8") for p in QML + sorted((ROOT / "desktop").glob("*.py")))
    assert not re.search(r"QtWebEngine|WebView|webview|QWebEngine|electron", code)
    assert not re.search(r"""source:\s*["']https?://""", code)


def test_every_request_the_window_makes_exists_in_the_engine():
    from services.desk import ACTIONS
    code = "\n".join(p.read_text(encoding="utf-8") for p in QML)
    asked = set(re.findall(r'Api\.call\("(\w+)"', code)) | set(re.findall(r'page\.run\("\w+", "(\w+)"', code))
    assert len(asked) > 30 and asked <= set(ACTIONS), asked - set(ACTIONS)


def test_every_component_file_is_listed():
    folder = ROOT / "desktop" / "qml" / "NineS"
    listed = set(re.findall(r"(\w+)\.qml", (folder / "qmldir").read_text(encoding="utf-8")))
    assert listed == {p.stem for p in folder.glob("*.qml")}


def test_no_name_that_qml_reads_as_a_signal_handler():
    for p in QML:
        assert not re.search(r"property \w+ on[A-Z]", p.read_text(encoding="utf-8")), p.name


def test_file_names_are_safe():
    assert native.safe_name('a/b:c*?.html') == "a-b-c--.html" and native.safe_name("...") == "NineS.txt"


def test_saved_data_is_read_without_ever_writing(tmp_path):
    assert saved.answer(tmp_path, "ask", {"text": "hi"}) is None              # only reading works offline
    before = sorted(tmp_path.iterdir())
    saved.answer(tmp_path, "overview", {})
    assert sorted(tmp_path.iterdir()) == before


def test_the_launcher_follows_current(tmp_path):
    spec = importlib.util.spec_from_loader("open_nines", loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(tmp_path / "NineS" / "windows" / "open_nines.pyw")
    source = (ROOT / "windows" / "open_nines.pyw").read_text(encoding="utf-8")
    ast.parse(source)
    exec(compile(source, "open_nines.pyw", "exec"), module.__dict__)
    home, new = tmp_path / "NineS", tmp_path / "NineS_v9.9.9"
    for d in (home, new):
        d.mkdir(exist_ok=True)
        (d / "run.py").write_text("")
    (home / "CURRENT").write_text("NineS_v9.9.9")
    assert module.program_folder(home) == new
    (home / "CURRENT").write_text("..\\elsewhere")
    assert module.program_folder(home) == home


# --- with Qt ----------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["NINES_NO_TILES"] = "1"
    from PySide6.QtGui import QGuiApplication
    return QGuiApplication.instance() or QGuiApplication(["test"])


def spin(app, until, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents()
        time.sleep(0.005)
    return until()


@qt
def test_map_math_goes_there_and_back(app):
    from desktop.mapview import MapView, lat_of, world_y
    assert abs(lat_of(world_y(47.6)) - 47.6) < 1e-9
    m = MapView()
    m.setWidth(800)
    m.setHeight(600)
    view = json.loads(m.fit(json.dumps([[47.0, -123.0], [48.0, -122.0]]), 50))
    m.setProperty("lat", view["lat"])
    m.setProperty("lon", view["lon"])
    m.setProperty("zoom", view["zoom"])
    for lat, lon in ((47.0, -123.0), (48.0, -122.0)):
        p = m.project(lat, lon)
        assert 49 <= p.x() <= 751 and 49 <= p.y() <= 551
    before = m.project(47.5, -122.5)
    m.zoomAt(before.x(), before.y(), 1.0)
    after = m.project(47.5, -122.5)
    assert abs(before.x() - after.x()) < 0.01 and abs(before.y() - after.y()) < 0.01
    assert m.fit("not json", 10) == ""


@qt
def test_the_link_says_off_and_answers_from_saved_data(app, tmp_path):
    from desktop.link import EngineLink
    link, got = EngineLink(tmp_path), {}
    link.answered.connect(lambda i, text: got.update({i: json.loads(text)}))
    link.start()
    ident = link.call("ask", '{"text": "hi"}')
    assert spin(app, lambda: ident in got and link.property("state") == "off")
    assert got[ident]["ok"] is False and "isn't running" in got[ident]["error"]


@qt
def test_the_whole_window_opens_every_page_without_a_complaint(app, tmp_path):
    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtQml import QQmlExpression
    from desktop import app as desk
    (tmp_path / "data").mkdir()
    desk.QML_MESSAGES.clear()
    qInstallMessageHandler(desk._qt_message)
    try:
        engine, shell, link = desk.build(tmp_path, app)
        assert engine.rootObjects(), "\n".join(desk.QML_MESSAGES)
        win = engine.rootObjects()[0]
        for look in ("dark", "light"):
            QQmlExpression(engine.contextForObject(win), win, f"Theme.look = '{look}'").evaluate()
            # Since 4.0.0 there are five pages; the older names still open the right part of them.
            for page, where in (("ask", "here"), ("map", "here"), ("nearby", "here"), ("trips", "trips"), ("journal", "journal"), ("toolkit", "toolkit"),
                                ("engine", "nines"), ("settings", "nines"), ("today", "here"), ("here", "here"), ("nines", "nines")):
                QQmlExpression(engine.contextForObject(win), win, f"open('{page}')").evaluate()
                spin(app, lambda: False, 0.15)
                assert win.property("page") == where, page
            for tab in ("health", "news", "learned", "room", "window", "phone", "Searches", "words"):       # 5.8.0: one part at a time
                QQmlExpression(engine.contextForObject(win), win, f"open('nines', {{ tab: '{tab}', at: 'result_count' }})").evaluate()
                spin(app, lambda: False, 0.1)
        noise = [m for m in desk.QML_MESSAGES if "font" not in m.lower()]
        assert not noise, "\n".join(noise)
        win.close()
        assert json.loads((tmp_path / "data" / "desk_prefs.json").read_text())["window"]["w"] >= 960
        del engine
    finally:
        qInstallMessageHandler(None)


def test_a_preview_reads_like_sentences():
    text = "📍 **Neighborhood Report — Downtown**\n\n**1. Where You Are & Vibe**\nYou're in the core.\n\n- **Tipping:** 20 percent.\n2. Bring a coat."
    assert richtext.preview(text) == "You're in the core.  20 percent.  Bring a coat."
    assert richtext.preview("**Only a title**") == "Only a title"
