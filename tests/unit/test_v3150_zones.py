"""NineS 3.15.0: the journal tells the time of the place."""
import asyncio

import pytest

from services import zones

LISBON, SEATTLE, NOWHERE = {"lat": 38.71, "lon": -9.13}, {"lat": 47.61, "lon": -122.34}, {"lat": 0.0, "lon": 0.0}


def test_each_spot_is_asked_about_once_and_kept(tmp_path):
    asked = []

    async def ask(lat, lon):
        asked.append((lat, lon))
        return "Europe/Lisbon" if lat < 40 else None

    async def run():
        z = zones.Zones(tmp_path / "zones.json", ask)
        rows = await z.fill([dict(LISBON), dict(LISBON, lat=38.72), dict(SEATTLE), dict(NOWHERE), {"lat": None, "lon": None}])
        assert [r["zone"] for r in rows] == ["Europe/Lisbon", "Europe/Lisbon", "", "", ""] and len(asked) == 2
        again = await zones.Zones(tmp_path / "zones.json", ask).fill([dict(LISBON)])
        assert again[0]["zone"] == "Europe/Lisbon" and len(asked) == 2
    asyncio.run(run())
    assert zones.mark([dict(LISBON)], zones.read(tmp_path / "zones.json"))[0]["zone"] == "Europe/Lisbon"


def test_a_slow_or_broken_service_never_holds_the_journal_up(tmp_path):
    async def ask(lat, lon):
        if lat > 40:
            raise RuntimeError("down")
        await asyncio.sleep(30)

    async def run():
        rows = await asyncio.wait_for(zones.Zones(tmp_path / "zones.json", ask).fill([dict(LISBON), dict(SEATTLE)], wait=0.05), 2)
        assert [r["zone"] for r in rows] == ["", ""]
    asyncio.run(run())


def test_a_damaged_file_is_no_problem(tmp_path):
    (tmp_path / "zones.json").write_text("[1", encoding="utf-8")
    assert zones.read(tmp_path / "zones.json") == {}


def test_the_window_writes_the_moment_on_the_clock_there(tmp_path):
    pytest.importorskip("PySide6.QtGui")
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication(["NineS", "-platform", "offscreen"])
    from desktop.app import Shell
    (tmp_path / "data").mkdir()
    shell = Shell(tmp_path, "3.15.0")
    assert app and shell.stamp("Europe/Lisbon", 1782466380, "ddd d h:mm AP") == "Fri 26 10:33 AM"      # summer time counts
    assert shell.stamp("Asia/Tokyo", 1782466380, "MMMM yyyy, d h:mm AP") == "June 2026, 26 6:33 PM"
    assert shell.stamp("not a zone", 1782466380, "yyyy") == "2026"
