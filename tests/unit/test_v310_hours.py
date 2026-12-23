"""NineS 3.1.0: opening hours in plain words, and a chat that shows what the traveler asked."""
from datetime import datetime

import pytest

from services.hours import now_at, week
from services.shapes import turn_dict

WED = datetime(2026, 12, 23)                                    # a Wednesday


@pytest.mark.parametrize("hours, at, is_open, words", [
    ("Mo-Fr 06:00-19:00; Sa,Su 07:00-19:00", 10, True, "Open until 7 PM"),
    ("Mo-Fr 06:00-19:00; Sa,Su 07:00-19:00", 2, False, "Opens at 6 AM"),
    ("Mo-Fr 06:00-19:00; Sa,Su 07:00-19:00", 20, False, "Closed, opens tomorrow 6 AM"),
    ("Tu-Su 17:00-02:00", 1, True, "Open until 2 AM"),                 # still open from last night
    ("Mo 10:00-12:00", 9, False, "Closed, opens Monday 10 AM"),
    ("11:30-14:30,17:00-22:00", 15, False, "Opens at 5 PM"),
    ("24/7", 3, True, "Open day and night"),
    ("Mo-Su 08:00-20:00; We off", 12, False, "Closed, opens tomorrow 8 AM"),
    ("Mo-Su 08:30-20:00; PH off", 8, False, "Opens at 8:30 AM"),
    ("Fr-Mo 09:00-17:00", 12, False, "Closed, opens Friday 9 AM"),
])
def test_everyday_hours(hours, at, is_open, words):
    assert now_at(hours, WED.replace(hour=at)) == {"open": is_open, "text": words}


@pytest.mark.parametrize("hours", ["", "sunrise-sunset", "Mo-Fr 09:00+", "by appointment", "Dec 24 off", "Jan-Mar: Mo 10:00-12:00",
                                   "Mo[1] 10:00-12:00", "We off"])
def test_anything_unusual_is_left_alone_instead_of_guessed(hours):
    assert now_at(hours, WED) is None


def test_public_holidays_never_change_the_weekdays():
    assert week("Mo-Fr 08:00-12:00; PH off") == week("Mo-Fr 08:00-12:00")


def test_the_chat_shows_the_question_not_the_instructions():
    said = "Give the user the exact local phrases needed for: **the check, please** in their current location (or…"
    assert turn_dict("user", said, 1)["text"] == "How do I say: the check, please"
    said = "The user is looking for **cafe** near their current phone GPS location (Downtown, Seattle). Recommend…"
    assert turn_dict("user", said, 1)["text"] == "Cafe near me"
    said = "The user is looking for **ramen** in or near **Shibuya**, which is NOT where…"
    assert turn_dict("user", said, 1)["text"] == "Ramen in Shibuya"
    assert turn_dict("user", "Where is **my** hotel?", 1)["text"] == "Where is **my** hotel?"
    assert turn_dict("assistant", "PRIMARY_LOCAL_PHRASE: Hola\n\n**Hola**", 1)["text"] == "**Hola**"
