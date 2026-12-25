"""5.12.0: a NineS that has nothing to show yet, or is off, says so in plain words."""
import json

from tests.unit.test_v300_desktop import app, qt, spin  # noqa: F401


@qt
def test_an_empty_window_with_nines_off_says_what_to_do_and_shows_no_red_messages(app, tmp_path):  # noqa: F811
    from PySide6.QtCore import QObject
    from PySide6.QtQml import QQmlExpression
    from desktop import app as desk

    engine, shell, link = desk.build(tmp_path, app)
    try:
        win = engine.rootObjects()[0]
        shown = []
        link.answered.connect(lambda _id, text: shown.append(json.loads(text)))

        def words():
            return {o.property("text") for o in win.findChildren(QObject)
                    if isinstance(o.property("text"), str) and o.property("visible")}

        def go(page):
            QQmlExpression(engine.contextForObject(win), win, f"open('{page}')").evaluate()
            spin(app, lambda: False, 0.4)
            return words()
        assert spin(app, lambda: link.property("state") == "off", 8)
        spin(app, lambda: False, 0.4)
        first = words()
        assert "NineS is not running." in first and "Nothing saved yet" in first and "One moment…" not in first
        assert "Brief me" not in first                          # nothing to brief about, so no grey button either
        assert "Nothing saved yet" in go("trips")
        assert "Nothing saved yet" in go("journal")
        assert any("works while NineS is running" in t for t in go("toolkit"))
        assert any(not a["ok"] for a in shown)                  # requests did fail …
        assert not any(t.startswith("NineS isn't running") for t in words())      # … and the red line at the top says it once
        from_ = QQmlExpression(engine.contextForObject(win), win, "p3.item ? 1 : 0").evaluate()
        assert from_
    finally:
        engine.deleteLater()


def test_the_check_up_names_the_place_in_the_window_and_the_command():
    from services.checkup import build
    lines = build({"phone": {"age_s": None}}).lines
    said = next(x.text for x in lines if x.label == "Phone")
    assert "Your phone" in said and "`/tracker`" in said
