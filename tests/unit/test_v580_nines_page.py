"""5.8.0: the NineS page is a list that says how each thing stands, with the chosen one beside it."""
import re
from pathlib import Path

from services import live_config

QML = Path(__file__).resolve().parents[2] / "desktop" / "qml" / "pages"
SECTIONS = [title.split(" ", 1)[-1] for title, _ in live_config.sections()]


def names(text, start):
    """The keys of the JavaScript object that begins after `start`."""
    body = text[text.index(start) + len(start):]
    return re.findall(r'"([^"]+)": "', body[:body.index("})")])


def test_the_words_of_the_window_belong_to_sections_that_exist():
    settings, page = (QML / "Settings.qml").read_text(encoding="utf-8"), (QML / "Nines.qml").read_text(encoding="utf-8")
    assert sorted(names(settings, "property var about: ({")) == sorted(SECTIONS)
    assert set(names(settings, "property var titles: ({")) <= set(SECTIONS)
    assert sorted(names(page, "glyph: ({")) == sorted(SECTIONS)


def test_every_setting_can_be_found_and_opened_by_name():
    """Ctrl+K opens a setting with its section and its key; both come from NineS itself, so a new setting needs no change in the window."""
    palette = (QML / "Palette.qml").read_text(encoding="utf-8")
    assert "tab: x.section, at: x.key" in palette
    settings = (QML / "Settings.qml").read_text(encoding="utf-8")
    assert "page.at === key" in settings and "model: Api.on ? page.sections : []" in settings
    for _, keys in live_config.sections():
        for key in keys:
            assert live_config.SETTINGS[key].label and live_config.SETTINGS[key].help, key


def test_the_older_names_still_open_the_right_part():
    main = (QML.parent / "Main.qml").read_text(encoding="utf-8")
    assert 'engine: ["nines", { tab: "health" }]' in main and 'settings: ["nines", { tab: "settings" }]' in main
    page = (QML / "Nines.qml").read_text(encoding="utf-8")
    assert 'q.tab === "settings" ? "window"' in page and 'q.show === "phone"' in page
