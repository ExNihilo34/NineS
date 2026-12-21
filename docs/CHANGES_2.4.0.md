# NineS 2.4.0 (2026-12-20): a clearer status report on the PC

## In short
- **The verdict comes first.** `windows\ops_status.ps1` opens with one line, "NineS is OK." or "NineS needs attention.", instead of raw facts you have to interpret.
- **Look: one coloured line per check.** Version, background task, restart loop, process (with how long it has run), heartbeat (version and age) and the phone link server, each marked `[ OK ]`, `[look]` or `[ !! ]` in green, yellow or red.
- **Ease of use: it says what to do.** Every problem comes with a numbered "What to do" step. `-Brief` prints only the verdict and the checks; the exit code is 1 when something is wrong, so other tools can use it.
- **More exact.** It counts only this NineS's own processes (before, any program on the PC started as `python run.py` counted as NineS), and it shows which version folder is running.
- Still read-only, and it still hides anything that looks like a key in the log lines.

## What changed, file by file
- `windows/ops_status.ps1`: rewritten (`-Brief`, `-Lines`, `-Root`).
- `tests/unit/test_v240_ops_status.py`: 7 tests (plain ASCII, read-only, verdict first, advice for every problem, secrets hidden, and a PowerShell parse of every script where PowerShell exists).

## Iteration log entry
- Goal: the status report should answer "is it OK, and if not, what do I do" without reading logs.
- Did: verdict-first report, version and heartbeat age, per-install process detection, exit code.
- Look upgrade: coloured, aligned check list.
- Ease-of-use upgrade: "What to do" steps and `-Brief`.
- Tests: 643 passed.
