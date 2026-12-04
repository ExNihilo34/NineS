"""Installs NineS 1.6.0 next to the version that is running (1.5.1, 1.5.0 or 1.4.0), or takes it back out. Run by
Install_NineS_v1.6.0.bat and Rollback_NineS_from_v1.6.0.bat (in C:\\AI Agent\\NineS); standard library only.

1.6.0 contains everything 1.5.0 and 1.5.1 have (the meeting-room seat, and Smith at the table: the shared
roundtable.py and partners.py are revision 3), so it installs straight over any of them. It never touches .env:
the Smith entry on AGENT_PEERS that the 1.5.1 installer added stays as it is.

How NineS picks its code (unchanged, see the home folder's windows\\service_loop.ps1): the file CURRENT in
C:\\AI Agent\\NineS names a version folder next to it. The loop gives that folder the live .env and links its data,
logs and proposals folders to the home ones, so switching versions never moves or splits any data. So installing
is: check the new folder, back up, write CURRENT, restart, and watch the new folder's health.json. Taking it back
is: CURRENT back to the old folder, restart. The old version's folder is never touched.

    python install_v160.py ready    <home>    the new folder is complete and every Python file compiles
    python install_v160.py apply    <home>    zipped backup (the old program, CURRENT, CHANGELOG.md; never .env or
                                              data), CURRENT -> NineS_v1.6.0, a line in CHANGELOG.md
    python install_v160.py wait     <home>    up to 3 minutes for 1.6.0's heartbeat after the restart
    python install_v160.py rollback <home>    CURRENT back to what it was before (as noted at install time)
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.6.0"
NEW = "NineS_v1.6.0"
BEFORE = ("NineS_v1.4.0", "NineS_v1.5.0", "NineS_v1.5.1")    # the versions this installer was made to replace
MEMO = "install_v1.6.0.json"
WAIT_SECONDS = 180


class Stop(Exception):
    """A plain-word reason to stop; nothing was changed when it is raised."""


def stamp() -> str:
    return time.strftime("%Y-%m-%d_%H%M%S")


def release_of(home: Path) -> Path:
    return home.parent / NEW


def read_current(home: Path) -> str:
    try:
        return (home / "CURRENT").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_current(home: Path, name: str) -> None:
    tmp = home / "CURRENT.tmp"
    tmp.write_text(name, encoding="utf-8")
    tmp.replace(home / "CURRENT")


def changelog(home: Path, text: str) -> None:
    try:
        with open(home / "CHANGELOG.md", "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass                                    # a log line is never a reason to fail


def damaged_files(rel: Path) -> list:
    """Files listed in the release manifest that are missing or not what was tested."""
    manifest = json.loads((rel / "docs" / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
    bad = []
    for name, digest in manifest["files"].items():
        path = rel / name
        try:
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                bad.append(name)
        except OSError:
            bad.append(name)
    return bad


def old_code_files(old: Path) -> list:
    """The old version's own program files, as its release list names them. Never .env, data, logs or proposals:
    a version folder holds a copy of the live .env and links to the live data, and none of that belongs in a zip."""
    try:
        listed = json.loads((old / "docs" / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))["files"]
        names = ["docs/RELEASE_MANIFEST.json"] + sorted(str(n) for n in listed)
    except (OSError, ValueError, KeyError, TypeError):
        return []
    keep = []
    for name in names:
        parts = Path(name).parts
        if (not parts or name.startswith(("/", "\\")) or ":" in name or ".." in parts
                or parts[0].lower() in ("data", "logs", "proposals", ".venv")
                or (parts[-1].lower().startswith(".env") and parts[-1] != ".env.example")):
            continue
        path = old / name
        try:
            if path.is_file() and not path.is_symlink():
                keep.append(name)
        except OSError:
            pass
    return keep


def ready(home: Path) -> str:
    rel = release_of(home)
    if not (home / "windows" / "service_loop.ps1").is_file() or not (home / "CURRENT").exists():
        raise Stop(f"{home} does not look like NineS's home folder (no CURRENT or windows\\service_loop.ps1).")
    if not (rel / "run.py").is_file():
        raise Stop(f"The new version is not unpacked at {rel}.")
    try:
        bad = damaged_files(rel)
    except (OSError, ValueError, KeyError):
        raise Stop("The new version's file list (docs\\RELEASE_MANIFEST.json) could not be read.")
    if bad:
        raise Stop("These files of the new version are missing or damaged: " + ", ".join(bad[:8]))
    for path in sorted(rel.rglob("*.py")):     # compile only: nothing is run and nothing is written
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except (SyntaxError, UnicodeDecodeError, ValueError) as exc:
            raise Stop(f"{path.relative_to(rel)} does not compile on this PC's Python ({type(exc).__name__}).")
    now = read_current(home)
    if now not in BEFORE + (NEW,):
        raise Stop(f"CURRENT names '{now or 'nothing'}', not {' or '.join(BEFORE)}; this installer was made for "
                   "those. Nothing was changed.")
    if now != NEW and not (home.parent / now / "run.py").is_file():
        raise Stop(f"The running version's folder {home.parent / now} is missing, so there would be nothing to go "
                   "back to. Nothing was changed.")
    return f"The new version is complete ({rel}), and NineS now runs {now}."


def apply(home: Path) -> str:
    ready(home)
    before = read_current(home)
    if before == NEW:
        return f"NineS is already set to {NEW}; nothing to change."
    folder = home / "_backup_before_claude" / f"install_v{VERSION}_{stamp()}"
    folder.mkdir(parents=True, exist_ok=True)
    backup = folder / f"{before}_before_v{VERSION}.zip"
    old = home.parent / before
    saved = 0
    with zipfile.ZipFile(backup, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("CURRENT", "CHANGELOG.md"):
            if (home / name).is_file():
                z.write(home / name, name)
        for name in old_code_files(old):        # the old program too, so the zip alone can bring it back
            try:
                z.write(old / name, f"{before}/{name}")
                saved += 1
            except OSError:
                pass
    spare = home.parent / "backups" / "NineS"
    if spare.is_dir():
        try:
            (spare / backup.name.replace(".zip", f"_{stamp()}.zip")).write_bytes(backup.read_bytes())
        except OSError:
            pass
    memo = {"installed": datetime.now(timezone.utc).isoformat(), "before": before, "now": NEW, "backup": str(backup),
            "backup_program_files": saved}
    (home / MEMO).write_text(json.dumps(memo, indent=1), encoding="utf-8")
    write_current(home, NEW)
    changelog(home, f"- v{VERSION} | {time.strftime('%Y-%m-%d')} | claude-code-20261129 | NineS {VERSION}: a planner for "
                    "future trips (many saved trips, /trip, countdown heads-ups) and answers about places away from "
                    "where the phone is (chat, /nearby place, /briefing place, past visits); built on 1.5.1 "
                    f"(meeting-room seat, Smith at the table). Installed over {before} with tools/install_v160.py.")
    return (f"CURRENT now names {NEW} (it named {before}). Backup: {backup} "
            f"({saved} program files of {before}, plus CURRENT and CHANGELOG.md)")


def wait(home: Path) -> str:
    """Healthy = 1.6.0's own health.json, written after the install, says 1.6.0."""
    try:
        since = datetime.fromisoformat(json.loads((home / MEMO).read_text(encoding="utf-8"))["installed"])
    except (OSError, ValueError, KeyError):
        since = datetime.now(timezone.utc)
    health = release_of(home) / "health.json"
    deadline = time.time() + WAIT_SECONDS
    while True:
        try:
            beat = json.loads(health.read_text(encoding="utf-8"))
            if str(beat.get("version")) == VERSION and datetime.fromisoformat(beat["ts"]) >= since:
                return f"NineS {VERSION} is up and connected to Discord."
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if time.time() >= deadline:
            break
        time.sleep(5)
    raise Stop(f"NineS {VERSION} did not report in within {WAIT_SECONDS // 60} minutes.")


def rollback(home: Path) -> str:
    now = read_current(home)
    try:
        before = json.loads((home / MEMO).read_text(encoding="utf-8")).get("before")
    except (OSError, ValueError, AttributeError):
        before = None
    if before not in BEFORE:
        # No guessing: going "back" to the wrong version would be worse than staying where NineS is.
        if now != NEW:
            return f"NineS runs {now or 'nothing'}, not {NEW}; nothing to change."
        raise Stop(f"I can't tell which version ran before {VERSION}: the install note ({MEMO}) is missing or "
                   "unreadable. Nothing was changed. To go back by hand, write the old folder's name (for example "
                   "NineS_v1.5.1) into the file CURRENT and restart NineS.")
    if not (home.parent / before / "run.py").is_file():
        raise Stop(f"The old version's folder {home.parent / before} is missing; CURRENT was left as it is.")
    if now == before:
        return f"NineS already runs {before}; nothing to change."
    write_current(home, before)
    try:
        (home / MEMO).replace(home / MEMO.replace(".json", f".rolled_back_{stamp()}.json"))
    except OSError:
        pass
    changelog(home, f"- rollback | {time.strftime('%Y-%m-%d')} | NineS back to {before} (from {now}) with "
                    f"tools/install_v160.py rollback. The {VERSION} folder was left in place.")
    return f"CURRENT names {before} again (it named {now})."


def main(argv: list) -> int:
    if len(argv) != 3 or argv[1] not in ("ready", "apply", "wait", "rollback"):
        print(__doc__)
        return 2
    home = Path(argv[2]).resolve()
    try:
        print({"ready": ready, "apply": apply, "wait": wait, "rollback": rollback}[argv[1]](home))
        return 0
    except Stop as exc:
        print("STOPPED: " + str(exc))
        return 1
    except Exception as exc:                    # never a traceback full of paths for Owner; the reason in one line
        print(f"STOPPED: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
