"""NineS 4.0.0: one map screen with one box, and a status check that does not cry wolf."""
from __future__ import annotations

import http.server
import importlib.util
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGES = ROOT / "desktop" / "qml" / "pages"
qt = pytest.mark.skipif(importlib.util.find_spec("PySide6") is None, reason="PySide6 is not installed here")


@qt
def test_the_box_guesses_find_or_ask_and_reads_the_place():
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtQml import QJSEngine
    app = QCoreApplication.instance() or QCoreApplication(["test"])
    js = QJSEngine()
    js.evaluate((PAGES / "intent.js").read_text(encoding="utf-8").replace(".pragma library", ""))
    for text in ("cafe", "vegan ramen", "cheap tacos open late", "SIM card", "ramen in Kyoto", "museum", "island bar", "whatsapp store"):
        assert js.evaluate(f"guess({json.dumps(text)})").toString() == "find", text
    for text in ("what's good here", "Is it safe to walk?", "coffee?", "I'm going to Tokyo March 3-10", "plan tomorrow", "a quiet spot to work from for two hours"):
        assert js.evaluate(f"guess({json.dumps(text)})").toString() == "ask", text
    split = lambda t: json.loads(js.evaluate(f"JSON.stringify(split({json.dumps(t)}))").toString())
    assert split("ramen in Kyoto") == {"what": "ramen", "place": "Kyoto"}
    assert split("coffee near me") == {"what": "coffee", "place": ""}
    assert split("indian restaurant nearby") == {"what": "indian restaurant", "place": ""}
    assert split("atm near Union Station, Seattle") == {"what": "atm", "place": "Union Station, Seattle"}
    del js, app


@qt
def test_the_middle_of_the_map_is_the_middle_of_what_is_left_free():
    from PySide6.QtGui import QGuiApplication
    from desktop.mapview import MapView
    app = QGuiApplication.instance() or QGuiApplication(["test"])
    m = MapView()
    m.setWidth(1200)
    m.setHeight(800)
    m.setProperty("coverLeft", 440)
    m.setProperty("coverRight", 60)
    c = m.centered(38.71, -9.13, 14.0)
    m.setProperty("lat", c.y())
    m.setProperty("lon", c.x())
    m.setProperty("zoom", 14.0)
    p = m.project(38.71, -9.13)
    assert abs(p.x() - (440 + 1140) / 2) < 0.01 and abs(p.y() - 400) < 0.01
    view = json.loads(m.fit("[[38.70, -9.20], [38.75, -9.10]]", 40))
    c = m.centered(view["lat"], view["lon"], view["zoom"])
    m.setProperty("lat", c.y())
    m.setProperty("lon", c.x())
    m.setProperty("zoom", view["zoom"])
    for lat, lon in ((38.70, -9.20), (38.75, -9.10)):
        p = m.project(lat, lon)
        assert 479 <= p.x() <= 1101 and 39 <= p.y() <= 761
    del app


def test_nothing_from_the_older_pages_was_lost():
    """Every request the four older pages made is still made by the screen that replaced them."""
    code = "\n".join(p.read_text(encoding="utf-8") for p in [*PAGES.glob("*.qml"), PAGES.parent / "Main.qml"])
    for name in ("overview", "briefing", "checkin", "ask", "conversation", "forget", "nearby", "nearby_advice", "map"):
        assert f'"{name}"' in code, name
    main = (ROOT / "desktop" / "qml" / "Main.qml").read_text(encoding="utf-8")
    for old in ("today", "ask", "map", "nearby", "engine", "settings"):
        assert re.search(rf"\b{old}: \[", main), old


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell")
def test_one_slow_answer_is_not_an_outage():
    text = (ROOT / "windows" / "ops_status.ps1").read_text(encoding="utf-8")
    function = text[text.index("function Test-Link"):text.index("$answered = ")]
    asked = []

    class Slow(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(1)
            if len(asked) == 1:
                time.sleep(2.5)
            try:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")
            except OSError:
                pass

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        def run(port):
            out = subprocess.run(["powershell", "-NoProfile", "-Command", function + f'\nTest-Link "http://127.0.0.1:{port}/health" 2 1 100'],
                                 capture_output=True, text=True, timeout=60)
            return out.stdout.strip()
        assert run(server.server_port) == "2"
        server.shutdown()
        server.server_close()
        assert run(server.server_port) == "0"
    finally:
        server.server_close()


@qt
def test_a_route_and_a_plan_without_times_reach_the_map():
    """4.1.0: the stops of a day are joined on the map (a plan has no clock times) and open as one route."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from desktop.mapview import MapView
    app = QGuiApplication.instance() or QGuiApplication(["test"])
    m = MapView()
    m.setProperty("trail", "[[[38.70, -9.20], [38.71, -9.13]]]")
    assert m.property("trail") and len(m._lines) == 1
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("Shell", None)
    text = (ROOT / "desktop" / "qml" / "NineS" / "Fmt.qml").read_text(encoding="utf-8")
    body = text[text.index("    function apart("):text.index("    function month(")]
    part = QQmlComponent(engine)
    part.setData(("import QtQml\nQtObject {\n" + body + '''
        property string near: route([{lat: 38.70, lon: -9.13}, {lat: 38.71, lon: -9.13}, {lat: 38.715, lon: -9.13}])
        property string far: route([{lat: 38.70, lon: -9.13}, {lat: 38.79, lon: -9.39}])
        property real gap: apart({lat: 0, lon: 0}, {lat: 1, lon: 0})
    }''').encode(), QUrl())
    made = part.create()
    assert made is not None, part.errorString()
    assert "waypoints=38.71%2C-9.13" in made.property("near") and made.property("near").endswith("travelmode=walking")
    assert "travelmode" not in made.property("far") and "waypoints" not in made.property("far")
    assert abs(made.property("gap") - 69.1) < 0.2
    del made, part, engine, app
