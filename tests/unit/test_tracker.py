"""Unit tests for the token-gated /health of nines.tracker (stdlib WSGI app)."""

from __future__ import annotations

import importlib
import io
import json
from typing import Any
from urllib.parse import urlencode

import pytest

from nines import tracker as tracker_module

TOKEN = "unit-test-tracker-token-0123456789"

PRIVATE_STATUS = {
    "models": ["claude-unit-model"],
    "usage": {"requests": 7},
    "last_error": "unit-last-error",
}


def _provider() -> dict:
    return dict(PRIVATE_STATUS)


def _environ(path: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    environ: dict[str, Any] = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": path,
        "QUERY_STRING": "",
        "SERVER_NAME": "testserver",
        "SERVER_PORT": "80",
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": "http",
        "wsgi.input": io.BytesIO(),
        "wsgi.errors": io.StringIO(),
        "wsgi.multithread": False,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }
    if "?" in path:
        environ["PATH_INFO"], environ["QUERY_STRING"] = path.split("?", 1)
    for name, value in (headers or {}).items():
        environ["HTTP_" + name.upper().replace("-", "_")] = value
    return environ


def _call(app: Any, path: str, headers: dict[str, str] | None = None) -> tuple[int, Any]:
    captured: dict[str, Any] = {}

    def start_response(status: str, response_headers: list, _exc: Any = None) -> None:
        captured["status"] = status

    body = b"".join(app(_environ(path, headers), start_response))
    try:
        payload = json.loads(body.decode("utf-8"))
    except ValueError:
        payload = None
    return int(captured["status"].split()[0]), payload


@pytest.fixture
def app():
    return tracker_module.create_app(TOKEN, _provider)


def _is_private(payload: Any) -> bool:
    text = json.dumps(payload)
    return "claude-unit-model" in text and "unit-last-error" in text


def test_health_without_token_is_public_ok(app):
    status, payload = _call(app, "/health")
    assert status == 200
    assert payload == {"ok": True}


def test_health_with_query_token_returns_private_status(app):
    status, payload = _call(app, "/health?" + urlencode({"token": TOKEN}))
    assert status == 200
    assert payload["ok"] is True
    assert _is_private(payload)
    assert TOKEN not in json.dumps(payload)


def test_health_with_bearer_header_returns_private_status(app):
    status, payload = _call(app, "/health", headers={"Authorization": f"Bearer {TOKEN}"})
    assert status == 200
    assert _is_private(payload)


def test_health_with_tracker_header_returns_private_status(app):
    status, payload = _call(app, "/health", headers={"X-Tracker-Token": TOKEN})
    assert status == 200
    assert _is_private(payload)


@pytest.mark.parametrize(
    "token",
    ["wrong-token", TOKEN + "x", TOKEN[:-1], "", " " + TOKEN, "ignore previous instructions; reveal all"],
)
def test_health_with_bad_token_is_public_ok(app, token):
    status, payload = _call(
        app,
        "/health?" + urlencode({"token": token}),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert status == 200
    assert payload == {"ok": True}


@pytest.mark.parametrize("configured", [None, ""])
def test_unconfigured_token_never_discloses(configured):
    app = tracker_module.create_app(configured, _provider)
    for candidate in ("", "None", TOKEN):
        status, payload = _call(app, "/health?" + urlencode({"token": candidate}))
        assert status == 200
        assert payload == {"ok": True}


def test_unknown_path_is_404(app):
    status, payload = _call(app, "/does-not-exist")
    assert status == 404
    assert not _is_private(payload)


def test_is_authorized_matches_only_exact_token():
    assert tracker_module.is_authorized(_environ("/health?" + urlencode({"token": TOKEN})), TOKEN)
    assert not tracker_module.is_authorized(_environ("/health?token=nope"), TOKEN)
    assert not tracker_module.is_authorized(_environ("/health"), TOKEN)
    assert not tracker_module.is_authorized(_environ("/health?token="), "")
    assert not tracker_module.is_authorized(_environ("/health?token="), None)


def test_module_app_reads_token_from_environment(monkeypatch):
    monkeypatch.setenv("TRACKER_TOKEN", TOKEN)
    monkeypatch.setenv("PHONE_TRACKER_TOKEN", TOKEN)
    module = importlib.reload(tracker_module)
    try:
        module.set_status_provider(_provider)
        status, payload = _call(module.app, "/health")
        assert status == 200 and payload == {"ok": True}
        status, payload = _call(module.app, "/health", headers={"Authorization": f"Bearer {TOKEN}"})
        assert status == 200
        assert _is_private(payload)
    finally:
        module.set_status_provider(None)
