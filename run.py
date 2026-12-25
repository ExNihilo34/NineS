from __future__ import annotations

import asyncio
import faulthandler
import logging
import sys
import warnings

if sys.version_info < (3, 10):
    print(
        "Heads up: you're on Python %d.%d. macOS's built-in python3 is old and links an outdated\n"
        "SSL library; google-genai and urllib3 are dropping support for it. Install Python 3.11+\n"
        "(python.org, Homebrew, or `uv`) and recreate .venv when you get a chance.\n" % sys.version_info[:2]
    )
    # Silence the resulting deprecation noise until then.
    warnings.filterwarnings("ignore", category=FutureWarning)
    warnings.filterwarnings("ignore", message=".*OpenSSL.*")

# python.org's macOS Python ships without trusted root certificates until
# "Install Certificates.command" is run. Point SSL at certifi's bundle (installed
# with httpx) so Discord, Claude and the map/weather APIs work either way.
import os

if not os.environ.get("SSL_CERT_FILE"):
    try:
        import certifi

        os.environ["SSL_CERT_FILE"] = certifi.where()
    except ImportError:
        pass

from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

RUNNING_AS_SERVICE = os.environ.get("NINES_SERVICE") == "1"

if RUNNING_AS_SERVICE and sys.platform == "win32":
    # Windows equivalent of macOS `caffeinate -i`: keep the PC awake while NineS runs.
    try:
        import ctypes

        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    except Exception:
        pass
_LOG_DIR = Path(__file__).resolve().parent / "logs"
_LOG_DIR.mkdir(exist_ok=True)
if not logging.getLogger().handlers:
    # When `python -m nines.run` already configured logging, keep its handlers.
    _handlers: list[logging.Handler] = [
        # logs/nines.log, capped at 5 MB x 5 files so it never fills the disk.
        RotatingFileHandler(_LOG_DIR / "nines.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8"),
    ]
    if not RUNNING_AS_SERVICE:
        _handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=_handlers,
    )

# Heartbeat for Claudia's Deployer: writes health.json next to this file every 60 s
# (C:\AI Agent\Claudia\docs\HEARTBEAT_PATCH.md). It never touches the network or .env.
# Since 1.2.0 it starts only after the Discord bot is ready (see main()), so a crash
# loop never leaves a fresh, healthy-looking health.json behind.
class _DropKnownNoise(logging.Filter):
    """2.2.0: two warnings discord.py prints at every start about voice calls, which NineS never uses."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not (record.name == "discord.client" and "voice will NOT be supported" in record.getMessage())


class _CalmReconnects(logging.Filter):
    """2.6.0: discord.py reports every dropped connection as an ERROR with a long traceback, although it
    reconnects by itself seconds later. Keep one WARNING line and count it, so real errors stand out."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "discord.client" and record.levelno >= logging.ERROR \
                and str(record.msg).startswith("Attempting a reconnect"):
            record.levelno, record.levelname = logging.WARNING, "WARNING"
            record.exc_info = record.exc_text = None
            record.msg = "Discord connection dropped; " + str(record.msg)[0].lower() + str(record.msg)[1:]
            try:
                from services import metrics
                metrics.count("reconnects")
            except Exception:
                pass
        return True


class _RedactSecrets(logging.Filter):
    """Blank out ?token=... in log lines (the tracker and OwnTracks links carry it)."""

    _pattern = __import__("re").compile(r"(token=)[^&\s\"']+")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, dict):          # logger.info("...%s", {...}) hands the dict itself over
            record.args = {k: self._pattern.sub(r"\1<hidden>", a) if isinstance(a, str) else a
                           for k, a in record.args.items()}
        elif record.args:
            record.args = tuple(
                self._pattern.sub(r"\1<hidden>", a) if isinstance(a, str) else a
                for a in record.args
            )
        if isinstance(record.msg, str):
            record.msg = self._pattern.sub(r"\1<hidden>", record.msg)
        return True


for _h in logging.getLogger().handlers:
    _h.addFilter(_RedactSecrets())
    _h.addFilter(_DropKnownNoise())
logging.getLogger("discord.client").addFilter(_CalmReconnects())      # on the logger: once per record

# httpx logs every request URL, which would put API keys (Google puts its key in
# the URL) and your exact coordinates into logs/nines.log. Only log its warnings.
for _noisy in ("httpx", "httpx2", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
logger = logging.getLogger("nines.runner")

# Heavy imports come after logging, so an import failure is logged with its traceback
# in logs/nines.log and NineS exits non-zero instead of vanishing silently.
try:
    import uvicorn

    from bot import NINES_VERSION, TravelCompanionBot
    from config import ConfigError, load_config
    from services.agent import TravelCompanionAgent
    from services.backup import backup_loop, latest_backup
    from services.location import LocationService
    from services.proposals import ProposalWriter
    from services.storage import CompanionStorage
    from services.updates import UpdateScheduler, home_is_set
    from services.weather_currency import WeatherAndCurrencyService
    from web.server import create_tracker_app
except Exception:
    logger.exception("NineS could not load its modules and is exiting with code 1")
    logging.shutdown()
    sys.exit(1)


def _default_heartbeat() -> None:
    """Start the Claudia heartbeat (health.json next to this file every 60 s)."""
    import heartbeat as _heartbeat

    _heartbeat.start(Path(__file__).resolve().parent, NINES_VERSION)


async def _start_heartbeat_when_ready(bot, start: Callable[[], object], poll_seconds: float = 1.0) -> None:
    """Wait until Discord has connected (on_ready), then start the heartbeat once."""
    while not bot.is_ready():
        await asyncio.sleep(poll_seconds)
    try:
        start()
        faulthandler.cancel_dump_traceback_later()
        logger.info("Discord connected; heartbeat started.")
    except Exception:  # a heartbeat problem must never stop NineS
        logging.getLogger("nines.heartbeat").exception("Heartbeat did not start")


def _exit_code_of(exc: SystemExit) -> int:
    if exc.code is None:
        return 0
    if isinstance(exc.code, int):
        return exc.code
    return 1


def _exit_process(code: int) -> None:
    """Exit with `code`. Force the exit only if stray worker threads would keep NineS alive."""
    import threading

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    stragglers = [
        t for t in threading.enumerate()
        if t is not threading.main_thread() and t.is_alive() and not t.daemon
    ]
    if stragglers:
        # Leftover HTTP-client / database threads would block a normal exit, and the
        # background service only restarts NineS once the process has ended.
        os._exit(code)
    sys.exit(code)


def _discord_hint(exc: BaseException) -> str | None:
    """Turn common Discord startup failures into a plain-English fix."""
    import discord

    if isinstance(exc, discord.PrivilegedIntentsRequired):
        return (
            "Message Content Intent is not enabled for this bot. Go to "
            "https://discord.com/developers/applications -> your NineS app -> Bot -> "
            "Privileged Gateway Intents, turn on MESSAGE CONTENT INTENT, save, and restart NineS."
        )
    if isinstance(exc, discord.LoginFailure):
        return (
            "Discord rejected DISCORD_BOT_TOKEN (it was probably reset or mistyped). In the Developer "
            "Portal -> Bot, click Reset Token, paste the new token into .env, and restart NineS."
        )
    if isinstance(exc, discord.Forbidden):
        return (
            "Discord refused a request (missing access). Re-invite the bot with the 'bot' and "
            "'applications.commands' scopes and make sure it can see the channel."
        )
    if "CERTIFICATE_VERIFY_FAILED" in str(exc):
        return (
            "This Python doesn't trust Discord's security certificate. Run "
            '"/Applications/Python 3.13/Install Certificates.command" (match your Python version) '
            "and restart NineS."
        )
    if isinstance(exc, (OSError, discord.GatewayNotFound)) or exc.__class__.__name__.startswith("ClientConnector"):
        return f"Could not reach Discord from this computer ({exc}). Check the internet connection, VPN, or firewall."
    return None


async def main(on_ready: Callable[[], object] | None = None) -> None:
    """Run NineS. Raises SystemExit(1) after shutdown if any part stopped with an error.

    `on_ready` is called once Discord has connected; by default it starts the heartbeat.
    """
    try:
        cfg = load_config()
    except ConfigError as exc:
        logger.error("%s", exc)
        sys.exit(1)
    if sys.platform != "win32" and not os.environ.get("FLEET_BUDGET_DIR"):
        # The shared chat budget and meeting room default to C:\AI Agent\fleet, which only means something
        # on Windows (on macOS/Linux it became an oddly named folder in the current directory). Keep them in
        # this install's own data folder instead; FLEET_BUDGET_DIR in .env still wins.
        os.environ["FLEET_BUDGET_DIR"] = str(Path(__file__).resolve().parent / "data" / "fleet")
    if not home_is_set(cfg):
        logger.warning(
            "HOME_LAT / HOME_LON are not set in .env, so NineS can't tell when you're away from home: "
            "the out-of-town note and the away-from-home morning briefs and evening digests stay off until "
            "you set them (briefs for a saved trip still come)."
        )

    storage = CompanionStorage(cfg.db_path)
    await storage.init_db()
    # 1.6.0: bring the saved-trips file to its new form (many trips) now, before Discord connects, so the
    # first question never waits for it. The pre-1.6.0 file is kept beside it as trips.v1.bak.json.
    try:
        from services import trip as _trip_store
        _trip_store.migrate_store()
        if getattr(_trip_store, "last_migration_changed", False):      # 2.6.0: said only when it happened
            logger.info("Saved trips brought to the 1.6.0 form (a copy of the old file is kept)")
    except Exception:
        logger.exception("Could not bring saved trips to the 1.6.0 form; continuing with what is readable")
    pruned = await storage.prune_history(cfg.location_history_days)
    if pruned:
        logger.info("Pruned %d location history points older than %d days", pruned, cfg.location_history_days)
    pruned_turns = await storage.prune_conversations()
    if pruned_turns:
        logger.info("Pruned %d old conversation turns (their gist lives on in the summary)", pruned_turns)

    location_service = LocationService(google_maps_api_key=cfg.google_maps_api_key)
    weather_currency = WeatherAndCurrencyService()
    agent = TravelCompanionAgent(
        gemini_api_key=cfg.gemini_api_key,
        gemini_model=cfg.gemini_model,
        storage=storage,
        location_service=location_service,
        weather_currency=weather_currency,
        anthropic_api_key=cfg.anthropic_api_key,
        claude_model=cfg.claude_model,
        llm_provider=cfg.llm_provider,
        claude_long_model=cfg.claude_long_model,
        oracle={"oracle_ssh": cfg.oracle_ssh, "oracle_model": cfg.oracle_model,
                "oracle_fallback": cfg.oracle_fallback, "oracle_local_port": cfg.oracle_local_port},
    )
    # Models chosen with /settings apply immediately, no restart.
    from services import live_config

    def _apply_models(key: str, value: object) -> None:
        client = agent._client
        if client is not None and client.name == "Oracle":
            client = getattr(client, "fallback", None)   # 2.11.0: the settings steer Oracle's stand-in
        if client is None or client.name != "Claude":
            return
        if key in ("chat_model", "*"):
            client.model = live_config.get_setting("chat_model") or cfg.claude_model
        if key in ("long_model", "*"):
            client.long_model = live_config.get_setting("long_model") or cfg.claude_long_model

    _apply_models("*", None)
    live_config.on_change(_apply_models)

    if agent._client is None:
        logger.warning("No AI model configured (set ANTHROPIC_API_KEY or GEMINI_API_KEY). NineS will answer in offline telemetry mode only.")
    else:
        long_model = getattr(agent._client, "long_model", agent._client.model)
        if long_model != agent._client.model:
            logger.info(
                "NineS is thinking with %s (%s; long write-ups use %s)",
                agent._client.name, agent._client.model, long_model,
            )
        else:
            logger.info("NineS is thinking with %s (%s)", agent._client.name, agent._client.model)

    bot: TravelCompanionBot | None = None
    if cfg.discord_bot_token:
        bot = TravelCompanionBot(
            config=cfg,
            storage=storage,
            location_service=location_service,
            weather_currency=weather_currency,
            agent=agent,
        )
    else:
        logger.warning(
            "DISCORD_BOT_TOKEN is not set in .env yet. Starting NineS Phone GPS Web Server only."
        )

    from services import notices                    # 3.8.0: what NineS said by itself, for the desktop program

    async def announce_learning(user_id: int, text: str) -> None:
        if bot is not None and bot.is_ready():
            await bot.announce(text)
        else:
            notices.add(text)

    agent.on_learning = announce_learning

    async def announce(text: str, files: list | None = None) -> None:
        if bot is not None and bot.is_ready():
            await bot.announce(text, files=files) if files else await bot.announce(text)
        else:
            notices.add(text)                       # the desktop program shows it
            logger.info("Proactive update (Discord offline): %s", text[:200])

    # Self-maintenance: morning briefs, journal digests, nightly reflection, weekly proposals.
    proposals = ProposalWriter(agent, Path(__file__).resolve().parent)
    updates = UpdateScheduler(agent, storage, cfg, announce, proposals)
    if cfg.phone_photos and cfg.photos_ssh:
        # 2.11.0: the phone's photos and videos for the digests (services/phone_photos.py).
        from services.oracle import OracleLink
        from services.phone_photos import PhonePhotos

        client = agent._client
        same = getattr(client, "link", None) if getattr(client, "name", "") == "Oracle" else None
        link = same if same is not None and same.target == cfg.photos_ssh else OracleLink(cfg.photos_ssh)
        updates.photos = PhonePhotos(link, cfg.photos_library, cfg.db_path.parent / "photo_captions.json",
                                     describer=client.describe_image if same is not None else None)
        logger.info("Phone photos: on (read from the Photos library on %s)", "the Oracle computer"
                    if same is not None else "the photos computer")
    agent.on_place_digest = updates.place_digest      # 1.6.0: "write my journal digest for Munich" in chat
    if bot is not None:
        bot.updates = updates
        bot.proposals = proposals

    async def handle_proactive_alert(user_id: int) -> bool:
        if bot is None:
            logger.info("Skipping proactive briefing for %s: Discord bot is not running", user_id)
            return False
        return await bot.send_proactive_briefing(user_id)

    async def status_report() -> dict:
        """What /health shows (no secrets, no location)."""
        import time

        discord_status: dict = {"ok": False, "state": "not configured", "off": bot is None}
        if bot is not None:
            ready = bot.is_ready() and not bot.is_closed()
            discord_status = {
                "ok": ready,
                "state": "connected" if ready else "connecting / offline",
                "home_channel": f"#{bot.home_channel.name}" if bot.home_channel else None,
            }
        ai_status: dict = {"ok": agent._client is not None, "provider": None}
        if agent._client is not None:
            now = time.time()
            ok_at, err_at = agent.ai_last_ok_at, agent.ai_last_error_at
            failing = err_at is not None and (ok_at is None or err_at > ok_at)
            ai_status = {
                "ok": not failing,
                "provider": agent._client.name,
                "model": agent._client.model,
                "long_model": getattr(agent._client, "long_model", agent._client.model),
                "last_answer_minutes_ago": round((now - ok_at) / 60, 1) if ok_at else None,
                "last_error": agent.ai_last_error if failing else None,
                "usage_since_start": getattr(agent._client, "usage", None),
            }
        latest = latest_backup(cfg.db_path)
        return {
            "discord": discord_status,
            "ai": ai_status,
            "updates": {
                "last_tick_minutes_ago": (
                    round((time.time() - updates.last_tick_at) / 60, 1) if updates.last_tick_at else None
                ),
                "last_error": updates.last_error or None,
            },
            "last_backup": latest.name if latest else None,
        }

    # 2.5.0: NineS keeps its own numbers (data/metrics.json), never in a dry run.
    from services import fleet_gate as _gate
    if not _gate.rehearsing():
        from services import metrics
        metrics.enable(Path(__file__).resolve().parent / "data" / "metrics.json")
        notices.enable(Path(__file__).resolve().parent / "data" / "notices.json")
        from services import finds, keeps, mentions, phrases
        keeps.enable(Path(__file__).resolve().parent / "data" / "keeps.json")
        mentions.enable(Path(__file__).resolve().parent / "data" / "mentions.json")
        finds.enable(Path(__file__).resolve().parent / "data" / "finds.json")
        phrases.enable(Path(__file__).resolve().parent / "data")
        metrics.count("starts")
        metrics.flush()

    if bot is not None:
        bot.status_report = status_report      # 2.1.0: the /health command shows the same facts

    phone_side: dict = {}                       # 5.3.0: filled below, once the desktop's half is there
    app = create_tracker_app(
        config=cfg,
        storage=storage,
        location_service=location_service,
        weather_currency=weather_currency,
        on_proactive_alert=handle_proactive_alert,
        status_provider=status_report,
        checkup_provider=bot.health_facts if bot is not None else None,      # 2.7.0: the status page
        phone=lambda: phone_side.get("is"),
    )

    uv_config = uvicorn.Config(
        app=app,
        host=cfg.tracker_host,
        port=cfg.tracker_port,
        log_level="info",
        # Every GPS ping is an access-log line; skip them when running in the background.
        access_log=not RUNNING_AS_SERVICE,
        # Route uvicorn's own messages through NineS's logging (and so into logs/nines.log).
        log_config=None,
    )
    server = uvicorn.Server(uv_config)

    # 3.0.0: the desktop program's own link, on this PC only (never on the phone server above).
    desk_link = None
    if getattr(cfg, "desk_port", 0):
        try:                                # a problem with the desktop's link must never stop NineS itself
            from bot import NINES_VERSION, WHATS_NEW
            from services.desk import Desk, DeskLink

            def restart_soon() -> None:
                logger.warning("Restart requested from the desktop program")
                loop = asyncio.get_running_loop()
                if bot is not None:
                    loop.call_later(0.5, lambda: loop.create_task(bot.close()))
                else:
                    loop.call_later(0.5, lambda: setattr(server, "should_exit", True))

            desk = Desk(cfg=cfg, storage=storage, agent=agent, location=location_service, weather=weather_currency,
                        updates=updates, proposals=proposals, bot=bot, status_report=status_report,
                        version=NINES_VERSION, notes=WHATS_NEW,
                        restart=restart_soon if RUNNING_AS_SERVICE else None)
            desk_link = DeskLink(desk, cfg.db_path.parent, cfg.desk_port)
            from services.phone import Phone
            phone_side["is"] = Phone(desk, cfg.db_path.parent)
            if bot is not None:
                bot.pocket = phone_side["is"]           # 5.9.0: /today, /spent and /find on Discord
        except Exception:
            logger.exception("The desktop link could not be set up (NineS keeps working)")

    logger.info(
        "NineS GPS Tracker & Webhook Server listening on http://%s:%s/tracker (public URL: %s/tracker)",
        cfg.tracker_host,
        cfg.tracker_port,
        cfg.public_tracker_url,
    )
    if not cfg.public_tracker_url.startswith("https://"):
        logger.warning(
            "PUBLIC_TRACKER_URL is not https://. Phones only allow browser GPS over HTTPS, "
            "so put NineS behind Cloudflare Tunnel, Tailscale Funnel, or ngrok and set that URL."
        )

    tasks = {asyncio.create_task(server.serve(), name="web")}
    # Not part of `tasks`: a backup or proactive-update problem should never stop NineS.
    backup_task = asyncio.create_task(backup_loop(cfg.db_path), name="backup")
    updates_task = asyncio.create_task(updates.run(), name="updates")
    desk_task = asyncio.create_task(desk_link.run(), name="desk") if desk_link is not None else None
    heartbeat_task: asyncio.Task | None = None
    if bot is not None:
        tasks.add(asyncio.create_task(bot.start(cfg.discord_bot_token), name="discord"))
        heartbeat_task = asyncio.create_task(
            _start_heartbeat_when_ready(bot, on_ready if on_ready is not None else _default_heartbeat),
            name="heartbeat",
        )
    else:
        logger.warning("Discord is not configured, so the heartbeat (health.json) is not started.")

    failed = False
    try:
        # If either half stops (Ctrl+C, crash, bad Discord token), shut everything down.
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            if t.cancelled() or t.exception() is None:
                continue
            failed = True
            exc = t.exception()
            hint = _discord_hint(exc) if t.get_name() == "discord" else None
            if hint:
                logger.error("Discord connection failed: %s", hint)
                logger.error("%s stopped with an error", t.get_name(), exc_info=exc)
            else:
                logger.error("%s stopped with an error", t.get_name(), exc_info=exc)
    finally:
        server.should_exit = True
        backup_task.cancel()
        updates_task.cancel()
        if desk_task is not None:
            desk_task.cancel()
            await asyncio.gather(desk_task, return_exceptions=True)
        if heartbeat_task is not None:
            heartbeat_task.cancel()
        if bot is not None and not bot.is_closed():
            await bot.close()
        for t in tasks:
            if not t.done():
                t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if heartbeat_task is not None:
            await asyncio.gather(heartbeat_task, return_exceptions=True)
        await location_service.close()
        await weather_currency.close()
        if failed:
            logger.error("NineS shut down after an error.")
        else:
            logger.info("NineS shut down cleanly.")

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    _exit_code = 0
    if sys.stderr is not None:
        # 3.15.1: a start that takes over a minute writes where it is waiting into logs\service.stderr.log.
        faulthandler.dump_traceback_later(60, file=sys.stderr)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        _exit_code = 0
    except SystemExit as _exc:
        _exit_code = _exit_code_of(_exc)
        if _exit_code:
            logger.error("NineS stopped with exit code %d", _exit_code)
    except BaseException:
        logger.exception("NineS crashed and is exiting with code 1")
        _exit_code = 1
    # Exit for real once NineS has shut down, with a non-zero code after any error, so
    # a crash loop is visible to the service wrapper and to Claudia.
    logging.shutdown()
    _exit_process(_exit_code)
