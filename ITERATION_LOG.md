# NineS iteration log

One entry per iteration, newest last. Each iteration ships a tested version with at least one look upgrade
and one ease-of-use upgrade. Read the newest entry and "Ideas for next time" before starting the next one.

## 2.0.0 (2026-12-20)
- Goal: stop maintaining two diverged copies (GitHub 1.6.0+fixes, PC 1.6.2); make releases cheap.
- Did: three-way merge of both lines; version-free installer with automatic rollback; `VERSION` file; `OWNER_NAME`; private overlay for the fleet's shared files.
- Look upgrade: redrawn `/tracker` page (light/dark, larger buttons, plain wording, "Last sent" line).
- Ease-of-use upgrade: live tracking resumes by itself; plain-word error notices; `install_nines.py upgrade` and `status`.
- Tests: 608 passed.

