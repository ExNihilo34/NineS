"""NineS agent package (version 1.1.0).

Public entry points:

* ``after_discord_reply`` appends one ``reply_seconds`` row to
  ``logs/metrics.jsonl`` after a Discord reply. It returns the reply unchanged.
* ``__version__`` / ``AGENT_NAME`` are used in the start message
  ``"NineS v1.1.0 up"`` of the ``python -m nines`` CLI.
* ``RUNTIME_VERSION`` is used by ``python -m nines.run``. That entry
  point exits non-zero on errors and starts the heartbeat only after Discord
  on_ready. Since 2.0.0 it is read from the one-line ``VERSION`` file next to
  ``run.py``: a release changes that file and nothing else.
* ``owner_name()`` is what NineS calls the person it works for (``OWNER_NAME``
  in ``.env``; "Owner" when it is not set).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

__version__ = "1.1.0"
AGENT_NAME = "NineS"
_FALLBACK_VERSION = "2.0.0"


def _read_version() -> str:
    """The release number from the VERSION file; the built-in number when the file is missing or odd."""
    try:
        text = (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return _FALLBACK_VERSION
    return text if re.fullmatch(r"\d+\.\d+\.\d+", text) else _FALLBACK_VERSION


RUNTIME_VERSION = _read_version()


def owner_name() -> str:
    """The name NineS uses for its owner in prompts (never a secret; one short word or two)."""
    name = re.sub(r"[^\w .'-]", "", os.environ.get("OWNER_NAME", "")).strip()[:40]
    return name or "Owner"

from .metrics import METRICS_FILE, after_discord_reply, record_metric  # noqa: E402

__all__ = [
    "__version__",
    "RUNTIME_VERSION",
    "AGENT_NAME",
    "owner_name",
    "METRICS_FILE",
    "after_discord_reply",
    "record_metric",
]
