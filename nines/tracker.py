"""Tracker /health endpoint for NineS (plain WSGI, standard library only).

``GET /health`` answers exactly ``{"ok": true}`` to everyone. The private
fields ``models``, ``usage`` and ``last_error`` are added only when the request
carries the same token the phone tracker uses; they are always present for an
authorized caller (empty list / empty dict / null until a status provider is
registered). The token can be sent in any of these ways:

* ``Authorization: Bearer <token>``
* ``X-Tracker-Token: <token>``
* ``?token=<token>``

The token is read from ``TRACKER_TOKEN`` or ``PHONE_TRACKER_TOKEN`` when this
module is imported. Comparison uses :func:`hmac.compare_digest`. If no token is
configured, private status is never disclosed. Query text and headers are
untrusted data: they are only compared, never interpreted.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
from typing import Any, Callable, Iterable
from urllib.parse import parse_qs

logger = logging.getLogger("nines.tracker")

TOKEN_ENV_NAMES = ("TRACKER_TOKEN", "PHONE_TRACKER_TOKEN")
MAX_TOKEN_CHARS = 512
MAX_QUERY_FIELDS = 50

StatusProvider = Callable[[], dict]


def _token_from_env() -> str | None:
    for name in TOKEN_ENV_NAMES:
        value = os.environ.get(name)
        if value is not None and value.strip():
            return value.strip()
    return None


_TOKEN: str | None = _token_from_env()
_ENV_TOKEN = object()
_status_provider: StatusProvider | None = None


def set_status_provider(fn: StatusProvider | None) -> None:
    """Register the function whose dict is shown to authorized /health callers."""
    global _status_provider
    if fn is not None and not callable(fn):
        raise TypeError("status provider must be callable or None")
    _status_provider = fn


def _token_candidates(environ: dict) -> list[str]:
    candidates: list[str] = []

    # Values are compared exactly as sent (no stripping), so a token with extra
    # whitespace around it is a different, wrong token.
    auth = environ.get("HTTP_AUTHORIZATION")
    if isinstance(auth, str):
        scheme, sep, value = auth.partition(" ")
        if sep and scheme.lower() == "bearer" and value:
            candidates.append(value)

    header = environ.get("HTTP_X_TRACKER_TOKEN")
    if isinstance(header, str) and header:
        candidates.append(header)

    query = environ.get("QUERY_STRING") or ""
    if isinstance(query, str) and query:
        try:
            params = parse_qs(query, keep_blank_values=False, max_num_fields=MAX_QUERY_FIELDS)
        except ValueError:
            params = {}
        candidates.extend(value for value in params.get("token", []) if value)

    return candidates


def is_authorized(environ: dict, token: str | None) -> bool:
    """True only when the request carries exactly the configured tracker token."""
    if token is None or not token:
        return False
    expected = token.encode("utf-8")
    matched = False
    for candidate in _token_candidates(environ):
        if len(candidate) > MAX_TOKEN_CHARS:
            continue
        # Check every candidate (no early exit) so timing reveals nothing.
        if hmac.compare_digest(candidate.encode("utf-8"), expected):
            matched = True
    return matched


def _private_defaults() -> dict[str, Any]:
    """The private fields an authorized caller always gets, with safe empty values."""
    return {"models": [], "usage": {}, "last_error": None}


def _private_status(provider: StatusProvider | None) -> dict[str, Any]:
    """Private /health fields: ``models``, ``usage`` and ``last_error`` are always present.

    The provider's dict is merged over the defaults (its keys win), so a deployment
    without a registered provider still answers an authorized caller with the full
    private schema instead of the public one.
    """
    status: dict[str, Any] = _private_defaults()
    if provider is None:
        return status
    try:
        extra = provider()
    except Exception as exc:  # a status problem must never break /health
        logger.warning("Tracker status provider failed: %s", type(exc).__name__)
        status["status_error"] = "status unavailable"
        return status
    if not isinstance(extra, dict):
        logger.warning("Tracker status provider returned %s, expected dict", type(extra).__name__)
        return status
    status.update(extra)
    return status


def _respond(
    start_response: Callable,
    status: str,
    payload: dict[str, Any],
    *,
    head: bool = False,
    extra_headers: list[tuple[str, str]] | None = None,
) -> Iterable[bytes]:
    body = json.dumps(payload, default=str).encode("utf-8")
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    start_response(status, headers)
    return [b""] if head else [body]


def create_app(token: str | None | object, status_provider: StatusProvider | None = None) -> Callable:
    """Build the WSGI tracker app with an explicit token and status provider.

    The module-level app uses ``_ENV_TOKEN`` so deployment configuration set
    after module import is honored. Passing ``None`` explicitly remains an
    unconfigured app and never grants private access.
    """

    def application(environ: dict, start_response: Callable) -> Iterable[bytes]:
        method = str(environ.get("REQUEST_METHOD") or "GET").upper()
        path = str(environ.get("PATH_INFO") or "/")

        if path.rstrip("/") != "/health":
            return _respond(start_response, "404 Not Found", {"ok": False, "error": "not found"})
        if method not in ("GET", "HEAD"):
            return _respond(
                start_response,
                "405 Method Not Allowed",
                {"ok": False, "error": "method not allowed"},
                extra_headers=[("Allow", "GET, HEAD")],
            )

        configured_token = _token_from_env() if token is _ENV_TOKEN else token
        payload: dict[str, Any] = {"ok": True}
        if is_authorized(environ, configured_token if isinstance(configured_token, str) else None):
            payload.update(_private_status(status_provider))
            payload["ok"] = True  # a provider can never flip the public flag
        return _respond(start_response, "200 OK", payload, head=method == "HEAD")

    return application


def _module_status() -> dict:
    provider = _status_provider
    if provider is None:
        return {}
    return provider()


app = create_app(_ENV_TOKEN, _module_status)

__all__ = ["app", "create_app", "is_authorized", "set_status_provider"]
