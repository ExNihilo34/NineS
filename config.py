from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Values copied from .env.example that mean "not configured yet".
_PLACEHOLDER_VALUES = {
    "",
    "your_discord_bot_token_here",
    "your_discord_user_id_here",
    "your_gemini_api_key_here",
    "your_anthropic_api_key_here",
    "change_me_to_a_random_secret",
    "9s-local-token",
}

MIN_TOKEN_LENGTH = 24


class ConfigError(RuntimeError):
    """Raised when .env is missing something NineS cannot safely run without."""


@dataclass(frozen=True)
class Config:
    discord_bot_token: str
    discord_default_user_id: int | None
    discord_alert_channel_id: int | None
    allowed_discord_user_ids: frozenset[int]
    gemini_api_key: str
    gemini_model: str
    google_maps_api_key: str | None
    tracker_host: str
    tracker_port: int
    public_tracker_url: str
    tracker_secret_token: str
    proactive_distance_meters: float
    proactive_cooldown_minutes: int
    dwell_minutes: int
    dwell_radius_meters: float
    location_history_days: int
    db_path: Path
    # Where every NineS message goes, looked up by name when DISCORD_ALERT_CHANNEL_ID is blank.
    # Claude settings (defaults keep older code that builds Config by hand working).
    anthropic_api_key: str = ""
    claude_model: str = "claude-haiku-5-5"
    claude_long_model: str = "claude-sonnet-5-5"
    llm_provider: str = "auto"
    discord_home_guild: str = ""
    discord_home_channel: str = ""
    # #agents: the channel shared with Owner, Zapp and Key (see services/roundtable.py).
    agents_channel_id: int | None = None
    agent_peers: str = ""
    # Home (set HOME_LAT and HOME_LON in .env). Further than away_distance_miles from here counts as
    # "away": morning briefs and evening journal digests switch on (see services/updates.py).
    home_lat: float = 0.0
    home_lon: float = 0.0
    # 2.11.0: Oracle, the owner's AI app on another computer at home (services/oracle.py), and the
    # phone's photos from that computer's Photos library (services/phone_photos.py).
    oracle_ssh: str = ""
    oracle_model: str = ""
    oracle_fallback: str = "claude"
    oracle_local_port: int = 18090
    phone_photos: bool = False
    photos_ssh: str = ""
    photos_library: str = ""
    away_distance_miles: float = 5.0
    # 3.0.0: the local link for the desktop program (services/desk.py). 0 switches it off.
    desk_port: int = 0


def _env(name: str, default: str = "") -> str:
    """Read an env var, treating .env.example placeholders as unset."""
    value = os.getenv(name, default).strip()
    return "" if value in _PLACEHOLDER_VALUES else value


def _env_int(name: str) -> int | None:
    raw = _env(name)
    return int(raw) if raw.isdigit() else None


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name) or default)
    except ValueError:
        return default


def _env_number(name: str, default: str, kind: type = int) -> int | float:
    """A number from .env. Blank or missing means the default; anything else that is not a number
    stops start-up with a plain message instead of a traceback."""
    raw = os.getenv(name, "").strip() or default
    try:
        return kind(raw)
    except ValueError:
        raise ConfigError(f"{name} in .env must be a number (it is {raw!r}). Fix it or leave it blank for {default}.")


def _migrate_legacy_db(data_dir: Path) -> Path:
    """The agent was renamed 9S -> NineS. Move the old database (and its WAL/SHM side files) to the new
    name once, before anything opens it. Never overwrites an existing NineS database."""
    new = data_dir / "nines_companion.db"
    old = data_dir / "9s_companion.db"
    if old.exists() and not new.exists():
        for suffix in ("", "-wal", "-shm"):
            src = data_dir / f"9s_companion.db{suffix}"
            if src.exists():
                src.rename(data_dir / f"nines_companion.db{suffix}")
    # Old daily backups keep their names; backup.py lists both.
    return new


def load_config() -> Config:
    data_dir = BASE_DIR / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    port = _env_number("TRACKER_PORT", "8765")
    public_url = os.getenv("PUBLIC_TRACKER_URL", f"http://localhost:{port}").strip().rstrip("/")

    token = _env("TRACKER_SECRET_TOKEN")
    if len(token) < MIN_TOKEN_LENGTH:
        raise ConfigError(
            "TRACKER_SECRET_TOKEN in .env is missing, still the placeholder, or shorter than "
            f"{MIN_TOKEN_LENGTH} characters. Anyone with this token can post locations as you, "
            "so generate a strong one with:\n\n"
            '    python3 -c "import secrets; print(secrets.token_urlsafe(32))"\n\n'
            "and paste it into .env as TRACKER_SECRET_TOKEN=..."
        )

    default_user_id = _env_int("DISCORD_DEFAULT_USER_ID")

    # Only these Discord users may talk to the bot or post GPS updates.
    # Defaults to just DISCORD_DEFAULT_USER_ID (you).
    allowed_raw = _env("ALLOWED_DISCORD_USER_IDS")
    allowed = {int(x) for x in allowed_raw.replace(" ", "").split(",") if x.isdigit()}
    if default_user_id:
        allowed.add(default_user_id)
    if not allowed:
        # Fail closed: with nobody listed, anyone who can reach the bot could use it (and your AI credits),
        # and /tracker would hand them the tracker secret.
        raise ConfigError(
            "DISCORD_DEFAULT_USER_ID in .env is missing or still the placeholder. NineS only answers the "
            "Discord users listed there (and in ALLOWED_DISCORD_USER_IDS), so it will not start without one.\n\n"
            "In Discord: Settings > Advanced > turn on Developer Mode, then right-click your own name > "
            "Copy User ID, and paste it into .env as DISCORD_DEFAULT_USER_ID=..."
        )

    return Config(
        discord_bot_token=_env("DISCORD_BOT_TOKEN") or _env("DISCORD_TOKEN"),
        discord_default_user_id=default_user_id,
        discord_alert_channel_id=_env_int("DISCORD_ALERT_CHANNEL_ID"),
        allowed_discord_user_ids=frozenset(allowed),
        gemini_api_key=_env("GEMINI_API_KEY"),
        gemini_model=_env("GEMINI_MODEL") or "gemini-2.5-flash",
        anthropic_api_key=_env("ANTHROPIC_API_KEY"),
        claude_model=_env("CLAUDE_MODEL") or "claude-haiku-5-5",
        claude_long_model=_env("CLAUDE_LONG_MODEL") or "claude-sonnet-5-5",
        llm_provider=(_env("LLM_PROVIDER") or "auto").lower(),
        google_maps_api_key=_env("GOOGLE_MAPS_API_KEY") or None,
        tracker_host=os.getenv("TRACKER_HOST", "127.0.0.1").strip(),
        tracker_port=port,
        public_tracker_url=public_url,
        tracker_secret_token=token,
        proactive_distance_meters=_env_number("PROACTIVE_DISTANCE_METERS", "500", float),
        proactive_cooldown_minutes=_env_number("PROACTIVE_COOLDOWN_MINUTES", "20"),
        dwell_minutes=_env_number("DWELL_MINUTES", "15"),
        dwell_radius_meters=_env_number("DWELL_RADIUS_METERS", "120", float),
        location_history_days=_env_number("LOCATION_HISTORY_DAYS", "90"),
        db_path=_migrate_legacy_db(data_dir),
        discord_home_guild=os.getenv("DISCORD_HOME_GUILD", "").strip(),
        discord_home_channel=os.getenv("DISCORD_HOME_CHANNEL", "").strip().lstrip("#"),
        home_lat=_env_float("HOME_LAT", 0.0),
        home_lon=_env_float("HOME_LON", 0.0),
        away_distance_miles=_env_float("AWAY_DISTANCE_MILES", 5.0),
        agents_channel_id=_env_int("AGENTS_CHANNEL_ID"),
        agent_peers=os.getenv("AGENT_PEERS", "").strip(),
        oracle_ssh=_env("ORACLE_SSH"),
        oracle_model=_env("ORACLE_MODEL"),
        oracle_fallback=(_env("ORACLE_FALLBACK") or "claude").lower(),
        oracle_local_port=_env_number("ORACLE_LOCAL_PORT", "18090"),
        phone_photos=_photos_on(),
        photos_ssh=_env("PHOTOS_SSH") or _env("ORACLE_SSH"),
        photos_library=_env("PHOTOS_LIBRARY"),
        desk_port=_env_number("DESK_PORT", "8767"),
    )


def _photos_on() -> bool:
    """PHONE_PHOTOS=on|off; blank means on whenever there is a computer to read them from."""
    value = _env("PHONE_PHOTOS").lower()
    if value in ("off", "0", "no", "false"):
        return False
    return bool(_env("PHOTOS_SSH") or _env("ORACLE_SSH"))
