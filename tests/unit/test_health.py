"""Unit tests for the health heartbeat and the CLI start message."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from nines import health

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_default_interval_is_sixty_seconds():
    assert health.DEFAULT_INTERVAL == 60.0


def test_write_health_contains_ts_and_version(tmp_path):
    path = Path(health.write_health(tmp_path, "1.1.0"))
    assert path.is_file()
    assert path.name == "health.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data["ts"], (int, float))
    assert math.isfinite(data["ts"])
    assert "1.1.0" in path.read_text(encoding="utf-8")


def test_write_health_overwrites(tmp_path):
    first = Path(health.write_health(tmp_path, "1.1.0"))
    second = Path(health.write_health(tmp_path, "1.1.0"))
    assert first == second
    json.loads(second.read_text(encoding="utf-8"))


def test_heartbeat_thread_writes_and_stops(tmp_path):
    stop = threading.Event()
    thread = health.start_heartbeat(tmp_path, "1.1.0", interval=60.0, stop_event=stop)
    try:
        assert thread.daemon
        deadline = time.monotonic() + 5
        found = list(tmp_path.rglob("health.json"))
        while not found and time.monotonic() < deadline:
            time.sleep(0.02)
            found = list(tmp_path.rglob("health.json"))
        assert found, "heartbeat did not write health.json"
    finally:
        stop.set()
        thread.join(timeout=2)


def test_cli_announces_version_and_writes_health(tmp_path):
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"DISCORD_TOKEN", "DISCORD_BOT_TOKEN", "API_KEY", "OPENAI_API_KEY"}
    }
    env["TRIUMVIRATE_SANDBOX"] = "1"
    env["PYTHONPATH"] = os.pathsep.join([str(PROJECT_ROOT), *(p for p in sys.path if p)])
    result = subprocess.run(
        [sys.executable, "-m", "nines", "--once", "--dry-run"],
        cwd=tmp_path,
        input="",
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert "NineS v1.1.0 up" in result.stdout + result.stderr
    data = json.loads((tmp_path / "logs" / "health.json").read_text(encoding="utf-8"))
    assert "ts" in data
