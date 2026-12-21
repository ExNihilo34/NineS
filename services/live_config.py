"""Settings and keywords you can change from Discord while NineS runs.

Saved as JSON in data/ so they survive restarts. Everything here takes effect
immediately: the rest of NineS reads these values on every request.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("nines.live_config")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SETTINGS_FILE = DATA_DIR / "settings.json"
KEYWORDS_FILE = DATA_DIR / "custom_keywords.json"
RULES_FILE = DATA_DIR / "self_rules.json"
STATE_FILE = DATA_DIR / "updates_state.json"

_lock = threading.Lock()


def _read(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as exc:
        logger.error("Couldn't read %s (%s); using defaults", path.name, exc)
        return {}


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Setting:
    key: str
    label: str
    kind: str  # "miles", "int", "minutes", "model", "bool"
    help: str
    lo: float = 0
    hi: float = 0


MODEL_CHOICES = {
    "haiku": "claude-haiku-5-5",
    "sonnet": "claude-sonnet-5-5",
    "opus": "claude-opus-5-5",
}

SETTINGS: dict[str, Setting] = {s.key: s for s in (
    Setting("search_radius_miles", "Search radius", "miles",
            "How far away nearby places can be", 0.1, 5),
    Setting("result_count", "Results per search", "int",
            "How many places NineS looks at per search", 3, 10),
    Setting("briefing_distance_miles", "Briefing distance", "miles",
            "Distance that triggers a briefing within one neighborhood (a new neighborhood always does)", 0.1, 3),
    Setting("briefing_dwell_minutes", "Stop time before briefing", "minutes",
            "How long you must stay put (while tracking) before a briefing", 1, 120),
    Setting("briefing_cooldown_minutes", "Time between briefings", "minutes",
            "Minimum gap between automatic briefings", 5, 360),
    Setting("briefing_repeat_hours", "Hours before re-briefing a neighborhood", "int",
            "A neighborhood gets one full report; after this many hours it can get another", 1, 720),
    Setting("chat_model", "Chat model", "model",
            "Model for everyday replies (haiku, sonnet, opus)"),
    Setting("long_model", "Long write-up model", "model",
            "Model for /prep, recaps, journal stories, strategy (haiku, sonnet, opus)"),
    Setting("event_web_search", "Web search for events", "bool",
            "Search the web automatically for 'tonight', events, lineups (on/off)"),
    Setting("self_tuning", "Self-tuning rules", "bool",
            "Let NineS add rules to its own instructions from your feedback (on/off)"),
    Setting("proactive_updates", "Proactive updates", "bool",
            "Morning briefs and evening journal digests when you're away from home (on/off)"),
    Setting("auto_proposals", "Weekly code proposals", "bool",
            "Draft a code-change proposal each week when NineS saw errors (on/off)"),
    # 1.6.0
    Setting("trip_reminders", "Trip countdown heads-ups", "bool",
            "A short heads-up 14, 7 and 1 days before a saved trip starts (on/off)"),
    Setting("place_lookup", "Questions about other places", "bool",
            "Look up places away from where you are when you ask about them (on/off)"),
    # 2.3.0
    Setting("phone_quiet_hours", "Quiet-phone heads-up", "hours",
            "Tell me when my phone has sent no location for this many hours (0 = never)", 0, 720),
)}

# 2.3.0: how /settings view groups the settings (a key not listed here shows under "Other").
SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("🔎 Searches", ("search_radius_miles", "result_count", "event_web_search", "place_lookup")),
    ("📍 Briefings", ("briefing_distance_miles", "briefing_dwell_minutes", "briefing_cooldown_minutes",
                     "briefing_repeat_hours")),
    ("🗓️ Notes I send by myself", ("proactive_updates", "trip_reminders", "phone_quiet_hours", "auto_proposals")),
    ("🧠 Thinking", ("chat_model", "long_model", "self_tuning")),
)
PHONE_QUIET_HOURS_DEFAULT = 48


def sections() -> list[tuple[str, list[str]]]:
    """Every setting exactly once, in display order."""
    out, seen = [], set()
    for title, keys in SECTIONS:
        keys = [k for k in keys if k in SETTINGS]
        seen.update(keys)
        if keys:
            out.append((title, keys))
    rest = [k for k in SETTINGS if k not in seen]
    if rest:
        out.append(("Other", rest))
    return out

# Listeners called when a setting changes (e.g. to swap the Claude model live).
_listeners: list[Callable[[str, Any], None]] = []


def on_change(fn: Callable[[str, Any], None]) -> None:
    _listeners.append(fn)


def get_setting(key: str, default: Any = None) -> Any:
    """The value you set from Discord, or `default` if you never set it."""
    with _lock:
        return _read(SETTINGS_FILE).get(key, default)


def all_settings() -> dict[str, Any]:
    with _lock:
        return _read(SETTINGS_FILE)


def parse_value(key: str, raw: str) -> Any:
    """Validate a value typed in Discord. Raises ValueError with a friendly message."""
    s = SETTINGS.get(key)
    if s is None:
        raise ValueError(f"Unknown setting `{key}`.")
    raw = raw.strip().lower()
    if s.kind == "bool":
        if raw in ("on", "true", "yes", "1", "enable", "enabled"):
            return True
        if raw in ("off", "false", "no", "0", "disable", "disabled"):
            return False
        raise ValueError("Use `on` or `off`.")
    if s.kind == "model":
        if raw in MODEL_CHOICES:
            return MODEL_CHOICES[raw]
        if raw.startswith("claude-"):
            return raw
        raise ValueError("Use `haiku`, `sonnet` or `opus` (or a full Claude model ID).")
    try:
        num = float(raw.replace("min", "").replace("mi", "").replace("hours", "").replace("h", "").strip()
                    if raw != "off" or s.kind != "hours" else 0)
    except ValueError:
        raise ValueError(f"`{raw}` isn't a number.") from None
    if not (s.lo <= num <= s.hi):
        unit = {"miles": " mi", "minutes": " min", "hours": " h"}.get(s.kind, "")
        raise ValueError(f"{s.label} must be between {s.lo:g}{unit} and {s.hi:g}{unit}.")
    return int(round(num)) if s.kind in ("int", "minutes", "hours") else round(num, 2)


def set_setting(key: str, value: Any) -> None:
    with _lock:
        data = _read(SETTINGS_FILE)
        data[key] = value
        _write(SETTINGS_FILE, data)
    logger.info("Setting changed from Discord: %s = %r", key, value)
    for fn in _listeners:
        try:
            fn(key, value)
        except Exception:
            logger.exception("Setting listener failed for %s", key)


def reset_setting(key: str | None = None) -> None:
    with _lock:
        data = _read(SETTINGS_FILE)
        if key is None:
            data = {}
        else:
            data.pop(key, None)
        _write(SETTINGS_FILE, data)
    logger.info("Setting reset from Discord: %s", key or "ALL")
    for fn in _listeners:
        try:
            fn(key or "*", None)
        except Exception:
            logger.exception("Setting listener failed for reset")


def describe(key: str, value: Any) -> str:
    s = SETTINGS[key]
    if value is None:
        return "default"
    if s.kind == "bool":
        return "on" if value else "off"
    if s.kind == "miles":
        return f"{value:g} mi"
    if s.kind == "minutes":
        return f"{value:g} min"
    if s.kind == "hours":
        return f"after {value:g} h" if value else "off"
    if s.kind == "model":
        short = {v: k for k, v in MODEL_CHOICES.items()}.get(value)
        return f"{short} ({value})" if short else str(value)
    return str(value)


# ----------------------------------------------------------------------------
# Custom keywords
# ----------------------------------------------------------------------------
_kw_cache: tuple[float, dict[str, Any]] | None = None


def load_keywords() -> dict[str, Any]:
    """{"added": {"boba": "cafe", "karaoke": "custom:karaoke"}, "removed": ["house"]}"""
    global _kw_cache
    try:
        mtime = KEYWORDS_FILE.stat().st_mtime
    except FileNotFoundError:
        mtime = 0.0
    if _kw_cache is None or _kw_cache[0] != mtime:
        with _lock:
            data = _read(KEYWORDS_FILE)
        for k in ("removed", "learned", "blocked"):
            data.setdefault(k, [])
        data.setdefault("added", {})
        _kw_cache = (mtime, data)
    d = _kw_cache[1]
    # added: every custom word -> category; learned: the ones NineS taught itself;
    # blocked: words you removed after NineS learned them (it won't relearn those).
    return {
        "added": dict(d["added"]),
        "removed": list(d["removed"]),
        "learned": list(d["learned"]),
        "blocked": list(d["blocked"]),
    }


MAX_LEARNED_KEYWORDS = 25


def save_keywords(data: dict[str, Any]) -> None:
    global _kw_cache
    with _lock:
        _write(KEYWORDS_FILE, data)
    _kw_cache = None
    logger.info("Custom keywords changed from Discord: %s", data)


# ----------------------------------------------------------------------------
# Self-tuning rules: lines NineS adds to its own instructions after reflecting
# on your reactions and conversations. You can remove any with /rules.
# ----------------------------------------------------------------------------
MAX_SELF_RULES = 12
MAX_RULE_CHARS = 220


def load_rules() -> dict[str, Any]:
    """{"rules": [{"id": "r3", "text": ..., "reason": ..., "created_at": ts}],
        "rejected": ["rule texts you removed; never relearned"], "next_id": 4}"""
    with _lock:
        data = _read(RULES_FILE)
    data.setdefault("rules", [])
    data.setdefault("rejected", [])
    data.setdefault("next_id", 1)
    return data


def save_rules(data: dict[str, Any]) -> None:
    with _lock:
        _write(RULES_FILE, data)


def add_rule(text: str, reason: str = "", source: str = "reflection") -> dict[str, Any] | None:
    """Append one rule (oldest is dropped past MAX_SELF_RULES). Returns the stored rule."""
    text = " ".join(text.split())[:MAX_RULE_CHARS]
    if not text:
        return None
    data = load_rules()
    rule = {
        "id": f"r{data['next_id']}", "text": text, "reason": reason[:200],
        "source": source, "created_at": time.time(),
    }
    data["next_id"] += 1
    data["rules"].append(rule)
    data["rules"] = data["rules"][-MAX_SELF_RULES:]
    save_rules(data)
    logger.info("Self-tuning rule added %s: %s", rule["id"], text)
    return rule


def remove_rule(rule_id: str) -> dict[str, Any] | None:
    """Delete a rule and remember its text so a later reflection can't relearn it."""
    data = load_rules()
    keep = [r for r in data["rules"] if r["id"] != rule_id.strip().lower()]
    if len(keep) == len(data["rules"]):
        return None
    gone = next(r for r in data["rules"] if r["id"] == rule_id.strip().lower())
    data["rules"] = keep
    data["rejected"] = (data["rejected"] + [gone["text"]])[-50:]
    save_rules(data)
    logger.info("Self-tuning rule removed %s", rule_id)
    return gone


def reset_rules(forget_rejected: bool = False) -> None:
    data = load_rules()
    data["rules"] = []
    if forget_rejected:
        data["rejected"] = []
    save_rules(data)
    logger.info("Self-tuning rules reset (forget_rejected=%s)", forget_rejected)


def rules_prompt_block() -> str:
    """The rules as a system-prompt section (empty string if there are none)."""
    rules = load_rules()["rules"]
    if not rules:
        return ""
    return (
        "\n### Rules NineS Learned From This Traveler (self-tuned; follow them):\n"
        + "\n".join(f"- ({r['id']}) {r['text']}" for r in rules)
        + "\n"
    )


# ----------------------------------------------------------------------------
# Scheduler state (when the last morning brief / digest / review went out)
# ----------------------------------------------------------------------------
def load_state() -> dict[str, Any]:
    with _lock:
        return _read(STATE_FILE)


def save_state(data: dict[str, Any]) -> None:
    with _lock:
        _write(STATE_FILE, data)
