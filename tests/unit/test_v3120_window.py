"""NineS 3.12.0: the last screen comes back at once; pictures and files through the window's own helpers."""
import json
import os

import pytest

pytest.importorskip("PySide6.QtGui")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402

from desktop.app import Shell  # noqa: E402


@pytest.fixture
def shell(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication(["NineS"])
    (tmp_path / "data").mkdir()
    made = Shell(tmp_path, "3.12.0")
    made.app = app
    return made


def test_the_last_screen_is_kept_for_half_a_day(shell):
    assert shell.lastScreen() == ""
    shell.keepScreen(json.dumps({"place": {"name": "Alfama"}}))
    assert json.loads(shell.lastScreen())["place"]["name"] == "Alfama"
    file = shell.data_dir / "desk_screen.json"
    kept = json.loads(file.read_text(encoding="utf-8"))
    file.write_text(json.dumps({**kept, "at": kept["at"] - 13 * 3600}), encoding="utf-8")
    assert shell.lastScreen() == ""
    for bad in ("{", "[]", '{"at": "x", "overview": {}}', '{"at": 1}'):
        file.write_text(bad, encoding="utf-8")
        assert shell.lastScreen() == ""
    shell.keepScreen("not json")                                    # no error, nothing kept
    assert shell.lastScreen() == ""


def test_a_pasted_picture_is_made_small_enough_to_send(shell):
    big = QImage(4000, 1000, QImage.Format.Format_RGB32)
    big.fill(QColor("#3366aa"))
    QGuiApplication.clipboard().setImage(big)                        # the test's own clipboard, not the PC's
    got = json.loads(shell.pastedPicture())
    assert got["type"] == "image/jpeg" and got["name"] == "Pasted picture" and len(got["data"]) > 500
    QGuiApplication.clipboard().setText("just words")
    assert shell.pastedPicture() == ""


def test_a_file_is_written_where_the_dialog_said(shell, tmp_path):
    said = []
    shell.toast.connect(lambda text, kind: said.append(kind))
    where = tmp_path / "My journal ü.html"
    assert shell.saveText("<p>Olá</p>", QUrl.fromLocalFile(str(where))) and where.read_text(encoding="utf-8") == "<p>Olá</p>"
    assert not shell.saveText("x", QUrl.fromLocalFile(str(tmp_path / "missing" / "a.html"))) and said == ["ok", "bad"]
