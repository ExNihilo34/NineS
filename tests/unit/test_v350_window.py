"""NineS 3.5.0: pictures, files, clocks and the code to scan, in the desktop program."""
import base64
import importlib.util
import json
from datetime import datetime, timezone

import pytest

QT = pytest.mark.skipif(importlib.util.find_spec("PySide6") is None, reason="PySide6 is not installed here")


@pytest.fixture(scope="module")
def shell(tmp_path_factory):
    from PySide6.QtGui import QGuiApplication

    from desktop.app import Shell
    app = QGuiApplication.instance() or QGuiApplication(["test", "-platform", "offscreen"])
    made = Shell(tmp_path_factory.mktemp("home"), "test")
    yield made
    assert app is not None


@QT
def test_pictures_are_made_small_enough_to_send(shell, tmp_path):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QImage
    big = QImage(4000, 1000, QImage.Format.Format_ARGB32)
    big.fill(0xFF336699)
    big.save(str(tmp_path / "a photo ü.png"))
    got = json.loads(shell.picture(QUrl.fromLocalFile(str(tmp_path / "a photo ü.png"))))
    small = QImage.fromData(base64.b64decode(got["data"]))
    assert got["type"] == "image/jpeg" and (small.width(), small.height()) == (1568, 392)
    (tmp_path / "no.png").write_text("not a picture")
    assert shell.picture(QUrl.fromLocalFile(str(tmp_path / "no.png"))) == ""


@QT
def test_files_are_saved_and_a_bad_folder_is_said(shell, tmp_path):
    from PySide6.QtCore import QUrl
    said = []
    shell.toast.connect(lambda text, kind: said.append(kind))
    assert shell.saveText("Día uno ✈️", QUrl.fromLocalFile(str(tmp_path / "x.md")))
    assert (tmp_path / "x.md").read_text(encoding="utf-8") == "Día uno ✈️"
    assert not shell.saveText("x", QUrl.fromLocalFile(str(tmp_path / "nowhere" / "x.md")))
    assert said == ["ok", "bad"]
    assert shell.suggestFile('My "trip": day/1.html').toLocalFile().endswith("My -trip-- day-1.html")


@QT
def test_a_moment_on_another_clock(shell):
    noon = datetime(2027, 1, 14, 12, tzinfo=timezone.utc).timestamp()
    assert shell.timeAt("Europe/Lisbon", noon) == "12:00 PM" and shell.timeAt("Asia/Tokyo", noon) == "9:00 PM"


@QT
@pytest.mark.skipif(importlib.util.find_spec("segno") is None, reason="segno is not installed here")
def test_the_code_is_a_picture_made_here(shell):
    from PySide6.QtGui import QImage
    data = shell.code("https://example.com/app?user_id=1&token=" + "x" * 43)
    assert data.startswith("data:image/png;base64,")
    picture = QImage.fromData(base64.b64decode(data.split(",", 1)[1]))
    assert picture.width() == picture.height() > 200
