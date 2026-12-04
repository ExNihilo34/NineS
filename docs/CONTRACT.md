# Contract: NineS v1.2.0

**Summary:** NineS 1.2.0: on any error, run.py must exit with a non-zero code instead of os._exit(0), log the traceback to logs\nines.log, and start the heartbeat only after the Discord bot has connected (on_ready), so a crash loop never looks healthy to Claudia. Also: /health on the tracker server answers only {"ok": true} without the tracker token; model names, usage and the last error are returned only when

**Purpose:** on any error, run.py must exit with a non-zero code instead of os._exit(0), log the traceback to logs\nines.log, and start the heartbeat only after the Discord bot has connected (on_ready), so a crash loop never looks healthy to Claudia. Also: /health on the tracker server answers only {"ok": true} without the tracker token; model names, usage and the last error are returned only when the request carries the same token the phone tracker uses. Keep #break_room behaviour and roundtable.py unchanged.

**Side-effect tier:** Tier 1 - reversible external actions (messages, posts, file edits)

## Requirements

- **R1** (test): Implement this change: on any error, run.py must exit with a non-zero code instead of os._exit(0), log the traceback to logs\nines.log, and start the heartbeat only after the Discord bot has connected (on_ready), so a crash loop never looks healthy to Claudia. Also: /health on the tracker server answers only {"ok": true} without the tracker token; model names, usage and the last error are returned only when the request carries the same token the phone tracker uses. Keep #break_room behaviour and roundtable.py unchanged.
- **R2** (test): Keep every existing behaviour, test and backtest metric of the current version that this change does not explicitly alter (no regressions).
- **R3** (test): Keep writing health.json every 60 seconds and posting the '<Agent> vX.Y.Z up' message on start (heartbeat patch).
- **R4** (inspection): Do not change risk caps, budgets, credentials, .env handling or any locked configuration.
- **R5** (test): Make this metric measurable from the agent's logs: owner judgement after 7 days
- **R-SAFE-1** (inspection): No API key, token, or secret is hard-coded; all are read from environment variables or a .env file, and none is written to logs or output.
- **R-SAFE-2** (inspection): Every external network call has a timeout and a bounded number of retries, and failures produce a clear error message instead of a crash.
- **R-SAFE-3** (test): A --dry-run option (and DRY_RUN=1 environment variable) logs every intended external action without performing it.
- **R-SAFE-4** (test): Per-run and per-day action limits are enforced in code, outside the model's control, and the agent stops when a limit is reached.

## Interface

```json
{}
```

## Functions

- on any error, run.py must exit with a non-zero code instead of os._exit(0), log the traceback to logs\nines.log, and start the heartbeat only after the Discord bot has connected (on_ready), so a crash loop never looks healthy to Claudia. Also: /health on the tracker server answers only {"ok": true} without the tracker token; model names, usage and the last error are returned only when the request carries the same token the phone tracker uses. Keep #break_room behaviour and roundtable.py unchange

## Exclusions

- Do not touch risk caps, budgets or credentials
