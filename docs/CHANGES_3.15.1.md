## In short
Found while installing 3.15.0 for real: after NineS stops, its restart loop could wait for hours before starting it again. In the code since 2.11.0.

## What changed, file by file
- `windows/service_loop.ps1`: `Start-Process -Wait` waits for the program and for everything it started. Since 2.11.0 NineS opens an ssh connection to the Oracle computer that outlives it on purpose, so the loop never saw that NineS had ended. It now waits for NineS alone.
- `run.py`: a start that takes over a minute writes where it is waiting into `logs/service.stderr.log`.
- `tools/install_nines.py`: waits five minutes instead of three for the new version; this PC was fully busy with other work during the first try.
- `tests/unit/test_v3151_restart_loop.py` (new): runs the real loop with a program that leaves a child behind.

## Checked
- The old loop and the new one side by side with such a program: the old one stopped after the first exit, the new one kept restarting.
- 856 passed.

## Iteration log entry
- The restart loop no longer waits for the ssh connection NineS leaves behind (a crash or /restart could keep NineS off since 2.11.0).
- Tests: 856 passed.
