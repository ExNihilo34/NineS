"""Acceptance coverage for the NineS public command-line agent."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import nines


def _run_agent(tmp_path: Path, *args: str, stdin: str = "", env: dict[str, str] | None = None):
    command_env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"DISCORD_TOKEN", "DISCORD_BOT_TOKEN", "API_KEY", "OPENAI_API_KEY"}
    }
    command_env.update(env or {})
    command_env["PYTHONPATH"] = os.pathsep.join(
        part for part in sys.path if part
    )
    return subprocess.run(
        [sys.executable, "-m", "nines", *args],
        cwd=tmp_path,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=60,
        env=command_env,
    )


def test_r1_appends_reply_duration_metric_after_a_reply(tmp_path, monkeypatch):
    """R1."""
    monkeypatch.chdir(tmp_path)

    started = 1_700_000_000.0
    finished = 1_700_000_001.25
    nines.after_discord_reply(started_at=started, finished_at=finished)

    metrics_path = tmp_path / "logs" / "metrics.jsonl"
    rows = [json.loads(line) for line in metrics_path.read_text(encoding="utf-8").splitlines()]

    assert len(rows) == 1
    assert rows[0]["ts"] == finished
    assert rows[0]["metric"] == "reply_seconds"
    assert rows[0]["seconds"] == 1.25


def test_r1_appends_without_replacing_prior_metrics(tmp_path, monkeypatch):
    """R1."""
    monkeypatch.chdir(tmp_path)
    logs = tmp_path / "logs"
    logs.mkdir()
    metrics_path = logs / "metrics.jsonl"
    metrics_path.write_text(
        json.dumps({"ts": 1, "metric": "existing_metric", "value": 2}) + "\n",
        encoding="utf-8",
    )

    nines.after_discord_reply(started_at=10.0, finished_at=10.5)

    rows = [json.loads(line) for line in metrics_path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2
    assert rows[0]["metric"] == "existing_metric"
    assert rows[1] == {"ts": 10.5, "metric": "reply_seconds", "seconds": 0.5}


def test_r2_metric_hook_does_not_change_the_reply_result(tmp_path, monkeypatch):
    """R2."""
    monkeypatch.chdir(tmp_path)

    reply = {"id": "900000000000000001", "content": "unchanged reply"}
    returned = nines.after_discord_reply(
        reply,
        started_at=20.0,
        finished_at=20.2,
    )

    assert returned is reply
    assert reply == {"id": "900000000000000001", "content": "unchanged reply"}


def test_r3_writes_health_and_announces_version_on_start(tmp_path):
    """R3."""
    result = _run_agent(tmp_path, "--once", "--dry-run")

    assert result.returncode == 0, result.stderr
    health_path = tmp_path / "logs" / "health.json"
    assert health_path.is_file()
    health = json.loads(health_path.read_text(encoding="utf-8"))
    assert "ts" in health
    assert "NineS v1.1.0 up" in (result.stdout + result.stderr)


def test_r5_metrics_are_json_lines_with_a_measurable_numeric_duration(tmp_path, monkeypatch):
    """R5."""
    monkeypatch.chdir(tmp_path)

    nines.after_discord_reply(started_at=100.0, finished_at=103.75)

    line = (tmp_path / "logs" / "metrics.jsonl").read_text(encoding="utf-8").strip()
    metric = json.loads(line)
    assert set(("ts", "metric", "seconds")).issubset(metric)
    assert metric["metric"] == "reply_seconds"
    assert isinstance(metric["seconds"], (int, float))
    assert metric["seconds"] == 3.75


def test_r_safe_3_dry_run_reports_actions_without_performing_them(tmp_path):
    """R-SAFE-3."""
    result = _run_agent(tmp_path, "--once", "--dry-run")

    assert result.returncode == 0, result.stderr
    output = (result.stdout + result.stderr).lower()
    assert "dry" in output
    assert "discord" in output
    assert not (tmp_path / "logs" / "metrics.jsonl").exists()


def test_r_safe_3_dry_run_environment_variable_has_the_same_effect(tmp_path):
    """R-SAFE-3."""
    result = _run_agent(tmp_path, "--once", env={"DRY_RUN": "1"})

    assert result.returncode == 0, result.stderr
    output = (result.stdout + result.stderr).lower()
    assert "dry" in output
    assert not (tmp_path / "logs" / "metrics.jsonl").exists()


def test_r_safe_4_stops_when_the_per_run_action_limit_is_reached(tmp_path):
    """R-SAFE-4."""
    events = "\n".join(
        json.dumps({"type": "discord_reply", "content": f"reply {number}"})
        for number in range(3)
    )
    result = _run_agent(
        tmp_path,
        "--once",
        "--max-actions",
        "1",
        "--dry-run",
        stdin=events,
    )

    assert result.returncode == 0, result.stderr
    output = (result.stdout + result.stderr).lower()
    assert "limit" in output
    assert output.count("discord") <= 2
