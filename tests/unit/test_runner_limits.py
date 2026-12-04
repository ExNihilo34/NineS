"""Unit tests for action limits, the runner and the Discord adapter (no network)."""

from __future__ import annotations

import json
import logging
from datetime import date
from unittest.mock import MagicMock

import pytest

from nines.discord_adapter import DiscordAdapter, sandbox_active
from nines.limits import ActionLimiter, LimitReached
from nines.runner import run_once


DAY = date(2026, 11, 8)


def _reply_events(count: int) -> list[str]:
    return [json.dumps({"type": "discord_reply", "content": f"reply {n}"}) for n in range(count)]


def _dry_adapter(monkeypatch) -> tuple[DiscordAdapter, MagicMock, MagicMock]:
    session = MagicMock()
    adapter = DiscordAdapter(token=None, channel_id="123456789", dry_run=True, session=session)
    send = MagicMock(wraps=adapter.send)
    monkeypatch.setattr(adapter, "send", send)
    return adapter, send, session


# ---------------------------------------------------------------- limiter


def test_per_run_limit_raises_after_cap(tmp_path):
    limiter = ActionLimiter(max_per_run=1, max_per_day=100, state_path=tmp_path / "state.json", today=lambda: DAY)
    limiter.allow()
    with pytest.raises(LimitReached):
        limiter.allow()
    assert limiter.count() == 1


def test_cli_accepts_zero_action_limits():
    from nines.__main__ import build_parser

    args = build_parser().parse_args(["--max-actions", "0", "--max-per-day", "0"])

    assert args.max_actions == 0
    assert args.max_per_day == 0


def test_per_day_limit_persists_across_runs(tmp_path):
    state = tmp_path / "logs" / "limits_state.json"
    first = ActionLimiter(max_per_run=10, max_per_day=2, state_path=state, today=lambda: DAY)
    first.allow()
    first.allow()
    with pytest.raises(LimitReached):
        first.allow()

    second = ActionLimiter(max_per_run=10, max_per_day=2, state_path=state, today=lambda: DAY)
    assert second.day_count() == 2
    with pytest.raises(LimitReached):
        second.allow()
    assert second.count() == 0


def test_per_day_limit_resets_on_a_new_day(tmp_path):
    state = tmp_path / "limits_state.json"
    today = ActionLimiter(max_per_run=10, max_per_day=1, state_path=state, today=lambda: DAY)
    today.allow()

    tomorrow = ActionLimiter(max_per_run=10, max_per_day=1, state_path=state, today=lambda: date(2026, 11, 9))
    tomorrow.allow()
    assert tomorrow.count() == 1


# ---------------------------------------------------------------- runner


def test_runner_stops_at_per_run_limit(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    adapter, send, session = _dry_adapter(monkeypatch)
    limiter = ActionLimiter(max_per_run=1, max_per_day=100, state_path=tmp_path / "logs" / "limits_state.json", today=lambda: DAY)

    run_once(_reply_events(3), adapter, limiter, tmp_path, True)

    assert send.call_count == 1
    assert limiter.count() == 1
    assert "limit" in caplog.text.lower()
    assert not session.mock_calls


def test_runner_ignores_non_json_lines(tmp_path, monkeypatch):
    adapter, send, _ = _dry_adapter(monkeypatch)
    limiter = ActionLimiter(max_per_run=10, max_per_day=100, state_path=tmp_path / "logs" / "limits_state.json", today=lambda: DAY)
    events = ["not json at all", "", json.dumps({"type": "discord_reply", "content": "hello"}), "{broken"]

    run_once(events, adapter, limiter, tmp_path, True)

    assert send.call_count == 1


def test_runner_dry_run_writes_no_metrics(tmp_path, monkeypatch):
    adapter, _, _ = _dry_adapter(monkeypatch)
    limiter = ActionLimiter(max_per_run=10, max_per_day=100, state_path=tmp_path / "logs" / "limits_state.json", today=lambda: DAY)

    run_once(_reply_events(2), adapter, limiter, tmp_path, True)

    assert not (tmp_path / "logs" / "metrics.jsonl").exists()


# ---------------------------------------------------------------- adapter


def test_dry_run_adapter_makes_no_network_calls(caplog):
    caplog.set_level(logging.INFO)
    session = MagicMock()
    adapter = DiscordAdapter(token="placeholder", channel_id="123456789", dry_run=True, session=session)

    assert adapter.refuses_real_actions() is True
    assert adapter.send("hello") is None
    assert not session.mock_calls
    text = caplog.text.lower()
    assert "dry" in text
    assert "discord" in text


def test_sandbox_env_forces_refusal(monkeypatch):
    monkeypatch.delenv("DRY_RUN", raising=False)
    monkeypatch.setenv("TRIUMVIRATE_SANDBOX", "1")
    assert sandbox_active() is True
    session = MagicMock()
    adapter = DiscordAdapter(token="placeholder", channel_id="123456789", dry_run=False, session=session)
    assert adapter.refuses_real_actions() is True
    assert adapter.send("hello") is None
    assert not session.mock_calls


def test_missing_channel_raises(monkeypatch):
    monkeypatch.delenv("DRY_RUN", raising=False)
    monkeypatch.delenv("TRIUMVIRATE_SANDBOX", raising=False)
    session = MagicMock()
    with pytest.raises(Exception):
        adapter = DiscordAdapter(token="placeholder", channel_id=None, dry_run=False, session=session, sleep=lambda _s: None)
        adapter.send("hello")
