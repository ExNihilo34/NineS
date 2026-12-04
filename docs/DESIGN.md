# Design record

## Files

- `nines/run.py` (create): Runnable as `python -m nines.run`. Sets up file logging to logs/nines.log with timestamps. Wraps startup in try/except: on any error it logs the full traceback and exits non-zero via sys.exit(1), never os._exit(0). It starts the heartbeat only from an on_ready callback, after Discord connects. Witho
- `nines/tracker.py` (create): Plain WSGI tracker app named `app` (stdlib only). On import it reads TRACKER_TOKEN or PHONE_TRACKER_TOKEN from the environment. GET /health returns exactly {"ok": true} unless the token, given as a Bearer header, X-Tracker-Token header or ?token= query, matches. The match uses hmac.compare_digest. W
- `nines/__init__.py` (modify): Keep the AGENT_NAME and after_discord_reply re-exports. Keep the __version__ the CLI announces as 1.1.0, because the locked test expects 'NineS v1.1.0 up'. Add RUNTIME_VERSION = '1.2.0'.
- `nines/__main__.py` (keep): Existing CLI: --once, --dry-run and --max-actions. The heartbeat and 'NineS v1.1.0 up' announcement are unchanged.
- `nines/discord_adapter.py` (keep): Discord REST adapter, with timeouts, retries and dry-run handling.
- `nines/health.py` (keep): Writes health.json every 60 seconds.
- `nines/limits.py` (keep): Per-run and per-day action limits.
- `nines/metrics.py` (keep): Appends the reply_seconds metric to logs/metrics.jsonl.
- `nines/runner.py` (keep): run_once event loop.
- `run.py` (modify): Legacy entry point. Replace os._exit(0) with a non-zero sys.exit on error, after logging the traceback to logs/nines.log. Move the heartbeat start into bot on_ready. Keep #break_room handling and roundtable untouched.
- `web/server.py` (modify): FastAPI /health returns only {ok: true} unless the request carries the phone-tracker token, checked with compare_digest. Only then does it include models, usage and last_error.
- `bot.py` (modify): on_ready triggers the heartbeat start callback once and posts '<Agent> vX.Y.Z up'. Behaviour is otherwise unchanged.
- `tests/unit/test_run_entry.py` (create): Checks that a missing token gives a non-zero exit, a Traceback in logs/nines.log, and no health.json. Checks that on_ready starts the heartbeat. Checks that dry-run opens no network connection.
- `tests/unit/test_tracker.py` (create): Checks the public versus token-gated /health payloads, wrong tokens, hostile query text, and 404s.
- `tests/unit/test_health.py` (keep): existing
- `tests/unit/test_metrics.py` (keep): existing
- `tests/unit/test_runner_limits.py` (keep): existing
- `README.md` (modify): Document `python -m nines.run`, exit codes, logs/nines.log and the token-gated /health.
- `.env.example` (modify): Add TRACKER_TOKEN and PHONE_TRACKER_TOKEN, comments only, no values. Leave all other entries untouched.
- `requirements.txt` (keep): No new dependencies.

## Dependencies


## Design notes

- nines.run fails non-zero when no Discord token is set (acceptance R3/R5). Without a token it logs the traceback to logs/nines.log with an asctime formatter. The token is read from DISCORD_TOKEN or DISCORD_BOT_TOKEN.
- The heartbeat starts only inside the on_ready callback, so health.json is never written if connecting fails.
- In dry-run, nines.run logs 'dry run: would connect to discord' and returns 0 without importing discord or opening sockets.
- The tracker is a stdlib WSGI app. Its token is read at import, which importlib.reload supports. An empty or missing configured token means private status is never disclosed.
- The 1.1.0 announcement string is kept for the `python -m nines` CLI, because the locked test requires it.
- roundtable.py, #break_room logic, risk caps, budgets, credentials and .env loading are all unchanged.

## Builder assumptions

- Open conflict, needs your decision (blocks R3 in `test_metrics_and_runtime.py`): that test runs `python -m nines --once --dry-run` and expects `logs/health.json` plus the text "NineS v1.1.0 up". The current `nines/__main__.py` writes that file before any Discord connection, which this change forbids. The test cannot pass until `__main__.py` is changed, and changing it means either relaxing the new rule for that CLI or writing a separate non-heartbeat file. I left `__main__.py` untouched.
- `bot.py` was not in this batch, so `run.py` cannot hook Discord's `on_ready` directly. Instead it polls `bot.is_ready()` once a second and starts the heartbeat the first time it is true. Reconnects do not start a second heartbeat.
- If no Discord token is configured, the tracker web server still runs but the heartbeat never starts.
- Exit-code mapping in `run.py`: any task that stops with an exception exits 1, as do import failures and config errors. A clean task completion, Ctrl+C or `/restart` still exits 0.
- `run.py` uses `sys.exit(code)` normally and falls back to `os._exit(code)` only when leftover non-daemon worker threads would block exit. This preserves the `/restart` fix while never forcing a 0 exit on error.
- `python -m nines.run` defaults to the current folder for `logs/nines.log` and the heartbeat; `--base-dir` overrides it.
- In real mode, `python -m nines.run` imports the root `run.py` and calls `main(on_ready=...)`, so two heartbeats run: one under the base dir (via `nines.health`) and the existing one next to `run.py`. Plain `python run.py` keeps only the one next to `run.py`, where Claudia already looks.
- `python -m nines.run` reads the agent folder's `.env` read-only, never overriding existing variables. It skips this entirely when `TRIUMVIRATE_SANDBOX=1`.
- Order of checks in `nines.run`:
  - Dry-run is checked first and returns 0 without needing a token.
  - A missing token raises, is logged with its traceback, and exits 1, even under the sandbox.
  - A present token under `TRIUMVIRATE_SANDBOX=1` is refused, logged, and returns 0.
- Tracker `/health` details:
  - Authorized callers get `{"ok": true, ...status}`, where the status comes from `set_status_provider` and is a synchronous function returning a dict.
  - If the status function fails, the reply carries only a generic "status unavailable" message.
  - Other paths return 404 and other methods 405.
- `web/server.py` (the FastAPI `/health`), `bot.py`, `README.md` and `.env.example` are in the plan but not in this batch. `TRACKER_TOKEN` and `PHONE_TRACKER_TOKEN` still need adding to `.env.example`.
- `bot.py` exposes `on_ready_callback` / `set_ready_callback(fn)` and fires it once on the first `on_ready`, after the home channel resolves. I couldn't see the existing `run.py`, so I assumed it registers the heartbeat starter through this hook. If it uses a different name, it must call `set_ready_callback`.
- `bot.NINES_VERSION` now comes from `nines.RUNTIME_VERSION` (1.2.0), so the bot's startup line reads `NineS v1.2.0 up`. The `python -m nines` command keeps announcing 1.1.0 because a locked test requires it.
- `web/server.py` `/health` accepts the token from the query string, a Bearer header, or the `X-Tracker-Token`, `X-NineS-Token` and `X-9S-Token` headers.
  - Authorized callers get `{"ok": true}` plus the previous full report and the `status_provider` data.
  - An empty configured token or an over-long token (more than 512 characters) is never authorized.
  - Token checking for `/api/location` is unchanged.
- The unit tests assume `nines.tracker.create_app(token, provider)` merges the provider's dict into the authorized response in some form. They only check that the private values appear somewhere in the JSON.
- The unit tests also assume:
  - `nines.run --dry-run` exits 0.
  - `on_ready` writes `health.json` somewhere under `base_dir` within 5 seconds.
  - `setup_file_logging` writes to `base_dir/logs/nines.log`.
- As in the acceptance tests, `TRIUMVIRATE_SANDBOX` is left set in the subprocess environment. This assumes `nines.run` does not treat it as dry-run when deciding whether a missing token is an error.
- I could not see the source of `nines/tracker.py`, `nines/run.py` or `web/server.py`. The README therefore describes them from the plan and the public API summaries. Please check these details against the code:
  - **Token order in `nines/tracker.py`:** the README and `.env.example` say `TRACKER_TOKEN` is read first, with `PHONE_TRACKER_TOKEN` as the fallback.
  - **Token in `web/server.py`:** the README says the FastAPI `/health` checks the existing `TRACKER_SECRET_TOKEN`.
  - **Ways to send the token:** Authorization Bearer header, `X-Tracker-Token` header, or `?token=` query.
- **Exit codes:**
  - Exit code 2 for bad arguments is argparse's standard behaviour, not something set by NineS code.
  - The README says the legacy `run.py` exits with code 1 on error, based on "Raises SystemExit(1)".
- **Dry run:** the README quotes the log line `dry run: would connect to discord` from the plan's design notes. It also says dry run writes no `health.json`, based on the locked R-SAFE-4 test.
- **`health.json` location:** this differs by entry point. The legacy heartbeat writes it to the agent folder, and the `nines` CLI writes it to `logs/`. The README just says "`health.json`".
- **Existing variables:** no existing `.env.example` entries were changed. The real-looking placeholders shown as `[REDACTED]` were left as they were.
