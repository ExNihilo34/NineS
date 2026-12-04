# NineS 1.2.0 - manual completion of Triumvirate run 20261108-223418-nines

Triumvirate built this version and escalated at the verify stage (82/83 checks): the hidden test
`heldout/test_runtime_and_tracker_edges.py::test_r1_authorized_health_returns_private_fields_only_for_real_token`
failed because `nines/tracker.py` returned `{"ok": true}` to an authorized caller when no status
provider was registered. All three debugging hypotheses named this cause; none of their edits reached
the file (Triumvirate summarises the fix context above 60k characters and then applies nothing).

## What changed after the escalation (one file)

`nines/tracker.py`:

- `_private_status()` now always starts from the private schema `{"models": [], "usage": {}, "last_error": null}`
  and merges the provider's dict over it (provider keys win). A failing provider adds `status_error`.
- `create_app()` re-asserts `ok = true` after the merge, so a provider can never flip the public flag.
- Unauthenticated, wrong-token and unconfigured requests still answer exactly `{"ok": true}`.
- The token is still compared with `hmac.compare_digest` and never echoed or logged.
- Module docstring updated. Nothing else in the workspace was touched.

## Verification

`pytest tests evals/heldout --import-mode=importlib` with `DRY_RUN=1 TRIUMVIRATE_SANDBOX=1` and the
project root on `PYTHONPATH` (as Triumvirate's sandbox sets it): **83 passed, 0 failed**
(Python 3.13 in the Claude session; the PC runs 3.15 - the suite has no version-specific code).
Probe of every token transport (query `token=`, `Authorization: Bearer`, `X-Tracker-Token`): authorized
calls return the four keys; public and wrong-token calls return exactly `{"ok": true}`.

## Known wart carried over from 1.1.0 (not changed here)

The locked 1.1.0 tests pin `nines.__version__ == "1.1.0"` and the `python -m nines` start line
"NineS v1.1.0 up"; the builder therefore kept `__version__ = "1.1.0"` and introduced
`RUNTIME_VERSION = "1.2.0"`, which the live entry point (`run.py` / `bot.NINES_VERSION`) and the
heartbeat use. health.json reports 1.2.0. Clean this up in a later version together with a rule that
locked tests must not pin version strings.
