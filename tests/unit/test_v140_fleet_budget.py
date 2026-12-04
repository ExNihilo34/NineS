"""NineS 1.4.0: chat is checked against, and counted in, the fleet's shared daily chat budget.

Offline and deterministic: a temp folder for the shared file, a stand-in model that reports token
counts through services.llm's usage scope, no Discord connection.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import bot as bot_module
from services import fleet_budget, fleet_gate, llm
from services.agent import TravelCompanionAgent
from services.fleet_budget import DAILY_CAP_USD, PEER_SHARE, FleetBudget
from services.fleet_gate import FLEET_CAP_NOTE, OWNER, PEER, ChatBudget, cost_usd, price_for
from services.storage import CompanionStorage

UID = 4242
FLEET_BUDGET_SHA256 = "9f17496febeb10bcae9d4a4dbb9cccbc195019ffb4eded47c31d77c69c1e94eb"
NOON = datetime(2026, 11, 19, 12, 0, 0)


class MeteredLLM:
    """Stands in for Claude: counts its calls and reports token usage like the real backend does."""

    name = "FakeLLM"
    model = "claude-haiku-5-5"

    def __init__(self, input_tokens=2000, output_tokens=400, fail=False) -> None:
        self.calls = 0
        self.input_tokens, self.output_tokens, self.fail = input_tokens, output_tokens, fail

    async def chat(self, messages, **kwargs):
        self.calls += 1
        llm._note_usage(self.model, self.input_tokens, self.output_tokens)
        if self.fail:
            raise RuntimeError("the model went away")
        return "A plain answer."

    async def generate(self, prompt, **kwargs):
        return await self.chat([prompt], **kwargs)


def run(coro):
    async def settled():
        result = await coro
        await asyncio.sleep(0.05)   # let the agent's background database work finish before the loop closes
        return result
    return asyncio.run(settled())


def budget_in(tmp_path, agent="NineS") -> FleetBudget:
    return FleetBudget(agent, tmp_path / "fleet", now=lambda: NOON)


async def new_agent(tmp_path, model, budget) -> TravelCompanionAgent:
    storage = CompanionStorage(tmp_path / "nines.db")
    await storage.init_db()
    agent = TravelCompanionAgent("", "", storage, location_service=None, weather_currency=None)
    agent._client = model
    agent.chat_budget = ChatBudget(budget)
    return agent


def fake_bot(agent):
    """Just enough of TravelCompanionBot for _roundtable_answer (no Discord)."""
    return SimpleNamespace(agent=agent)


def answer(bot, prompt="hello", kind=OWNER):
    return bot_module.TravelCompanionBot._roundtable_answer(bot, prompt, kind=kind)


# =========================================================================== the shared file
def test_the_shared_budget_file_is_the_fleets_copy_byte_for_byte():
    digest = hashlib.sha256(Path(fleet_budget.__file__).read_bytes()).hexdigest()
    assert digest == FLEET_BUDGET_SHA256
    assert DAILY_CAP_USD == 2.0 and PEER_SHARE == 0.75


# =========================================================================== prices
def test_cost_is_worked_out_from_the_reported_tokens():
    calls = [{"model": "claude-haiku-5-5", "input_tokens": 1_000_000, "output_tokens": 1_000_000,
              "cache_read_tokens": 1_000_000, "cache_write_tokens": 1_000_000, "web_searches": 2}]
    assert cost_usd(calls) == pytest.approx(0.10 + 0.50 + 0.01 + 0.125 + 0.02)
    assert price_for("claude-sonnet-5-5") == (2.0, 10.0)
    assert price_for("claude-haiku-5-5-20260101") == (0.10, 0.50)   # a dated id is still Haiku 5.5


def test_an_unknown_model_is_counted_at_the_high_default_never_as_free():
    assert price_for("some-new-model") == fleet_gate.DEFAULT_PRICE
    assert fleet_gate.DEFAULT_PRICE[0] >= max(p[0] for p in fleet_gate.PRICES.values())
    assert cost_usd([{"model": "", "input_tokens": 1000, "output_tokens": 1000}]) > 0


# =========================================================================== usage scope
def test_usage_scope_collects_only_the_calls_made_inside_it():
    async def scenario():
        llm._note_usage("claude-haiku-5-5", 5, 5)            # outside any scope: dropped
        with llm.usage_scope() as first:
            llm._note_usage("claude-haiku-5-5", 10, 20, cache_read=3, cache_write=4, web_searches=1)

            async def other_conversation():
                with llm.usage_scope() as second:
                    llm._note_usage("claude-sonnet-5-5", 7, 8)
                return second

            second = await asyncio.create_task(other_conversation())
        assert first == [{"model": "claude-haiku-5-5", "input_tokens": 10, "output_tokens": 20,
                          "cache_read_tokens": 3, "cache_write_tokens": 4, "web_searches": 1}]
        assert [c["model"] for c in second] == ["claude-sonnet-5-5"]
    run(scenario())


def test_the_real_claude_backend_reports_into_the_scope():
    backend = llm.ClaudeBackend.__new__(llm.ClaudeBackend)
    backend.model, backend.usage = "claude-haiku-5-5", {
        "requests": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0}
    usage = SimpleNamespace(input_tokens=11, output_tokens=22, cache_read_input_tokens=33,
                            cache_creation_input_tokens=44,
                            server_tool_use=SimpleNamespace(web_search_requests=2))
    with llm.usage_scope() as spent:
        backend._log_usage(SimpleNamespace(usage=usage, model="claude-sonnet-5-5"))
    assert spent == [{"model": "claude-sonnet-5-5", "input_tokens": 11, "output_tokens": 22,
                      "cache_read_tokens": 33, "cache_write_tokens": 44, "web_searches": 2}]
    assert backend.usage["requests"] == 1 and backend.usage["input_tokens"] == 11   # /health totals as before


# =========================================================================== ordinary chat (owner)
def test_an_allowed_chat_reply_is_answered_and_its_cost_reaches_the_shared_file(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(), budget_in(tmp_path)
        agent = await new_agent(tmp_path, model, budget)
        assert await agent.ask(UID, "Where should I eat?") == "A plain answer."
        assert model.calls == 1
        view = budget.snapshot()
        expected = (2000 * 0.10 + 400 * 0.50) / 1_000_000
        assert view["spent_usd"] == pytest.approx(expected) and view["peer_usd"] == 0.0
        assert view["by_agent"]["NineS"] == {"usd": pytest.approx(expected), "calls": 1}
    run(scenario())


def test_when_the_fleet_cap_is_spent_chat_gets_no_model_call_but_still_an_answer(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(), budget_in(tmp_path)
        budget_in(tmp_path, "Zapp").add(DAILY_CAP_USD, "owner")      # another agent used the whole day
        agent = await new_agent(tmp_path, model, budget)
        text = await agent.ask(UID, "Where should I eat?")
        assert model.calls == 0
        assert text.startswith(FLEET_CAP_NOTE)
        assert budget.snapshot()["spent_usd"] == pytest.approx(DAILY_CAP_USD)   # nothing added
    run(scenario())


def test_briefs_and_reports_are_not_chat_and_are_neither_blocked_nor_counted(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(), budget_in(tmp_path)
        budget_in(tmp_path, "Zapp").add(DAILY_CAP_USD, "owner")
        agent = await new_agent(tmp_path, model, budget)
        assert await agent.ask(UID, "Write today's Morning Brief.", remember=False) == "A plain answer."
        assert model.calls == 1
        assert "NineS" not in budget.snapshot()["by_agent"]
    run(scenario())


def test_a_failed_request_that_used_tokens_is_still_counted(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(fail=True), budget_in(tmp_path)
        agent = await new_agent(tmp_path, model, budget)
        text = await agent.ask(UID, "Where should I eat?")
        assert "couldn't reach" in text
        assert budget.snapshot()["by_agent"]["NineS"]["calls"] == 1
    run(scenario())


def test_a_damaged_budget_file_means_no_chat(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(), budget_in(tmp_path)
        budget.folder.mkdir(parents=True)
        budget.path.write_text("{ this is not the budget file", encoding="utf-8")
        agent = await new_agent(tmp_path, model, budget)
        assert (await agent.ask(UID, "Where should I eat?")).startswith(FLEET_CAP_NOTE)
        assert await answer(fake_bot(agent), kind=OWNER) == ""
        assert model.calls == 0
    run(scenario())


def test_a_budget_that_raises_fails_closed_and_never_breaks_a_reply(tmp_path):
    class Broken:
        def allow(self, kind):
            raise OSError("disk says no")

        def add(self, *args, **kwargs):
            raise OSError("disk says no")

    gate = ChatBudget(Broken())
    assert gate.allow(OWNER) is False and gate.allow(PEER) is False
    assert gate.charge([{"model": "claude-haiku-5-5", "input_tokens": 1, "output_tokens": 1}], OWNER) == 0.0


def test_the_owners_lower_cap_in_the_settings_file_is_obeyed(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(), budget_in(tmp_path)
        budget.folder.mkdir(parents=True)
        budget.settings_path.write_text(json.dumps({"daily_cap_usd": 0}), encoding="utf-8")
        agent = await new_agent(tmp_path, model, budget)
        assert (await agent.ask(UID, "hello")).startswith(FLEET_CAP_NOTE) and model.calls == 0
    run(scenario())


# =========================================================================== #break_room
def test_break_room_answer_to_the_owner_counts_as_owner_and_to_a_peer_as_peer(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(), budget_in(tmp_path)
        bot = fake_bot(await new_agent(tmp_path, model, budget))
        assert await answer(bot, kind=OWNER) == "A plain answer."
        one = budget.snapshot()["spent_usd"]
        assert one > 0 and budget.snapshot()["peer_usd"] == 0.0
        assert await answer(bot, kind=PEER) == "A plain answer."
        view = budget.snapshot()
        assert view["peer_usd"] == pytest.approx(one) and view["spent_usd"] == pytest.approx(2 * one)
        assert view["by_agent"]["NineS"]["calls"] == 2
    run(scenario())


def test_when_the_peer_share_is_spent_bots_go_quiet_but_the_owner_is_still_answered(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(), budget_in(tmp_path)
        budget_in(tmp_path, "Key").add(DAILY_CAP_USD * PEER_SHARE, "peer")   # the bots used their share
        agent = await new_agent(tmp_path, model, budget)
        bot = fake_bot(agent)
        assert await answer(bot, kind=PEER) == "" and model.calls == 0
        assert await answer(bot, kind=OWNER) == "A plain answer."
        assert await agent.ask(UID, "hello") == "A plain answer."
        assert model.calls == 2
    run(scenario())


def test_when_the_fleet_cap_is_spent_break_room_is_quiet_for_everyone(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(), budget_in(tmp_path)
        budget_in(tmp_path, "Meowth").add(DAILY_CAP_USD, "owner")
        bot = fake_bot(await new_agent(tmp_path, model, budget))
        assert await answer(bot, kind=OWNER) == "" and await answer(bot, kind=PEER) == ""
        assert model.calls == 0
    run(scenario())


def test_the_daily_message_to_another_agent_is_peer_talk(tmp_path):
    async def scenario():
        model, budget = MeteredLLM(), budget_in(tmp_path)
        agent = await new_agent(tmp_path, model, budget)
        seen = []

        class Bot(SimpleNamespace):
            async def _roundtable_answer(self, prompt, kind=OWNER):
                seen.append(kind)
                return "PASS"

        table = SimpleNamespace(record_start=lambda: None, start_prompt=lambda: "p", parse_start=lambda _r: None)
        await bot_module.TravelCompanionBot._roundtable_start(Bot(agent=agent, roundtable=table))
        assert seen == [PEER]
    run(scenario())


# =========================================================================== rehearsal folder
def test_in_a_dry_run_the_real_fleet_folder_is_never_used(tmp_path, monkeypatch):
    monkeypatch.setenv("DRY_RUN", "1")
    folder = fleet_gate.budget_folder(tmp_path)
    assert folder == tmp_path / "data" / "fleet_rehearsal"
    gate = ChatBudget(base_dir=tmp_path)
    assert gate.allow(OWNER) is True
    gate.charge([{"model": "claude-haiku-5-5", "input_tokens": 1000, "output_tokens": 1000}], OWNER)
    assert (folder / "chat_budget.json").is_file()
    assert Path(gate.budget.folder) == folder


def test_under_pytest_the_real_fleet_folder_is_never_used_even_with_dry_run_switched_off(tmp_path, monkeypatch):
    for name in ("DRY_RUN", "TRIUMVIRATE_SANDBOX", "FLEET_BUDGET_DIR"):
        monkeypatch.delenv(name, raising=False)
    assert fleet_gate.rehearsing() is True
    gate = ChatBudget(base_dir=tmp_path)
    gate.charge([{"model": "claude-haiku-5-5", "input_tokens": 1000, "output_tokens": 1000}], PEER)
    assert Path(gate.budget.folder) == tmp_path / "data" / "fleet_rehearsal" != Path(fleet_budget.DEFAULT_FOLDER)
    assert (tmp_path / "data" / "fleet_rehearsal" / "chat_budget.json").is_file()


def test_outside_tests_and_dry_runs_the_fleets_own_folder_is_used(monkeypatch):
    for name in ("DRY_RUN", "TRIUMVIRATE_SANDBOX", "PYTEST_CURRENT_TEST"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delitem(__import__("sys").modules, "pytest", raising=False)
    assert fleet_gate.rehearsing() is False
    assert fleet_gate.budget_folder() is None            # fleet_budget.py then uses C:\AI Agent\fleet
    monkeypatch.setenv("FLEET_BUDGET_DIR", "X:\\elsewhere")
    assert fleet_budget.budget_folder() == Path("X:\\elsewhere")


def test_a_stand_in_model_that_reports_no_usage_writes_nothing(tmp_path):
    budget = budget_in(tmp_path)
    assert ChatBudget(budget).charge([], OWNER) == 0.0
    assert not budget.folder.exists()
