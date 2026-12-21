# NineS 1.6.1 (2026-12-09, built by Claude in Claude Code)

Built on NineS 1.6.0. One change: `services/roundtable.py`, the #break_room rules file every agent shares, is
now revision 4 (sha256 830eec19...6e3fb): "news" is a command word, so the owner's `@Zapp !news` and
`@Meowth !news` reach those two agents. NineS has no news of its own; `@NineS !news` shows NineS's help, as
any other agent's command word does.

Also: a one-time "what's new" note for 1.6.1 in #nines (`WHATS_NEW` in bot.py), and the two what's-new tests
now check the note of the version that runs instead of 1.6.0's text.

Nothing else changed: no setting, .env, trips, journal, memory or logs. Installer: `tools/install_v161.py`
(over 1.6.0 only), run by `Install_NineS_v1.6.1.bat` (INSTALL) and `Rollback_NineS_from_v1.6.1.bat` (ROLLBACK)
in `C:\AI Agent\_staging\news_commands_2026-12-09\`.

Tests (tests + evals, DRY_RUN=1, NineS's own Python): 575 passed, 2 failed. The same 2 fail on an untouched
copy of 1.6.0 on this PC (test_r5_startup_errors_are_traceback_logged_with_a_timestamp and
test_r1_runtime_exception_returns_nonzero_and_keeps_traceback_out_of_console_secrets): they are not new.
