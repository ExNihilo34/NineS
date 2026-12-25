"""5.11.0: a very wide window uses its width: the map stays beside the tools and "Looking back", and the NineS page shows three parts."""
from tests.unit.test_v300_desktop import app, qt, spin  # noqa: F401


@qt
def test_the_width_decides_what_stands_beside_the_page(app, tmp_path):  # noqa: F811
    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtQml import QQmlExpression
    from desktop import app as desk
    (tmp_path / "data").mkdir()
    desk.QML_MESSAGES.clear()
    qInstallMessageHandler(desk._qt_message)
    try:
        engine, shell, link = desk.build(tmp_path, app)
        win = engine.rootObjects()[0]

        def ask(words):
            value = QQmlExpression(engine.contextForObject(win), win, words).evaluate()
            value = value[0] if isinstance(value, tuple) else value
            spin(app, lambda: False, 0.15)
            return value

        def at(width):
            win.setProperty("width", width)
            ask("open('toolkit', { tool: 'money' })")
            tools = ask("p3.item.mapped")
            ask("open('nines', { tab: 'health' })")
            parts = ask("p4.item.beside.join(' ')")
            ask("open('journal')")
            ask("p2.item.show = 'look'")
            back = ask("p2.item.mapped")
            ask("p2.item.show = 'photos'")
            photos = ask("p2.item.mapped")
            ask("p2.item.show = 'days'")
            return tools, parts, back, photos, ask("p2.item.mapped")
        assert at(1340) == (False, "", False, False, True)
        assert at(2560) == (True, "news", True, False, True)
        assert at(3440) == (True, "news learned", True, False, True)
        assert ask("open('nines', { tab: 'phone' })") is None and ask("p4.item.beside.join(' ')") == "health news"
        noise = [m for m in desk.QML_MESSAGES if "font" not in m.lower()]
        assert not noise, "\n".join(noise)
        win.close()
        del engine
    finally:
        qInstallMessageHandler(None)


def test_the_pictures_in_the_readme_exist():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    named = set(re.findall(r"docs/pictures/[\w.-]+", (root / "README.md").read_text(encoding="utf-8")))
    assert named == {f"docs/pictures/{p.name}" for p in (root / "docs" / "pictures").iterdir()} and len(named) >= 10


@qt
def test_a_flight_asks_only_for_the_tiles_where_it_lands(app):  # noqa: F811
    from PySide6.QtGui import QImage, QPainter
    from desktop.mapview import MapView

    class Asked:
        def __init__(self):
            self.keys = []

        def get(self, z, x, y, dark, fetch=True):
            if fetch:
                self.keys.append((z, x, y))
    view = MapView()
    view.setWidth(800)
    view.setHeight(600)
    view.tiles = Asked()
    picture = QImage(800, 600, QImage.Format.Format_RGB32)

    def paint():
        view.tiles.keys.clear()
        painter = QPainter(picture)
        view.paint(painter)
        painter.end()
        return sorted(view.tiles.keys)
    view.setProperty("flying", True)
    assert paint() == []                                        # on the way: what is there, nothing new
    view.expect(38.71, -9.13, 14.0)
    landing = sorted(view.tiles.keys)
    for name, value in (("lat", 38.71), ("lon", -9.13), ("zoom", 14.0), ("flying", False)):
        view.setProperty(name, value)
    assert paint() == landing and 12 <= len(landing) <= 24 and {k[0] for k in landing} == {14}
