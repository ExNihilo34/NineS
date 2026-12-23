"""NineS 3.14.0: the emergency number is there at once, also while NineS is off."""
import asyncio
import re
from pathlib import Path

from desktop import saved
from services.emergency import emergency
from services.storage import CompanionStorage

PAGES = Path(__file__).resolve().parents[2] / "desktop" / "qml" / "pages"


def _home(tmp_path, code):
    import sqlite3
    db = tmp_path / "nines_companion.db"
    asyncio.run(CompanionStorage(db).init_db())
    con = sqlite3.connect(db)
    con.execute("INSERT INTO user_state (user_id, latitude, longitude, neighborhood, city, country, country_code, formatted_address, updated_at) "
                "VALUES (1, 35.0, 135.7, 'Gion', 'Kyoto', 'Japan', ?, 'Somewhere 1', 1790000000)", (code,))
    con.commit()
    con.close()


def test_saved_data_knows_the_number(tmp_path):
    _home(tmp_path, "JP")
    got = saved.answer(tmp_path, "overview", {})["data"]
    assert got["money"]["emergency_number"] == emergency("JP") and re.match(r"\d", got["money"]["emergency_number"])
    assert got["place"]["address"] == "Somewhere 1" and "currency_code" not in got["money"]


def test_an_unknown_country_gives_no_invented_number(tmp_path):
    _home(tmp_path, "XX")
    assert saved.answer(tmp_path, "overview", {})["data"]["money"]["emergency_number"] == ""


def test_the_page_does_not_wait_for_the_hospitals():
    page = (PAGES / "Toolkit.qml").read_text(encoding="utf-8")
    card = page.split("id: sos", 1)[1].split("GridLayout", 1)[0]
    assert "emergency_number" in card and "Call" in card
    assert not re.search(r"visible: [^;\n]*(?<!!)!page\.waiting\.emergency", card)
