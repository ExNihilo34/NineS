"""NineS's conversation memory: what you and NineS said, kept across restarts.

Two layers, both in the SQLite database:
- the exchanges since the last summary are sent to Claude verbatim as real user/assistant
  turns (so follow-ups like "cheaper ones?" or "continue" just work). Since 1.3.0 that window
  starts right after the summary and only grows until the next summary is written, so the
  start of the prompt stays identical from one question to the next and the prompt cache hits;
- everything older is folded into a short running summary by the cheap chat model,
  so a week-long trip's worth of chat stays in NineS's head for a few hundred tokens.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from services.llm import LLMBackend, Message, assistant_message, user_message, live_text
from services.storage import CompanionStorage

logger = logging.getLogger("nines.memory")

# Turns (one question or one answer each) sent verbatim: 8 exchanges.
RECENT_TURNS = 16
# Fold older turns into the summary once this many have piled up past it.
SUMMARIZE_AFTER = RECENT_TURNS + 12
# The window after a summary normally holds RECENT_TURNS..SUMMARIZE_AFTER turns. If summaries
# stop being written (model unreachable), it may grow to this many turns and no further; past
# it the oldest turns are left out HISTORY_DROP_STEP at a time, so the start of the window
# still only moves once every few exchanges.
HISTORY_HARD_CAP = 40
HISTORY_DROP_STEP = 8
# Caps so one giant itinerary can't crowd out the rest of the conversation.
MAX_QUESTION_CHARS = 1500
MAX_ANSWER_CHARS = 6000
MAX_SUMMARY_CHARS = 1800

SUMMARY_PROMPT = (
    "You maintain the long-term memory of NineS, a travel companion bot, for one traveler.\n"
    "Update the running summary below with the new conversation turns. Keep what will matter "
    "later: the traveler's plans, dates, hotel, preferences and dislikes, places already "
    "recommended or visited, open questions, and promises NineS made. Drop small talk and "
    "anything already covered. Write compact bullet points in plain English, newest facts "
    f"last, at most {MAX_SUMMARY_CHARS} characters. Return only the updated summary.\n\n"
    "=== CURRENT SUMMARY ===\n{summary}\n\n=== NEW TURNS (oldest first) ===\n{turns}"
)


def history_drop(count: int) -> int:
    """How many of the oldest turns after the summary to leave out so at most HISTORY_HARD_CAP
    are sent: 0 up to the cap, then whole steps of HISTORY_DROP_STEP (always an even number, so
    the window keeps starting on a question)."""
    if count <= HISTORY_HARD_CAP:
        return 0
    over = count - HISTORY_HARD_CAP
    return ((over + HISTORY_DROP_STEP - 1) // HISTORY_DROP_STEP) * HISTORY_DROP_STEP


# 1.6.2: the event loop keeps only a weak reference to a task, so a background task nobody holds can be
# garbage-collected before it finishes. Tasks started with _spawn are held here until they are done.
_BACKGROUND_TASKS: set = set()


def _spawn(coro) -> "asyncio.Task":
    task = asyncio.create_task(coro)
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return task


class ConversationMemory:
    def __init__(self, storage: CompanionStorage, client_getter: Callable[[], LLMBackend | None]) -> None:
        self.storage = storage
        self._client = client_getter
        self._summarizing: set[int] = set()

    async def messages(self, user_id: int) -> tuple[str, list[Message]]:
        """(summary of older chat, recent turns as Claude messages). The list always starts
        with a user turn and alternates, which is what the API requires."""
        summary, through_id = await self.storage.get_conversation_summary(user_id)
        if through_id <= 0:
            # No summary yet: the newest RECENT_TURNS turns, as before 1.3.0.
            rows = await self.storage.get_conversation_turns(user_id, limit=RECENT_TURNS)
        else:
            # Anchored: every turn after the summary, so asking another question only appends.
            count = await self.storage.count_conversation_turns(user_id, after_id=through_id)
            rows = await self.storage.get_conversation_turns(
                user_id, after_id=through_id, limit=max(count, 1)
            )
            rows = rows[history_drop(len(rows)):]
        out: list[Message] = []
        for r in rows:
            role = "assistant" if r["role"] == "assistant" else "user"
            text = (r["content"] or "").strip()
            if not text or (not out and role == "assistant"):
                continue
            if out and out[-1]["role"] == role:
                # Two of the same in a row (a lost answer): merge rather than break alternation.
                out[-1] = {"role": role, "content": f"{out[-1]['content']}\n\n{text}"}
                continue
            out.append(user_message(text) if role == "user" else assistant_message(text))
        if out and out[-1]["role"] == "user":
            out.pop()
        return summary, out

    async def recent_pairs(self, user_id: int, limit: int = 8) -> list[tuple[str, str]]:
        """The last `limit` exchanges as (question, answer), oldest first."""
        rows = await self.storage.get_conversation_turns(user_id, limit=limit * 2 + 1)
        pairs: list[tuple[str, str]] = []
        pending_q: str | None = None
        for r in rows:
            if r["role"] == "user":
                pending_q = r["content"]
            elif pending_q is not None:
                pairs.append((pending_q, r["content"]))
                pending_q = None
        return pairs[-limit:]

    async def last_exchange(self, user_id: int) -> tuple[str, str]:
        pairs = await self.recent_pairs(user_id, limit=1)
        return pairs[-1] if pairs else ("", "")

    async def remember(self, user_id: int, question: str, answer: str) -> None:
        await self.storage.add_conversation_turns(
            user_id, question.strip()[:MAX_QUESTION_CHARS], answer.strip()[:MAX_ANSWER_CHARS]
        )
        self._maybe_summarize(user_id)

    async def clear(self, user_id: int) -> None:
        await self.storage.clear_conversation(user_id)

    def _maybe_summarize(self, user_id: int) -> None:
        if user_id in self._summarizing or self._client() is None:
            return

        async def _run() -> None:
            self._summarizing.add(user_id)
            try:
                await self.summarize(user_id)
            except Exception:
                logger.debug("Conversation summary skipped", exc_info=True)
            finally:
                self._summarizing.discard(user_id)

        _spawn(_run())

    async def summarize(self, user_id: int, force: bool = False) -> bool:
        """Fold turns older than the recent window into the summary. Returns True if it did."""
        client = self._client()
        if client is None:
            return False
        summary, through_id = await self.storage.get_conversation_summary(user_id)
        count = await self.storage.count_conversation_turns(user_id, after_id=through_id)
        if count < (RECENT_TURNS + 2 if force else SUMMARIZE_AFTER):
            return False
        # Everything past the summary except the newest RECENT_TURNS turns.
        rows = await self.storage.get_conversation_turns(user_id, after_id=through_id, limit=count)
        to_fold = rows[: max(0, len(rows) - RECENT_TURNS)]
        if not to_fold:
            return False
        transcript = "\n".join(
            f"{'NineS' if r['role'] == 'assistant' else 'Traveler'}: {str(r['content'])[:600]}"
            for r in to_fold
        )
        with live_text(None):                           # a private note, not part of the answer
            new_summary = await client.generate(
                SUMMARY_PROMPT.format(summary=summary or "(empty)", turns=transcript),
                effort="low",
            )
        new_summary = (new_summary or "").strip()[:MAX_SUMMARY_CHARS]
        if not new_summary:
            return False
        await self.storage.save_conversation_summary(user_id, new_summary, int(to_fold[-1]["id"]))
        logger.info("Folded %d conversation turns into the summary for %s", len(to_fold), user_id)
        return True

    async def describe(self, user_id: int) -> dict[str, Any]:
        """For /health and /memory: how much NineS remembers."""
        summary, through_id = await self.storage.get_conversation_summary(user_id)
        recent = await self.storage.count_conversation_turns(user_id, after_id=through_id)
        return {"recent_turns": recent, "summary_chars": len(summary), "summary": summary}
