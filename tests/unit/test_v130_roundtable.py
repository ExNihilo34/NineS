"""NineS 1.3.0, requirement B: the shared #break_room rules in services/roundtable.py.

Offline and deterministic: a fake clock, a temp folder for the log, no model and no Discord.
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import random
import sys
import time
from pathlib import Path

import pytest

from services import roundtable as rt_module
from services.roundtable import Message, Roundtable

PEERS = {"Zapp": 1001, "NineS": 1002, "Key": 1003}
OWNER = 555
MODULE_PATH = Path(rt_module.__file__)


def make(tmp_path, me="Key"):
    tick = {"t": time.mktime((2026, 11, 9, 12, 0, 0, 0, 0, -1))}
    rt = Roundtable(me, 444, PEERS, OWNER, str(tmp_path / me), now=lambda: tick["t"], rng=random.Random(1))
    return rt, tick


def owner(text):
    return Message(OWNER, "Owner", text)


def bot(name, text):
    return Message(PEERS[name], name, text, is_bot=True)


# --------------------------------------------------------------------------- who is addressed
@pytest.mark.parametrize("text, expected", [
    ("@Key what's for dinner?", {"Key"}),
    ("@key what's for dinner?", {"Key"}),
    ("<@1003> what's for dinner?", {"Key"}),
    ("Key, what's for dinner?", {"Key"}),
    ("Key what's for dinner?", {"Key"}),
    ("key whats for dinner", {"Key"}),
    ("hey Key what's for dinner", {"Key"}),
    ("ok so Key, what's for dinner?", {"Key"}),
    ("what's for dinner, Key?", {"Key"}),
    ("Zapp and Key: thoughts?", {"Zapp", "Key"}),
    ("NineS, where am I?", {"NineS"}),
    ("nines where am I", {"NineS"}),
    ("@Zapp how's BTC, and @NineS where am I?", {"Zapp", "NineS"}),
])
def test_a_name_used_as_a_call_out_addresses_that_agent(tmp_path, text, expected):
    rt, _ = make(tmp_path)
    assert rt.names_in(text) == expected


@pytest.mark.parametrize("text", [
    "the key to this is patience",
    "The key to this is patience",
    "what is the key takeaway here?",
    "I lost my key, again",
    "that is key.",
    "I zapped the mosquito",
    "ask Key about the pantry later",
    "Key's shopping list was long",
    "Zapp's P&L is up today",
    "NineS's itinerary looks good",
    "NineS\u2019s itinerary looks good",
])
def test_the_plain_word_addresses_nobody(tmp_path, text):
    rt, _ = make(tmp_path)
    assert rt.names_in(text) == set()
    decision = rt.decide(owner(text))
    assert (decision.kind, decision.must_answer) == ("answer", False)  # open to all, PASS allowed


@pytest.mark.parametrize("text, expected", [
    ("what do you think NineS?", {"NineS"}),
    ("so NineS what's nearby", {"NineS"}),
    ("so nines what's nearby", {"NineS"}),
    ("I told NineS about it yesterday", {"NineS"}),
    ("how is zapp doing today", {"Zapp"}),
    ("Key, ask Zapp about BTC", {"Key", "Zapp"}),
    ("can zapp and nines compare notes", {"Zapp", "NineS"}),
    ("Zapp's P&L is up, NineS what's nearby?", {"NineS"}),
])
def test_names_that_are_not_ordinary_words_address_anywhere(tmp_path, text, expected):
    rt, _ = make(tmp_path)
    assert rt.names_in(text) == expected


def test_which_names_need_a_call_out_is_one_constant(tmp_path, monkeypatch):
    assert rt_module.PLAIN_WORD_NAMES == frozenset({"key"})
    rt, _ = make(tmp_path)
    assert rt.names_in("the key thing is that zapp is up") == {"Zapp"}
    monkeypatch.setattr(rt_module, "PLAIN_WORD_NAMES", frozenset({"key", "zapp"}))
    assert rt.names_in("the key thing is that zapp is up") == set()
    assert rt.names_in("Zapp, are you up?") == {"Zapp"}
    monkeypatch.setattr(rt_module, "PLAIN_WORD_NAMES", frozenset())
    assert rt.names_in("the key thing is that zapp is up") == {"Zapp", "Key"}


def test_only_the_named_agents_must_answer_and_the_others_stay_quiet(tmp_path):
    key, _ = make(tmp_path, "Key")
    zapp, _ = make(tmp_path, "Zapp")
    nines, _ = make(tmp_path, "NineS")
    text = "Key, ask Zapp about BTC"
    assert key.decide(owner(text)).must_answer is True
    assert zapp.decide(owner(text)).must_answer is True
    assert nines.decide(owner(text)).kind == "ignore"
    text = "what do you think NineS?"
    assert nines.decide(owner(text)).must_answer is True
    assert key.decide(owner(text)).kind == "ignore" and zapp.decide(owner(text)).kind == "ignore"


def test_a_message_without_text_does_not_crash(tmp_path):
    rt, _ = make(tmp_path)
    for author in (owner(None), bot("Zapp", None), Message(PEERS["Key"], "Key", None, is_bot=True)):
        decision = rt.decide(author)                      # e.g. an attachment with no caption
        assert decision.kind in ("answer", "ignore")
    d = rt.decide(owner(None))
    assert (d.kind, d.must_answer) == ("answer", False)
    assert rt.prompt_for(owner(None), d).endswith("New message from Owner:\n")
    assert rt.names_in(None) == set() and Roundtable.command_in(None) == ""
    assert not Path(rt.log_path).exists()                 # nothing empty is written to the log


@pytest.mark.parametrize("text", [
    "great team effort today",
    "the team did well",
    "what a team",
    "is the whole team asleep?",
    "all good here",
    "the agents are quiet",
])
def test_team_as_a_plain_word_does_not_address_everyone(tmp_path, text):
    rt, _ = make(tmp_path)
    assert rt.names_in(text) == set()


@pytest.mark.parametrize("text", [
    "@team status please",
    "@all status please",
    "@agents status please",
    "@everyone status please",
    "Team, status please",
    "team status please",
    "good morning team, status please",
    "status please, team",
    "everyone, status please",
    "everyone: thoughts on Lisbon?",
    "what do you all think?",
    "all of you: one line each",
])
def test_explicit_forms_address_all_agents(tmp_path, text):
    rt, _ = make(tmp_path, "NineS")
    assert rt.names_in(text) == set(PEERS)
    assert rt.decide(owner(text)).must_answer is True


def test_a_message_called_out_to_claudia_is_left_alone(tmp_path):
    rt, _ = make(tmp_path)
    assert rt.names_in("Claudia, restart Key") == {"Claudia"}
    assert rt.decide(owner("Claudia, restart Key")).kind == "ignore"
    assert rt.names_in("can claudia restart things?") == {"Claudia"}
    assert rt.names_in("Claudia's ops line is slow") == set()


def test_peer_agents_get_a_reply_only_when_they_call_us_out(tmp_path):
    rt, _ = make(tmp_path)
    assert rt.decide(bot("Zapp", "the key to this trade is patience")).kind == "ignore"
    assert rt.decide(bot("Zapp", "<@1003> what's in the pantry?")).kind == "peer_reply"
    assert rt.decide(Message(999, "OtherBot", "<@1003> hi", is_bot=True)).kind == "ignore"
    assert rt.decide(Message(777, "Stranger", "Key, hi")).kind == "ignore"


# --------------------------------------------------------------------------- commands
def test_only_known_command_words_are_commands(tmp_path):
    assert Roundtable.command_in("@Zapp !status please") == "!status please"
    assert Roundtable.command_in("Key !plan 80") == "!plan 80"
    assert Roundtable.command_in("@Key !LIST") == "!LIST"
    for known in ("help", "status", "restart", "pause", "resume", "plan", "approve", "inventory",
                  "stop", "positions", "report", "proposal", "apply", "revert", "add", "price"):
        assert known in rt_module.COMMAND_WORDS
        assert Roundtable.command_in(f"@Key !{known}") == f"!{known}"
    for text in ("@Key !important: buy milk", "Key, wow !nice", "@Key !planning ahead", "@Key x!help",
                 "@Key ! help", "@Key that's great!", "@Key !123"):
        assert Roundtable.command_in(text) == "", text


def test_command_decisions(tmp_path):
    rt, _ = make(tmp_path)
    d = rt.decide(owner("@Key !list please"))
    assert (d.kind, d.command) == ("command", "!list please")
    assert rt.decide(owner("<@1001> !status")).kind == "ignore"         # Zapp's, not ours
    assert rt.decide(owner("!list")).kind == "ignore"                   # bare command
    assert rt.decide(owner("!whatever this is")).kind == "ignore"       # bare unknown !word: nobody asked
    d = rt.decide(owner("Key, !important: we're out of milk"))          # not a command: ordinary message
    assert (d.kind, d.must_answer, d.command) == ("answer", True, "")
    assert rt.decide(bot("Zapp", "<@1003> !list")).kind == "peer_reply"  # agents can't run commands


# --------------------------------------------------------------------------- log trimming
def test_log_is_trimmed_on_every_50th_append_only(tmp_path, monkeypatch):
    rt, _ = make(tmp_path)
    calls = []
    real_trim = rt._trim_log
    monkeypatch.setattr(rt, "_trim_log", lambda: (calls.append(1), real_trim())[1])
    for i in range(49):
        rt.remember(owner(f"message {i}"))
    assert calls == []
    rt.remember(owner("message 49"))
    assert len(calls) == 1
    for i in range(50, 120):
        rt.remember_mine(f"message {i}")
    assert len(calls) == 2
    assert rt_module.TRIM_EVERY == 50
    rt.remember(owner("   "))                 # empty messages are not appended and do not count
    assert len(Path(rt.log_path).read_text(encoding="utf-8").splitlines()) == 120


def test_trim_writes_a_temp_file_and_swaps_it_in(tmp_path, monkeypatch):
    monkeypatch.setattr(rt_module, "LOG_KEEP", 5)
    rt, _ = make(tmp_path)
    for i in range(49):
        rt.remember(owner(f"message {i}"))
    Path(rt.log_path).write_text(
        "".join(f'{{"ts": 1, "who": "Owner", "text": "old {i}"}}\n' for i in range(300)), encoding="utf-8")
    swaps, opened_for_write = [], []
    real_replace, real_open = rt_module.os.replace, open

    def spy_replace(src, dst):
        swaps.append((src, dst))
        return real_replace(src, dst)

    def spy_open(path, mode="r", *args, **kwargs):
        if "w" in mode:
            opened_for_write.append(str(path))
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(rt_module.os, "replace", spy_replace)
    monkeypatch.setattr("builtins.open", spy_open)
    rt.remember(owner("the 50th"))                       # triggers the trim
    monkeypatch.undo()
    tmp = rt.log_path + ".tmp"
    assert swaps == [(tmp, rt.log_path)]
    assert opened_for_write == [tmp]                     # the log itself is never truncated in place
    assert not Path(tmp).exists() and Path(tmp).parent == Path(rt.log_path).parent
    lines = Path(rt.log_path).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 5 and "the 50th" in lines[-1] and "old 299" in lines[-2]


def test_a_failed_swap_leaves_the_log_untouched(tmp_path, monkeypatch):
    monkeypatch.setattr(rt_module, "LOG_KEEP", 5)
    rt, _ = make(tmp_path)
    Path(rt.log_path).write_text(
        "".join(f'{{"ts": 1, "who": "Owner", "text": "old {i}"}}\n' for i in range(300)), encoding="utf-8")

    def broken_replace(_src, _dst):
        raise OSError("disk full")

    monkeypatch.setattr(rt_module.os, "replace", broken_replace)
    rt._trim_log()                                       # must not raise
    assert len(Path(rt.log_path).read_text(encoding="utf-8").splitlines()) == 300


def test_trimming_still_bounds_the_log_file(tmp_path, monkeypatch):
    monkeypatch.setattr(rt_module, "LOG_KEEP", 20)
    rt, _ = make(tmp_path)
    for i in range(600):
        rt.remember(owner(f"message {i}"))
    lines = Path(rt.log_path).read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 20 + 200 + rt_module.TRIM_EVERY
    assert '"message 599"' in lines[-1]


# --------------------------------------------------------------------------- transcript sizes
def test_transcript_is_20_lines_and_3500_chars(tmp_path):
    assert (rt_module.MEMORY_LINES, rt_module.MEMORY_CHARS) == (20, 3500)
    rt, _ = make(tmp_path)
    for i in range(30):
        rt.remember(owner(f"short message {i}"))
    rows = rt.transcript().splitlines()
    assert len(rows) == 20
    assert rows[0].endswith("Owner: short message 10") and rows[-1].endswith("Owner: short message 29")

    long_rt, _ = make(tmp_path, "Zapp")
    for i in range(30):
        long_rt.remember(owner(f"long message {i} " + "x" * 600))
    text = long_rt.transcript()
    assert len(text) <= 3500
    assert text.startswith("[") and f"long message 29" in text       # whole lines, newest kept
    prompt = long_rt.prompt_for(owner("and now?"), long_rt.decide(owner("and now?")))
    assert "long message 20 " not in prompt


def test_daily_start_prompt_shows_only_the_last_10_lines(tmp_path):
    assert rt_module.START_MEMORY_LINES == 10
    rt, _ = make(tmp_path)
    for i in range(30):
        rt.remember(owner(f"note number {i:02d}"))
    prompt = rt.start_prompt()
    shown = [ln for ln in prompt.splitlines() if "note number" in ln]
    assert len(shown) == 10
    assert "note number 20" in shown[0] and "note number 29" in shown[-1]
    assert "note number 19" not in prompt


# --------------------------------------------------------------------------- one file for three agents
def test_module_is_self_contained_standard_library_only():
    tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative imports: the file is copied into other packages"
            roots.add((node.module or "").split(".")[0])
    assert roots <= set(sys.stdlib_module_names), roots - set(sys.stdlib_module_names)


def test_module_loads_under_another_package_name_and_keeps_its_public_api(tmp_path):
    spec = importlib.util.spec_from_file_location("key_roundtable_copy", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    params = lambda fn: list(inspect.signature(fn).parameters)  # noqa: E731
    R = module.Roundtable
    assert params(R.__init__) == ["self", "me", "channel_id", "peers", "owner_id", "state_dir", "now", "rng"]
    assert params(module.parse_peers) == ["raw"] and params(module.mention) == ["user_id"]
    assert params(R.names_in) == ["self", "text"] and params(R.command_in) == ["text"]
    assert params(R.decide) == ["self", "msg"] and params(R.remember) == ["self", "msg", "mine"]
    assert params(R.memory) == ["self", "lines"] and params(R.transcript) == ["self", "lines", "chars"]
    assert params(R.prompt_for) == ["self", "msg", "decision"] and params(R.outgoing) == ["self", "peer", "text"]
    for name in ("remember_mine", "rules_block", "is_pass", "replies_left", "start_due", "record_start",
                 "record_peer_reply", "start_prompt", "parse_start", "peer_name", "enabled", "me_id"):
        assert hasattr(R, name), name
    assert [f for f in module.Message.__dataclass_fields__] == ["author_id", "author_name", "content", "is_bot", "ts"]
    assert [f for f in module.Decision.__dataclass_fields__] == ["kind", "command", "must_answer", "peer"]
    assert (module.PASS, module.MAX_STARTS_PER_DAY, module.MAX_REPLIES_PER_DAY) == ("PASS", 1, 3)
    assert module.parse_peers("Zapp=1,NineS=2,Key=3,Bogus=4") == {"Zapp": 1, "NineS": 2, "Key": 3}


def test_break_room_basics_are_unchanged(tmp_path):
    rt, tick = make(tmp_path, "NineS")
    d = rt.decide(owner("I'm bored tonight"))
    assert (d.kind, d.must_answer) == ("answer", False)
    prompt = rt.prompt_for(owner("and the weather?"), d)
    assert "exactly PASS" in prompt and prompt.endswith("New message from Owner:\nand the weather?")
    d_peer = rt.decide(bot("Zapp", "<@1002> is Owner travelling this week?"))
    assert (d_peer.kind, d_peer.peer) == ("peer_reply", "Zapp")
    for _ in range(rt_module.MAX_REPLIES_PER_DAY):
        rt.record_peer_reply()
    assert rt.decide(bot("Zapp", "<@1002> again?")).kind == "ignore"
    rt.remember_mine("<@1001> Yes, Lisbon until Friday.")
    transcript = rt.transcript()
    assert "Zapp: @NineS is Owner" in transcript and "NineS: @Zapp Yes, Lisbon" in transcript and "<@" not in transcript
    start_at = rt._load()["start_at"]
    tick["t"] = start_at + 1
    assert rt.start_due()
    rt.record_start()
    assert not rt.start_due()
    assert rt.parse_start('{"to": "Key", "text": "Owner lands Friday."}') == ("Key", "Owner lands Friday.")
    assert rt.outgoing("Key", "hi") == "<@1003> hi"
