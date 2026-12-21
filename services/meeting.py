"""NineS's seat in the meeting room (1.5.0).

The room's rules are in services/partners.py, the same file byte for byte in every agent of the room (Zapp,
Meowth, Morpheus, NineS, ...). This file is what is NineS's own: what it shows the others, its chat-model call,
and where it posts.

What NineS can do in the room: talk, give and take advice, make plans, keep notes, and write proposals for
Owner. What it cannot do: it has no settings the room can change (its own self-tuning rules keep going through
accept_rule_suggestion() in services/agent.py, as before), it never changes code, and it never tells the room
where Owner is, where he is going or anything from his trips, journal or chats: its desk holds only facts
about NineS itself.

Every chat-model call is checked against, and counted in, the fleet's shared daily chat budget as bot-to-bot
talk ("peer"), like NineS's answers to other agents in #break_room. No budget left, no model, no partner there:
NineS still shows its desk and simply says nothing.

    .env  NINES_MEETING_ROOM=0    keeps NineS out of the room (default: in). The room's own switch, set by
                                  Owner in Zapp's window or with Zapp's `!partner off`, stops every agent.

The talk is posted in the Discord channel named #meeting_room (NineS's bot must be allowed to post there); when
that channel can't be found or the post fails, partners.py posts the line in #nines instead.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

import nines
from services import partners
from services.fleet_gate import PEER, ChatBudget, rehearsing
from services.llm import usage_scope

logger = logging.getLogger("nines.meeting")

AGENT = "NineS"
_VOICE = ("You are NineS, {owner}'s travel companion: curious, warm and observant, a good listener. You do not trade "
          "and you hold no money. In the room you help the others with plain sense and good questions. {owner}'s "
          "privacy comes first: never say or guess where {owner} is, where he is going, or anything from his trips, "
          "journal or chats with you; your desk holds only facts about yourself, and every number you state must "
          "be one from the desks in front of you.")


def voice() -> str:
    """NineS's voice in the room, with the owner's name from OWNER_NAME in .env (2.0.0; "Owner" when unset)."""
    return _VOICE.format(owner=nines.owner_name())


VOICE = _VOICE.format(owner="Owner")   # the wording with no name set (what the tests read)
MAX_TOKENS = 2000            # one answer: the room's JSON (say, advice, plan, notes, a proposal) fits well inside
CALL_TIMEOUT_SECONDS = 150   # a model call that takes longer is given up (and still counted if it used tokens)
POST_TIMEOUT_SECONDS = 30
OFF_ENV = "NINES_MEETING_ROOM"
_OFF = {"0", "false", "no", "off"}


def enabled() -> bool:
    """False with NINES_MEETING_ROOM=0, and in tests and dry runs (the real shared folder is never touched)."""
    if os.environ.get(OFF_ENV, "").strip().lower() in _OFF:
        return False
    return not rehearsing()


# ---------------------------------------------------------------- what NineS shows the room
def desk(base_dir: Path, budget: Optional[ChatBudget] = None) -> dict:
    """Facts about NineS itself only: never a place, a trip, a journal entry or a chat."""
    out: dict = {"what": partners.ROLES[AGENT], "version": nines.RUNTIME_VERSION,
                 "privacy": f"NineS never shares where {nines.owner_name()} is, his trips, journal or chats in this room."}
    try:
        from services import live_config
        out["rules_learned_from_owner"] = len(live_config.load_rules().get("rules") or [])
    except Exception:
        pass
    try:
        folder = Path(base_dir) / "proposals"
        out["code_ideas_written_for_owner"] = len(list(folder.glob("*.md"))) if folder.is_dir() else 0
    except OSError:
        pass
    if budget is not None:
        snap = budget.snapshot()
        if snap and not snap.get("unreadable"):
            mine = (snap.get("by_agent") or {}).get(AGENT) or {}
            out["fleet_chat_budget_today_usd"] = {
                "cap": round(float(snap.get("cap_usd") or 0), 2), "spent_by_all": round(float(snap.get("spent_usd") or 0), 2),
                "spent_by_nines": round(float(mine.get("usd") or 0), 4)}
    return out


# ---------------------------------------------------------------- calling into the bot's event loop
def _run(loop: asyncio.AbstractEventLoop, make: Callable[[], Awaitable[Any]], timeout: float) -> Any:
    """Run a coroutine on the bot's event loop and wait for it, from a worker thread. Called on the loop's own
    thread (it should not be), it only schedules the coroutine and returns None, so it can never deadlock."""
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        loop.create_task(make())
        return None
    future = asyncio.run_coroutine_threadsafe(make(), loop)
    try:
        return future.result(timeout=timeout)
    except Exception:
        future.cancel()
        raise


# ---------------------------------------------------------------- the seat
def build(loop: asyncio.AbstractEventLoop, client: Callable[[], Any], say: Callable[[str], Awaitable[Any]],
          room: Callable[[str], Awaitable[bool]], base_dir: Path, budget: Optional[ChatBudget] = None,
          folder: Optional[Path] = None, clock: Callable[[], float] = time.time) -> Optional[partners.Partner]:
    """NineS's Partner object, or None when it stays out of the room (switched off, a test or dry run without
    an explicit folder, or no shared folder).

    client() -> the model backend (services/llm.py) or None; say(text) posts in #nines; room(text) posts in
    #meeting_room and returns False when it could not."""
    if folder is None:
        if not enabled():
            return None
        folder = partners.default_folder()
    if folder is None:
        return None
    budget = budget if budget is not None else ChatBudget(base_dir=base_dir)

    async def ask(system: str, user: str) -> Optional[str]:
        backend = client()
        if backend is None:
            logger.info("Meeting room: no chat model, so NineS only listens")
            return None
        with usage_scope() as spent:
            try:
                return (await backend.generate(user, system=system, json_mode=True, max_tokens=MAX_TOKENS)).strip()
            except Exception as exc:
                logger.warning("Meeting room: the chat model call failed (%s)", type(exc).__name__)
                return None
            finally:
                budget.charge(spent, PEER)

    def call(system: str, user: str) -> Optional[str]:
        if not budget.allow(PEER):
            logger.info("Meeting room: the fleet's chat budget does not allow bot-to-bot talk right now; no call")
            return None
        try:
            return _run(loop, lambda: ask(system, user), CALL_TIMEOUT_SECONDS)
        except Exception as exc:
            logger.warning("Meeting room: no answer this time (%s)", type(exc).__name__)
            return None

    def post_home(text: str) -> None:
        _run(loop, lambda: say(text), POST_TIMEOUT_SECONDS)

    def post_room(text: str) -> bool:
        try:
            return _run(loop, lambda: room(text), POST_TIMEOUT_SECONDS) is not False
        except Exception as exc:
            logger.warning("Meeting room: the post to #meeting_room failed (%s)", type(exc).__name__)
            return False

    return partners.Partner(AGENT, voice(), call, dict, lambda values: None, lambda: desk(base_dir, budget),
                            post_home, folder=folder, clock=clock, background=True, log=logger, room=post_room)


async def run_forever(seat: partners.Partner, is_closed: Callable[[], bool], every: float = 60.0,
                      first_wait: float = 90.0) -> None:
    """The bot's background task: one tick of the room a minute, in a worker thread so Discord never waits on a
    file or a model call. Never raises."""
    await asyncio.sleep(first_wait)
    while not is_closed():
        try:
            await asyncio.to_thread(seat.tick)
        except Exception as exc:
            logger.warning("Meeting room: this round was skipped (%s)", type(exc).__name__)
        await asyncio.sleep(every)


def overview(folder: Optional[Path], what: str = "status", now: Optional[float] = None) -> str:
    """For Owner's /meeting command (read-only): the room's status, its plans, or what NineS keeps in mind."""
    if folder is None:
        return "🤝 NineS is not in the meeting room in this run."
    now = time.time() if now is None else now
    if what == "plans":
        return partners.plans_text(folder)
    if what == "memory":
        return partners.memory_text(folder, AGENT)
    text = partners.status_text(folder, now)
    return text.replace("`!partner off|propose|strategy|limits` sets the freedom",
                        "Zapp's `!partner off|propose|strategy|limits` (or its window) sets the freedom", 1)


__all__ = ["AGENT", "VOICE", "build", "desk", "enabled", "overview", "run_forever"]
