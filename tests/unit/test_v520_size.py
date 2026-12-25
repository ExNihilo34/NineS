"""NineS 5.2.0: larger text and buttons. Qt reads the scale before the first window, so the window has to come back."""
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from desktop import app as desk  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def clean(monkeypatch):
    monkeypatch.delenv("QT_SCALE_FACTOR", raising=False)
    monkeypatch.delenv(desk.PLAIN, raising=False)


def _home(tmp_path, prefs):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "desk_prefs.json").write_text(prefs, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("prefs,size", [('{"size": 125}', 125), ('{"size": 100}', 100), ('{"size": 400}', 100), ('{"size": "125"}', 100), ("{", 100), ("[]", 100)])
def test_the_chosen_size_is_handed_to_qt(tmp_path, monkeypatch, clean, prefs, size):
    env: dict = {}
    monkeypatch.setattr(desk.os, "environ", env)
    assert desk.use_size(_home(tmp_path, prefs)) == size
    assert env == ({"QT_SCALE_FACTOR": "1.25"} if size == 125 else {})


@pytest.mark.parametrize("name", ["QT_SCALE_FACTOR", desk.PLAIN])
def test_a_scale_somebody_set_stays(tmp_path, monkeypatch, name):
    monkeypatch.setattr(desk.os, "environ", {name: "2"})
    assert desk.use_size(_home(tmp_path, '{"size": 150}')) == 100 and desk.os.environ == {name: "2"}


def test_only_sizes_with_room_are_offered():
    assert desk.fits(2560, 1400, 100, 150) and desk.fits(1536, 816, 100, 125) and not desk.fits(1536, 816, 100, 150)
    assert desk.fits(1228, 652, 125, 100) and not desk.fits(1228, 652, 125, 150)          # measured in a window that is already larger


def test_the_next_window_starts_without_the_old_scale(monkeypatch):
    started = []
    monkeypatch.setattr(desk.subprocess, "Popen", lambda args, env: started.append((args, env)))
    monkeypatch.setattr(desk.os, "environ", {"QT_SCALE_FACTOR": "1.25", "PATH": "x", desk.PLAIN: "1"})
    desk._start_again(125)
    desk._start_again(100)
    desk._start_again(125, plain=True)
    assert [e for _, e in started] == [{"PATH": "x"}, {"QT_SCALE_FACTOR": "1.25", "PATH": "x"}, {"PATH": "x", desk.PLAIN: "1"}]


def test_the_smallest_window_is_the_same_in_both_places():
    text = (ROOT / "desktop" / "qml" / "Main.qml").read_text(encoding="utf-8")
    assert tuple(int(re.search(rf"minimum{k}: (\d+)", text)[1]) for k in ("Width", "Height")) == desk.SMALLEST
    assert json.dumps(desk.SIZES) == "[100, 110, 125, 150]"
