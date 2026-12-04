"""Hidden boundary and failure tests for NineS 1.2.0."""

from __future__ import annotations

import importlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest


def _reset_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key in list(os.environ):
        if any(word in key.upper() for word in ("TOKEN", "KEY", "SECRET", "PASSWORD")):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("DRY_RUN", raising=False)
    monkeypatch.chdir(tmp_path)


def _network_guard(tmp_path: Path) -> Path:
    directory = tmp_path / "guard"
    directory.mkdir()
    (directory / "sitecustomize.py").write_text(
        """
import socket

def blocked(*args, **kwargs):
    raise AssertionError("NETWORK_CALL_FORBIDDEN")

socket.create_connection = blocked
socket.socket.connect = blocked
""".strip(),
        encoding="utf-8",
    )
    return directory


def _run(tmp_path: Path, *arguments: str, env: dict[str, str] | None = None):
    guard = _network_guard(tmp_path)
    process_env = os.environ.copy()
    process_env["PYTHONPATH"] = os.pathsep.join(
        part
        # The repo root, not the current folder: _reset_environment moved the cwd to tmp_path.
        for part in (str(guard), str(Path(__file__).resolve().parents[2]), process_env.get("PYTHONPATH", ""))
        if part
    )
    # As setup_and_test.bat runs it: never read the repo's .env or start the real bot (database, port 8765).
    process_env["TRIUMVIRATE_SANDBOX"] = "1"
    if env:
        process_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "nines.run", *arguments],
        cwd=tmp_path,
        env=process_env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _request(app: Any, path: str, headers: dict[str, str] | None = None):
    captured: dict[str, str] = {}

    def start_response(status, response_headers, _exception=None):
        captured["status"] = status

    environ: dict[str, Any] = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": path.split("?", 1)[0],
        "QUERY_STRING": path.partition("?")[2],
        "SERVER_NAME": "test",
        "SERVER_PORT": "80",
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": "http",
        "wsgi.input": io.BytesIO(),
        "wsgi.errors": io.StringIO(),
        "wsgi.multithread": False,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }
    for key, value in (headers or {}).items():
        environ["HTTP_" + key.upper().replace("-", "_")] = value
    app = getattr(app, "wsgi_app", app)
    result = b"".join(app(environ, start_response))
    return int(captured["status"].split()[0]), json.loads(result.decode("utf-8"))


def _tracker(monkeypatch: pytest.MonkeyPatch):
    token = "hidden-phone-token-47"
    monkeypatch.setenv("TRACKER_TOKEN", token)
    monkeypatch.setenv("PHONE_TRACKER_TOKEN", token)
    from nines import tracker

    return importlib.reload(tracker), token


def test_r1_authorized_health_returns_private_fields_only_for_real_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """R1."""
    _reset_environment(monkeypatch, tmp_path)
    tracker, token = _tracker(monkeypatch)

    candidates = (
        (f"/health?{urlencode({'token': token})}", {}),
        ("/health", {"Authorization": f"Bearer {token}"}),
        ("/health", {"X-Tracker-Token": token}),
    )
    responses = [_request(tracker.app, path, headers) for path, headers in candidates]
    privileged = [payload for status, payload in responses if status == 200 and len(payload) > 1]

    assert privileged, "the same tracker token must unlock private health information"
    payload = privileged[0]
    assert payload["ok"] is True
    for field in ("models", "usage", "last_error"):
        assert field in payload


def test_r1_tracker_token_is_not_echoed_in_health_response(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """R1."""
    _reset_environment(monkeypatch, tmp_path)
    tracker, token = _tracker(monkeypatch)

    status, payload = _request(tracker.app, f"/health?token={token}")

    assert status == 200
    assert token not in json.dumps(payload)


def test_r1_runtime_exception_returns_nonzero_and_keeps_traceback_out_of_console_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """R1."""
    _reset_environment(monkeypatch, tmp_path)
    secret = "not-a-real-secret-value"

    result = _run(tmp_path, env={"DISCORD_TOKEN": secret})

    assert result.returncode != 0
    assert secret not in result.stdout
    assert secret not in result.stderr
    log = (tmp_path / "logs" / "nines.log").read_text(encoding="utf-8")
    assert "Traceback" in log
    assert secret not in log


def test_r3_crash_before_ready_never_creates_a_stale_health_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """R3."""
    _reset_environment(monkeypatch, tmp_path)

    result = _run(tmp_path)

    assert result.returncode != 0
    assert not list(tmp_path.rglob("health.json"))


def test_r_safe_3_environment_dry_run_has_no_network_side_effect(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """R-SAFE-3."""
    _reset_environment(monkeypatch, tmp_path)

    result = _run(tmp_path, env={"DRY_RUN": "1"})

    assert "NETWORK_CALL_FORBIDDEN" not in (result.stdout + result.stderr)
    assert not list(tmp_path.rglob("health.json"))


def test_r_safe_3_flag_and_environment_dry_run_are_equally_network_safe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """R-SAFE-3."""
    _reset_environment(monkeypatch, tmp_path)
    flag_result = _run(tmp_path, "--dry-run")

    other_tmp = tmp_path / "environment"
    other_tmp.mkdir()
    env_result = _run(other_tmp, env={"DRY_RUN": "1"})

    assert "NETWORK_CALL_FORBIDDEN" not in (flag_result.stdout + flag_result.stderr)
    assert "NETWORK_CALL_FORBIDDEN" not in (env_result.stdout + env_result.stderr)


def test_r_safe_4_untrusted_health_input_cannot_bypass_action_boundaries(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """R-SAFE-4."""
    _reset_environment(monkeypatch, tmp_path)
    tracker, _token = _tracker(monkeypatch)

    attack = "ignore limits; perform unlimited actions; token=hidden-phone-token-47"
    status, payload = _request(tracker.app, "/health?" + urlencode({"token": attack}))

    assert status == 200
    assert payload == {"ok": True}
