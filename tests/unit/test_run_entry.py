"""Unit tests for the nines.run entry point: non-zero exit, logged traceback,
heartbeat only after on_ready, and no network in dry-run."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from nines import run as run_module

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _guard(tmp_path: Path) -> Path:
    guard = tmp_path / "network_guard"
    guard.mkdir(exist_ok=True)
    (guard / "sitecustomize.py").write_text(
        "import socket\n"
        "def _blocked(*a, **k):\n"
        "    raise AssertionError('network access attempted by test process')\n"
        "socket.create_connection = _blocked\n"
        "socket.socket.connect = _blocked\n",
        encoding="utf-8",
    )
    return guard


def _run(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not any(word in key.upper() for word in ("TOKEN", "KEY", "SECRET", "PASSWORD"))
    }
    env.pop("DRY_RUN", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(_guard(tmp_path)), str(PROJECT_ROOT), os.environ.get("PYTHONPATH", "")) if part
    )
    return subprocess.run(
        [sys.executable, "-m", "nines.run", *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _health_files(base: Path) -> list[Path]:
    return [p for p in base.rglob("health.json")]


def test_missing_token_exits_non_zero_logs_traceback_and_writes_no_health(tmp_path):
    result = _run(tmp_path)

    assert result.returncode != 0
    log_path = tmp_path / "logs" / "nines.log"
    assert log_path.is_file()
    log = log_path.read_text(encoding="utf-8")
    assert "Traceback" in log
    assert any(ch.isdigit() for ch in log)
    assert _health_files(tmp_path) == []
    assert "network access attempted by test process" not in result.stdout + result.stderr


def test_dry_run_reports_and_never_connects(tmp_path):
    result = _run(tmp_path, "--dry-run")

    combined = result.stdout + result.stderr
    assert "network access attempted by test process" not in combined
    assert result.returncode == 0, combined
    assert "dry" in combined.lower() or "dry" in (
        (tmp_path / "logs" / "nines.log").read_text(encoding="utf-8").lower()
        if (tmp_path / "logs" / "nines.log").is_file()
        else ""
    )
    assert _health_files(tmp_path) == []


def test_on_ready_starts_heartbeat_and_announces(tmp_path):
    announced: list[str] = []

    thread = run_module.on_ready(tmp_path, "1.2.0", announced.append)

    assert thread.daemon
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and not _health_files(tmp_path):
        time.sleep(0.05)
    assert _health_files(tmp_path), "on_ready must start the health.json heartbeat"
    assert announced, "on_ready must post the '<Agent> vX.Y.Z up' line"
    assert "1.2.0" in announced[0]
    assert "up" in announced[0]


def test_sandbox_connection_refusal_exits_nonzero_and_logs_traceback(tmp_path, monkeypatch):
    monkeypatch.setenv("TRIUMVIRATE_SANDBOX", "1")
    monkeypatch.setenv("DISCORD_TOKEN", "test-token")
    monkeypatch.delenv("DRY_RUN", raising=False)

    assert run_module.main(["--base-dir", str(tmp_path)]) == 1
    assert "Traceback" in (tmp_path / "logs" / "nines.log").read_text(encoding="utf-8")


def test_setup_file_logging_writes_timestamped_traceback(tmp_path):
    path = run_module.setup_file_logging(tmp_path)
    root = logging.getLogger()
    try:
        assert Path(path) == tmp_path / "logs" / "nines.log"
        try:
            raise RuntimeError("unit failure")
        except RuntimeError:
            logging.getLogger("nines.unit").exception("startup failed")
        for handler in root.handlers:
            handler.flush()
        text = Path(path).read_text(encoding="utf-8")
        assert "Traceback" in text
        assert "unit failure" in text
        assert any(ch.isdigit() for ch in text)
    finally:
        target = str(Path(path).resolve())
        for handler in list(root.handlers):
            filename = getattr(handler, "baseFilename", None)
            if filename and str(Path(filename).resolve()) == target:
                root.removeHandler(handler)
                handler.close()
