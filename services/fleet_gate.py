"""NineS's side of the fleet chat budget (1.4.0).

The rules and the shared file live in services/fleet_budget.py, which is the same file, byte for
byte, in every agent that chats: one daily dollar cap for all of them together, of which bot-to-bot
talk may use only a share. This module is NineS's glue:

  * `ChatBudget.allow(kind)` is asked BEFORE a chat reply is requested from the model;
  * `ChatBudget.charge(calls, kind)` is told AFTER it what the reply cost, worked out here from the
    token counts the model reported (services/llm.py `usage_scope`).

What counts as chat: an ordinary message Owner sends NineS ("owner"), an answer to him in #break_room
("owner"), an answer to another agent there and NineS's own daily message to one ("peer").
Morning briefs, arrival briefings, journals, reflections and code proposals are NOT chat and are not
counted here. Slash commands and "@NineS !help" never call the model, so nothing here can block them.

Fail closed: any trouble reading the shared budget means "no chat reply", never "free chat".
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any, Iterable, Optional

from services.fleet_budget import FleetBudget

logger = logging.getLogger("nines.fleet")

AGENT_NAME = "NineS"
OWNER, PEER = "owner", "peer"

# USD per million tokens: (input, output). Anthropic's list prices on 2026-11-19 for prompts up to
# 100K tokens; NineS's prompts are far below that. Matched by the model id starting with the name.
PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "gemini-2.5-flash": (0.30, 2.50),
    # 2.11.0: Oracle runs on the owner's own computer: no bill per word (services/oracle.py).
    "oracle/": (0.0, 0.0),
}
# A model that is not in the table is counted at this deliberately HIGH rate, so a new or mistyped
# model name can only make NineS stop chatting sooner, never spend more than the cap allows.
DEFAULT_PRICE: tuple[float, float] = (10.00, 50.00)
CACHE_WRITE_MULTIPLIER = 1.25   # cache writes cost 1.25x input
CACHE_READ_MULTIPLIER = 0.10    # cache reads cost 0.1x input
WEB_SEARCH_USD = 0.01           # per web search the model ran ($10 per 1,000 searches)

FLEET_CAP_NOTE = (
    "The agents' shared chat budget for today is used up, so I can't write a chat reply until tomorrow. "
    "My slash commands still work, and here is what I know directly:"
)

_TRUTHY = {"1", "true", "yes", "on"}


def price_for(model: str) -> tuple[float, float]:
    name = (model or "").strip().lower()
    for known, price in sorted(PRICES.items(), key=lambda item: -len(item[0])):
        if name.startswith(known):
            return price
    return DEFAULT_PRICE


def cost_usd(calls: Iterable[dict[str, Any]]) -> float:
    """Dollars for the model requests collected by llm.usage_scope()."""
    total = 0.0
    for call in calls:
        in_rate, out_rate = price_for(str(call.get("model", "")))
        total += (
            int(call.get("input_tokens", 0)) * in_rate
            + int(call.get("output_tokens", 0)) * out_rate
            + int(call.get("cache_write_tokens", 0)) * in_rate * CACHE_WRITE_MULTIPLIER
            + int(call.get("cache_read_tokens", 0)) * in_rate * CACHE_READ_MULTIPLIER
        ) / 1_000_000 + int(call.get("web_searches", 0)) * WEB_SEARCH_USD
    return round(total, 6)


def rehearsing() -> bool:
    """True in tests and dry runs: the real shared file in C:\\AI Agent\\fleet is then never touched."""
    env = os.environ
    return (
        env.get("DRY_RUN", "").strip().lower() in _TRUTHY
        or env.get("TRIUMVIRATE_SANDBOX", "").strip().lower() in _TRUTHY
        or bool(env.get("PYTEST_CURRENT_TEST"))
        or "pytest" in sys.modules
    )


def budget_folder(base_dir: Optional[Path] = None) -> Optional[Path]:
    """None = the fleet's real folder (fleet_budget.py decides); a private folder when rehearsing."""
    if not rehearsing():
        return None
    base = Path(base_dir) if base_dir is not None else Path(__file__).resolve().parent.parent
    return base / "data" / "fleet_rehearsal"


class ChatBudget:
    """allow() before a chat reply, charge() after it. Never raises."""

    def __init__(self, budget: Any = None, base_dir: Optional[Path] = None) -> None:
        self._budget = budget
        self._base_dir = base_dir

    @property
    def budget(self) -> Any:
        if self._budget is None:
            self._budget = FleetBudget(AGENT_NAME, budget_folder(self._base_dir))
        return self._budget

    def allow(self, kind: str = OWNER) -> bool:
        try:
            return bool(self.budget.allow(kind))
        except Exception as exc:
            logger.warning("The fleet chat budget could not be checked (%s); no chat reply for this message.",
                           type(exc).__name__)
            return False

    def charge(self, calls: Iterable[dict[str, Any]], kind: str = OWNER) -> float:
        """Count what these model requests cost against today. Returns the dollars counted."""
        calls = list(calls)
        if not calls:
            return 0.0  # no model request was made (offline, or a test's stand-in model): nothing to write
        try:
            cost = cost_usd(calls)
            self.budget.add(cost, kind=kind, calls=len(calls))
            return cost
        except Exception as exc:
            logger.warning("A chat cost could not be added to the fleet budget: %s", type(exc).__name__)
            return 0.0

    def snapshot(self) -> dict:
        try:
            return dict(self.budget.snapshot())
        except Exception:
            return {}
