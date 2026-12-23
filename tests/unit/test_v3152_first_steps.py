"""NineS 3.15.2: the first steps know a phone that was quiet today, and the health page knows about refused photos."""
import time
from pathlib import Path

import pytest

from services.phone_photos import PhonePhotos
from tests.unit.test_v300_desk import add_point, ask, desk, run  # noqa: F401  (desk is a fixture)


def test_a_phone_that_was_quiet_today_still_counts(desk):  # noqa: F811
    assert ask(desk.desk, "overview")["data"]["phone_known"] is False
    run(add_point(desk.world.storage, when=time.time() - 3 * 86400))
    assert ask(desk.desk, "overview")["data"]["phone_known"] is True


def test_a_check_in_by_hand_is_not_a_phone(desk):  # noqa: F811
    run(add_point(desk.world.storage, when=time.time() - 60))
    import sqlite3
    with sqlite3.connect(desk.world.storage.db_path) as db:
        db.execute("UPDATE location_history SET source = 'desktop_checkin'")
    assert ask(desk.desk, "overview")["data"]["phone_known"] is False


def test_a_refused_photo_library_is_remembered_until_it_opens():
    class Link:
        refuse = True

        async def run(self, cmd, timeout=0):
            if self.refuse:
                raise RuntimeError("Error: unable to open database: authorization denied")
            return b"[]"
    photos = PhonePhotos(Link())
    with pytest.raises(RuntimeError):
        run(photos.shots(0, 10))
    assert "authorization denied" in photos.last_error
    photos.link.refuse = False
    assert run(photos.shots(0, 10)) == [] and photos.last_error == ""


def test_the_card_asks_for_a_phone_only_while_there_is_none():
    qml = (Path(__file__).resolve().parents[2] / "desktop" / "qml" / "pages" / "Welcome.qml").read_text(encoding="utf-8")
    assert "phone_known" in qml and "pings_today" not in qml
