"""NineS 1.3.1: Meowth joins #break_room (services/roundtable.py revision 2).

Offline and deterministic: a fake clock, a temp folder for the log, no model and no Discord.
"""

from __future__ import annotations

import random
import time

import pytest

from services import roundtable as rt_module
from services.roundtable import Message, Roundtable, parse_peers

PEERS = {"Zapp": 1001, "NineS": 1002, "Key": 1003, "Meowth": 1004}
REVISION_2_SHA256 = "aa0bd1901ef8eebefba16c0db9cd632d64ad7516f218c72249c48f81880aa5a3"
REVISION_3_SHA256 = "13cf71ac80e91be1a3303a9e97641b08ce72cfce946be6b5408fc4b53ce6870c"   # public copy: owner's name replaced by "Owner"
REVISION_4_SHA256 = "05aee0e03bdf3aa6617dd6981f0691a35ff75b7ca9339d39d8c23556d9c5e3e7"   # public copy of revision 4: "news" is a command word (1.6.1)
OWNER = 555


def make(tmp_path, me="NineS", peers=None):
    tick = {"t": time.mktime((2026, 11, 11, 12, 0, 0, 0, 0, -1))}
    rt = Roundtable(me, 444, dict(peers or PEERS), OWNER, str(tmp_path / me), now=lambda: tick["t"],
                    rng=random.Random(1))
    return rt, tick


def owner(text):
    return Message(OWNER, "Owner", text)


def bot(name, text):
    return Message(PEERS[name], name, text, is_bot=True)


def test_meowth_is_a_known_agent_with_its_role():
    assert "Meowth" in rt_module.AGENTS
    assert "stock-fund" in rt_module.AGENTS["Meowth"]
    assert list(rt_module.AGENTS)[:3] == ["Zapp", "NineS", "Key"]
    assert "meowth" not in rt_module.PLAIN_WORD_NAMES


def test_parse_peers_keeps_meowth_and_still_drops_unknown_names():
    raw = "Zapp=1001,NineS=1002,Key=1003,Meowth=1004,Bogus=9"
    assert parse_peers(raw) == PEERS
    assert parse_peers("meowth=7") == {"Meowth": 7}
    assert parse_peers("Zapp=1,NineS=2,Key=3") == {"Zapp": 1, "NineS": 2, "Key": 3}


@pytest.mark.parametrize("text, expected", [
    ("Meowth, how are the funds?", {"Meowth"}),
    ("so meowth what's SPY doing", {"Meowth"}),
    ("<@1004> any orders today?", {"Meowth"}),
    ("NineS and Meowth: thoughts?", {"NineS", "Meowth"}),
    ("Meowth's dashboard looks fine", set()),
    ("All four, good morning", {"Zapp", "NineS", "Key", "Meowth"}),
    ("all three, good morning", {"Zapp", "NineS", "Key", "Meowth"}),
    ("all four: thoughts?", {"Zapp", "NineS", "Key", "Meowth"}),
    ("what do you think, all three?", {"Zapp", "NineS", "Key", "Meowth"}),
    ("everyone, good morning", {"Zapp", "NineS", "Key", "Meowth"}),
    ("Meowth, why are all three funds down?", {"Meowth"}),
    ("all four horizons look weak, Meowth", {"Meowth"}),
    ("NineS, are all three of my trips booked?", {"NineS"}),
    ("hey all four, morning", {"Zapp", "NineS", "Key", "Meowth"}),
    ("ok All three, go", {"Zapp", "NineS", "Key", "Meowth"}),
    ("thanks, all three!", {"Zapp", "NineS", "Key", "Meowth"}),
    ("Good morning, all four.", {"Zapp", "NineS", "Key", "Meowth"}),
    ("what do all four of you think?", {"Zapp", "NineS", "Key", "Meowth"}),
    ("all three of you: one line each", {"Zapp", "NineS", "Key", "Meowth"}),
    ("Key, what do all three of you think?", {"Zapp", "NineS", "Key", "Meowth"}),
    ("Meowth, of all three, which has the best momentum?", {"Meowth"}),
    ("Meowth, did you sell all three, or just SPY?", {"Meowth"}),
    ("Meowth, buy all three: SPY, QQQ and IWM", {"Meowth"}),
    ("Meowth, momentum on all four: 3, 6, 9 and 12 months?", {"Meowth"}),
    ("all three funds are down", set()),
])
def test_who_a_message_addresses(tmp_path, text, expected):
    rt, _ = make(tmp_path)
    assert rt.names_in(text) == expected


def test_nines_answers_meowth_like_any_other_peer(tmp_path):
    rt, _ = make(tmp_path)
    d = rt.decide(bot("Meowth", "<@1002> is the boss travelling this week?"))
    assert (d.kind, d.peer) == ("peer_reply", "Meowth")
    assert rt.outgoing("Meowth", "Not this week.") == "<@1004> Not this week."
    d_other = rt.decide(bot("Meowth", "<@1001> how is BTC?"))
    assert d_other.kind == "ignore"


def test_without_meowth_in_the_settings_its_messages_are_ignored(tmp_path):
    peers = {k: v for k, v in PEERS.items() if k != "Meowth"}
    rt, _ = make(tmp_path, peers=peers)
    assert rt.decide(bot("Meowth", "<@1002> hello")).kind == "ignore"


def test_meowth_can_be_picked_for_the_daily_message(tmp_path):
    rt, _ = make(tmp_path)
    assert rt.parse_start('{"to": "Meowth", "text": "Any big moves this month?"}') == (
        "Meowth", "Any big moves this month?")
    assert "Meowth" in rt.start_prompt()


def test_roster_and_orders_command(tmp_path):
    rt, _ = make(tmp_path)
    assert "- Meowth: " in rt.rules_block()
    assert "orders" in rt_module.COMMAND_WORDS
    d = rt.decide(owner("@Meowth !orders"))
    assert d.kind == "ignore"  # a command for Meowth is not NineS's
    d2 = rt.decide(owner("@NineS !orders"))
    assert (d2.kind, d2.command) == ("command", "!orders")


def test_a_number_phrase_inside_a_sentence_does_not_spread_a_command(tmp_path):
    rt, _ = make(tmp_path, me="NineS")
    assert rt.decide(owner("Meowth !resume, all three funds look fine")).kind == "ignore"
    zapp, _ = make(tmp_path, me="Zapp")
    assert zapp.decide(owner("Meowth !stop, all four horizons are red")).kind == "ignore"
    for text in ("Meowth !resume and keep all three, thanks", "Meowth !stop, sell all three, now"):
        assert rt.decide(owner(text)).kind == "ignore", text
        assert zapp.decide(owner(text)).kind == "ignore", text
    d = rt.decide(owner("Zapp !resume, sell all three, then buy BTC"))
    assert d.kind == "ignore"  # a command for Zapp is not NineS's


def test_this_copy_is_roundtable_revision_4():
    """roundtable.py must be byte-identical in every agent: a change means a new revision in all of them."""
    import hashlib
    from pathlib import Path
    digest = hashlib.sha256(Path(rt_module.__file__).read_bytes()).hexdigest()
    assert digest == REVISION_4_SHA256 != REVISION_3_SHA256 != REVISION_2_SHA256
    assert rt_module.REVISION == 4 and list(rt_module.AGENTS)[-1] == "Smith" and "news" in rt_module.COMMAND_WORDS
