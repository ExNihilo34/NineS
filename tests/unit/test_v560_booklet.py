"""5.6.0: a trip as a PDF. Runs where the desktop's own Python is (.venv-desk); skipped elsewhere."""
from __future__ import annotations

import copy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("NINES_NO_TILES", "1")
pytest.importorskip("PySide6")
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

from desktop import book  # noqa: E402

DAY = {"date": "2027-03-10", "label": "Wed Mar 10", "title": "Hills", "miles": 1.2, "lines": [[[38.71, -9.14, 1.0], [38.72, -9.13, 60.0]]],
       "seen": [{"name": "Castle", "lat": 38.714, "lon": -9.133}], "stops": [], "usd": 11.5,
       "notes": [{"title": "<img src=x>", "body": "One\n<b>two</b>", "rating": 4}]}
EMPTY = {"date": "2027-03-11", "label": "Thu Mar 11", "title": "", "miles": 0.0, "lines": [], "seen": [], "stops": [], "usd": 0, "notes": []}
STORY = {"title": "Lisbon & <more>", "dates": "Mar 10 – 12", "days": [DAY, EMPTY], "miles": 1.2, "seen": 1, "notes": 1, "usd": 211.5}


@pytest.fixture(scope="module")
def app():
    return QGuiApplication.instance() or QGuiApplication([])


def test_nothing_typed_becomes_markup():
    page = book.page(STORY, picture=False)
    assert "&lt;img src=x&gt;" in page and "One<br>&lt;b&gt;two&lt;/b&gt;" in page and "Lisbon &amp; &lt;more&gt;" in page and "★★★★" in page
    assert "OpenStreetMap" not in page and "OpenStreetMap" in book.page(STORY, picture=True)          # the map is credited when it is there
    assert page.count("<h2") == 1                                                                     # a day with nothing saved is left out


def test_the_file_is_whole_or_not_there(app, tmp_path):
    where = tmp_path / "Lisbon.pdf"
    chart = book.chart(STORY, patience=0.5)
    assert isinstance(chart, QImage) and chart.width() == book.WIDE * 2
    assert book.write(STORY, chart, where) and where.read_bytes()[:5] == b"%PDF-" and [p.name for p in tmp_path.iterdir()] == ["Lisbon.pdf"]
    before = where.read_bytes()
    assert not book.write(STORY, None, tmp_path / "no such folder" / "x.pdf") and where.read_bytes() == before


def test_a_trip_without_a_way_has_no_map(app, tmp_path):
    bare = copy.deepcopy(STORY)
    bare["days"][0]["lines"], bare["days"][0]["seen"] = [], []
    assert book.chart(bare) is None and book.write(bare, None, tmp_path / "bare.pdf")
