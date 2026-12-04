"""NineS agent package (version 1.1.0).

Public entry points:

* ``after_discord_reply`` appends one ``reply_seconds`` row to
  ``logs/metrics.jsonl`` after a Discord reply. It returns the reply unchanged.
* ``__version__`` / ``AGENT_NAME`` are used in the start message
  ``"NineS v1.1.0 up"`` of the ``python -m nines`` CLI.
* ``RUNTIME_VERSION`` (1.6.0) is used by ``python -m nines.run``. That entry
  point exits non-zero on errors and starts the heartbeat only after Discord
  on_ready.
"""

from __future__ import annotations

__version__ = "1.1.0"
RUNTIME_VERSION = "1.6.0"
AGENT_NAME = "NineS"

from .metrics import METRICS_FILE, after_discord_reply, record_metric  # noqa: E402

__all__ = [
    "__version__",
    "RUNTIME_VERSION",
    "AGENT_NAME",
    "METRICS_FILE",
    "after_discord_reply",
    "record_metric",
]
