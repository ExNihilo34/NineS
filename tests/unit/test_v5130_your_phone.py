"""5.13.0: the phone page shows steps and code side by side, and never keeps a private link longer than it is looked at."""
from tests.unit.test_v300_desktop import app, qt, spin  # noqa: F401


@qt
def test_private_phone_links_are_forgotten_when_the_page_is_left(app, tmp_path):  # noqa: F811
    from PySide6.QtCore import QObject
    from PySide6.QtQml import QQmlExpression
    from desktop import app as desk

    engine, shell, link = desk.build(tmp_path, app)
    try:
        win = engine.rootObjects()[0]

        def ask(where, words):
            value = QQmlExpression(engine.contextForObject(where), where, words).evaluate()
            spin(app, lambda: False, 0.2)
            return value[0] if isinstance(value, tuple) else value
        ask(win, "open('settings', 'phone')")
        ways = next(o for o in win.findChildren(QObject) if o.metaObject().indexOfProperty("way") >= 0 and o.metaObject().indexOfProperty("ways") >= 0)

        def show():
            ask(ways, "page.phone = ({ app: 'https://example.test/app?k=1', owntracks: 'https://example.test/o', page: 'https://example.test/p', status: 'https://example.test/s' })")
        assert ask(ways, "page.part") == "phone"
        assert ask(ways, "link") == "" and ask(ways, "code") == ""
        show()
        assert ask(ways, "link").endswith("/app?k=1")
        ask(ways, "way = 'owntracks'")
        assert ask(ways, "link").endswith("/o")
        assert all(ask(ways, f"ways['{w}'].steps.length") >= 2 for w in ("app", "owntracks", "page", "status"))
        ask(win, "open('trips')")                               # to another page
        assert ask(ways, "page.phone === null") is True
        ask(win, "open('settings', 'phone')")
        show()
        ask(ways, "page.part = 'window'")                       # to another setting
        assert ask(ways, "page.phone === null") is True
    finally:
        engine.deleteLater()
