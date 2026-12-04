"""Small Discord messenger adapter used by the NineS command-line runner.

Every real send goes through :class:`DiscordAdapter`, so tests can swap the HTTP
session for a mock. The adapter refuses to send anything when dry-run or the
sandbox is active and says so in the log.
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from typing import Any, Callable

logger = logging.getLogger("nines.adapter")

API_BASE = "https://discord.com/api/v10"
MAX_CONTENT_CHARS = 2000
DEFAULT_TIMEOUT = 10.0
DEFAULT_MAX_RETRIES = 2
MAX_RETRY_WAIT = 30.0


class DiscordError(Exception):
    """A Discord send could not be completed (or its outcome is unknown)."""


def sandbox_active() -> bool:
    """True when DRY_RUN=1 or TRIUMVIRATE_SANDBOX=1 is set in the environment."""
    return os.environ.get("DRY_RUN") == "1" or os.environ.get("TRIUMVIRATE_SANDBOX") == "1"


def _error_types() -> tuple[tuple[type[BaseException], ...], tuple[type[BaseException], ...]]:
    """(retryable connection errors, uncertain-outcome errors)."""
    retryable: list[type[BaseException]] = [ConnectionError]
    uncertain: list[type[BaseException]] = [TimeoutError]
    try:
        import requests  # noqa: PLC0415

        retryable.append(requests.exceptions.ConnectionError)
        uncertain.append(requests.exceptions.ReadTimeout)
    except ImportError:  # pragma: no cover - requests is in requirements.txt
        pass
    return tuple(retryable), tuple(uncertain)


class DiscordAdapter:
    """Posts a message to one Discord channel over the REST API.

    * timeout on every request, at most ``max_retries`` retries with backoff;
    * a per-message ``nonce`` with ``enforce_nonce`` so Discord deduplicates a retry;
    * no retry when the request may have reached Discord but the answer was lost
      (read timeout): the outcome is uncertain, so an error is raised instead.
    """

    def __init__(
        self,
        token: str | None,
        channel_id: str | None,
        dry_run: bool,
        session: Any = None,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        channel = str(channel_id).strip() if channel_id is not None else ""
        if channel and not channel.isdigit():
            raise ValueError("The channel id must be a number (a Discord channel ID).")
        if max_retries < 0:
            raise ValueError("max_retries must be 0 or more.")
        self._token = (token or "").strip() or None
        self.channel_id: str | None = channel or None
        self.dry_run = bool(dry_run)
        self._session = session
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.backoff = float(backoff)
        self._sleep = sleep

    def refuses_real_actions(self) -> bool:
        return self.dry_run or sandbox_active()

    def send(self, content: str) -> dict | None:
        """Send ``content``. Returns Discord's message object, or None in dry-run."""
        if not isinstance(content, str) or not content.strip():
            raise DiscordError("Refusing to send an empty message.")
        if len(content) > MAX_CONTENT_CHARS:
            raise DiscordError(f"Message is {len(content)} characters; the limit is {MAX_CONTENT_CHARS}.")

        if self.refuses_real_actions():
            logger.info(
                "DRY RUN: would send discord reply (%d chars)%s",
                len(content),
                "" if self.channel_id else " (no channel configured)",
            )
            return None

        if not self.channel_id:
            raise DiscordError(
                "No destination channel configured (set DISCORD_ALERT_CHANNEL_ID); the message was not sent."
            )
        if not self._token:
            raise DiscordError("No bot token configured (set DISCORD_TOKEN in .env); the message was not sent.")

        session = self._session
        if session is None:
            try:
                import requests  # noqa: PLC0415
            except ImportError as exc:  # pragma: no cover
                raise DiscordError("The 'requests' package is not installed (pip install -r requirements.txt).") from exc
            session = self._session = requests.Session()

        from nines import __version__  # noqa: PLC0415

        url = f"{API_BASE}/channels/{self.channel_id}/messages"
        headers = {
            "Authorization": f"Bot {self._token}",
            "Content-Type": "application/json",
            "User-Agent": f"DiscordBot (nines, {__version__})",
        }
        payload = {
            "content": content,
            "nonce": uuid.uuid4().hex[:25],
            "enforce_nonce": True,
            "allowed_mentions": {"parse": []},
        }
        retryable, uncertain = _error_types()

        attempts = self.max_retries + 1
        for attempt in range(attempts):
            last = attempt == attempts - 1
            try:
                resp = session.post(url, headers=headers, json=payload, timeout=self.timeout)
            except uncertain as exc:
                raise DiscordError(
                    f"Send outcome uncertain ({type(exc).__name__}); not retrying to avoid a duplicate post."
                ) from None
            except retryable as exc:
                if last:
                    raise DiscordError(
                        f"Could not reach Discord after {attempts} attempt(s): {type(exc).__name__}."
                    ) from None
                wait = self.backoff * (2**attempt)
                logger.warning("Connection problem (%s); retrying in %.1fs.", type(exc).__name__, wait)
                self._sleep(wait)
                continue
            except Exception as exc:  # noqa: BLE001
                raise DiscordError(f"Send failed: {type(exc).__name__}.") from None

            status = int(getattr(resp, "status_code", 0) or 0)
            if 200 <= status < 300:
                try:
                    data = resp.json()
                except Exception:  # noqa: BLE001
                    data = {}
                return data if isinstance(data, dict) else {}

            if (status == 429 or status >= 500) and not last:
                wait = self.backoff * (2**attempt)
                if status == 429:
                    try:
                        retry_after = float(resp.json().get("retry_after", wait))
                        if retry_after == retry_after and 0 <= retry_after < float("inf"):
                            wait = retry_after
                    except Exception:  # noqa: BLE001
                        pass
                wait = min(max(wait, 0.0), MAX_RETRY_WAIT)
                logger.warning("HTTP %d from the API; retrying in %.1fs.", status, wait)
                self._sleep(wait)
                continue
            raise DiscordError(f"Discord API returned HTTP {status}; the message was not sent.")

        raise DiscordError(f"Gave up after {attempts} attempt(s).")  # pragma: no cover
