"""NineS 1.6.0: the launchers (.bat) that ship inside a version folder do nothing when they are started there.

Why: these launchers were written for the home folder (C:\\AI Agent\\NineS). Started from a version folder
(C:\\AI Agent\\NineS_vX.Y.Z) they could set up a second Python environment, re-register or stop the background task,
park the live .env copy while tests run, or open the ops line. On Owner's PC a helper agent in automatic mode may
start new .bat files it finds, so every launcher begins with a guard that only says what the folder is and leaves.
In the home folder (named NineS) the guard does not match and the launcher works as before."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUARD = [
    'REM 1.6.0 guard: inside a version folder (NineS_vX.Y.Z) this launcher does nothing.',
    'for %%I in ("%~dp0.") do set "VFOLDER_NAME=%%~nxI"',
    'if /i "%VFOLDER_NAME:~0,7%"=="NineS_v" (',
    '  echo [NineS] %VFOLDER_NAME% is a version folder. Nothing in it is meant to be started directly.',
    '  echo         NineS is started, stopped and updated from its home folder, the NineS folder next to this one.',
    '  exit /b 0',
    ')',
]
MAY_COME_FIRST = ("@echo off", ": << 'POLYGLOT_EOF'")     # the second is the first line of the Windows/Unix NineS.bat
LAUNCHERS = sorted(ROOT.glob("*.bat"))


def test_the_known_launchers_are_all_here():
    names = {p.name for p in LAUNCHERS}
    assert {"NineS.bat", "NineS-ops.bat", "install_service_windows.bat", "uninstall_service_windows.bat",
            "setup_and_test.bat", "setup_ops_line_windows.bat", "rename_to_NineS.bat",
            "_claude_heartbeat_check.bat"} <= names


@pytest.mark.parametrize("path", LAUNCHERS, ids=lambda p: p.name)
def test_every_launcher_begins_with_the_guard_and_runs_nothing_before_it(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    assert GUARD[0] in lines, f"{path.name} has no version-folder guard"
    start = lines.index(GUARD[0])
    assert lines[start:start + len(GUARD)] == GUARD
    assert lines[:start] and all(line in MAY_COME_FIRST for line in lines[:start])
    assert "@echo off" in lines[:start]


def test_the_guard_is_plain_batch_with_nothing_a_block_would_trip_over():
    """Inside the if ( ... ) block a stray bracket would end the block early, and ! & | < > change the meaning."""
    for line in GUARD[3:5]:
        said = line.replace("%VFOLDER_NAME%", "")
        assert not set(said) & set("()!&|<>^%"), line
    assert all(line.isascii() for line in GUARD)
    assert "NINES_" not in "".join(GUARD)      # not a name NineS's own settings could read from the environment


def test_the_guard_matches_version_folders_and_not_the_home_folder():
    """The rule the batch lines apply (first seven letters of the folder's own name, any case), in Python."""
    def is_version_folder(name: str) -> bool:
        return name[:7].lower() == "nines_v"
    assert all(is_version_folder(n) for n in ("NineS_v1.6.0", "NineS_v1.5.1", "nines_V2.0.0"))
    assert not any(is_version_folder(n) for n in ("NineS", "nines", "NineS-old", "9S", "AI Agent", "~0,7"))
