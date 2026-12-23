"""Installs the NineS release this file belongs to, or takes it back out. One installer for every version
(2.0.0 on; before that each release shipped its own install_vXYZ.py). Standard library only.

How NineS picks its code: the file CURRENT in NineS's home folder names a version folder next to the home
folder (NineS_v2.0.0 beside NineS). The home folder's windows\\service_loop.ps1 starts run.py from that folder,
gives it the live .env and links its data, logs and proposals folders to the home ones, so switching versions
never moves or splits any data. Installing is therefore: check the new folder, zip a backup, point CURRENT at
it, restart, and watch the new folder's health.json. Taking it back is: CURRENT back, restart. The old
version's folder is never touched, and .env, data, logs and proposals are never read, copied or zipped.

    python tools/install_nines.py ready    <home>   the new folder is complete and every Python file compiles
    python tools/install_nines.py apply    <home>   backup zip, private overlay, launcher scripts, CURRENT -> new
    python tools/install_nines.py wait     <home>   up to 3 minutes for the new version's heartbeat
    python tools/install_nines.py rollback <home>   CURRENT (and the launcher scripts) back to what they were
    python tools/install_nines.py upgrade  <home>   all of it: ready, apply, restart, wait; goes back by itself
                                                    when the new version does not report in
    python tools/install_nines.py desktop  <home>   3.0.0: sets up the desktop program (its own environment
                                                    .venv-desk, about 250 MB, and the shortcut NineS.lnk)
    python tools/install_nines.py status   <home>   what runs now and what the last install did (read-only)

Two things are specific to the PC and are never part of a release:
  * <home>\\overlay\\  (optional) files laid over the new folder at install time, same relative paths. The
    author keeps the fleet's own copies of the shared files there (services/roundtable.py, services/partners.py),
    which must be byte-identical in every agent on that PC. Only names the release already has are accepted.
  * <home>\\.env       your keys and settings; see .env.example.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

RELEASE = Path(__file__).resolve().parent.parent          # the folder this installer was unpacked in
MEMO = "install_last.json"
OVERLAY_NOTE = "overlay_applied.json"                     # written into the release folder: which files were laid over
WAIT_SECONDS = 300          # a PC busy with other work can need minutes for a start
# The launcher scripts that live in the HOME folder (the scheduled task runs them from there). A release brings
# newer copies along; `apply` swaps them in after saving the old ones in the backup zip.
HOME_TOOLS = ("windows/service_loop.ps1", "windows/restart_nines.ps1", "windows/ops_status.ps1",
              "windows/open_nines.pyw")
PRIVATE_TOP = ("data", "logs", "proposals", ".venv", ".venv-desk", "_to_delete", "_backup_before_claude", "overlay", "backups")
VERSION_FOLDER = re.compile(r"^NineS_v(\d+)\.(\d+)\.(\d+)$")


class Stop(Exception):
    """A plain-word reason to stop; nothing was changed when it is raised."""


def stamp() -> str:
    return time.strftime("%Y-%m-%d_%H%M%S")


def release_version(rel: Path = RELEASE) -> str:
    try:
        text = (rel / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        raise Stop(f"{rel} has no VERSION file, so it is not a NineS release (2.0.0 or newer).")
    if not re.fullmatch(r"\d+\.\d+\.\d+", text):
        raise Stop(f"The VERSION file in {rel} does not hold a version number.")
    return text


def version_key(folder_name: str) -> tuple:
    m = VERSION_FOLDER.match(folder_name or "")
    return tuple(int(x) for x in m.groups()) if m else ()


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


def read_memo(home: Path) -> dict:
    try:
        memo = json.loads((home / MEMO).read_text(encoding="utf-8"))
        return memo if isinstance(memo, dict) else {}
    except (OSError, ValueError):
        return {}


def _private(name: str) -> bool:
    """True for anything that must never be copied or zipped: keys, travel data, logs."""
    parts = Path(name).parts
    if not parts or name.startswith(("/", "\\")) or ":" in name or ".." in parts:
        return True
    leaf = parts[-1].lower()
    return (parts[0].lower() in PRIVATE_TOP or (leaf.startswith(".env") and leaf != ".env.example")
            or leaf in ("health.json", OVERLAY_NOTE) or "__pycache__" in parts or leaf.endswith((".db", ".pyc")))


def overlaid(rel: Path) -> set:
    try:
        return set(json.loads((rel / OVERLAY_NOTE).read_text(encoding="utf-8"))["files"])
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def damaged_files(rel: Path) -> list:
    """Files listed in the release manifest that are missing or not what was tested (files this PC's overlay
    replaced on purpose are not counted)."""
    manifest = json.loads((rel / "docs" / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
    skip = overlaid(rel)
    bad = []
    for name, digest in manifest["files"].items():
        if name in skip:
            continue
        try:
            if hashlib.sha256((rel / name).read_bytes()).hexdigest() != digest:
                bad.append(name)
        except OSError:
            bad.append(name)
    return bad


def old_code_files(old: Path) -> list:
    """The old version's own program files (never .env, data, logs or proposals: a version folder holds a copy
    of the live .env and links to the live data, and none of that belongs in a zip)."""
    names = []
    try:
        listed = json.loads((old / "docs" / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))["files"]
        names = ["docs/RELEASE_MANIFEST.json"] + sorted(str(n) for n in listed)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    keep = []
    for name in names:
        if _private(name):
            continue
        path = old / name
        try:
            if path.is_file() and not path.is_symlink():
                keep.append(name)
        except OSError:
            pass
    return keep


def overlay_files(home: Path, rel: Path) -> list:
    """(relative name, source) for every file in <home>/overlay that replaces a file the release already has."""
    root = home / "overlay"
    out = []
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        name = path.relative_to(root).as_posix()
        if _private(name) or not (rel / name).is_file():
            continue                             # an overlay only replaces; it never adds a new file
        out.append((name, path))
    return out


def ready(home: Path, rel: Path = RELEASE) -> str:
    version = release_version(rel)
    new = f"NineS_v{version}"
    if not (home / "windows" / "service_loop.ps1").is_file() or not (home / "CURRENT").exists():
        raise Stop(f"{home} does not look like NineS's home folder (no CURRENT or windows\\service_loop.ps1).")
    if rel.name != new or rel.parent != home.parent:
        raise Stop(f"This release must sit next to the home folder as {home.parent / new} (it is at {rel}).")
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
    if now and now != new and not (home.parent / now / "run.py").is_file():
        raise Stop(f"The running version's folder {home.parent / now} is missing, so there would be nothing to go "
                   "back to. Nothing was changed.")
    if version_key(now) and version_key(now) > version_key(new):
        raise Stop(f"NineS already runs {now}, which is newer than {new}. Nothing was changed.")
    notes = advice(home, rel)
    tail = "".join(f"\nNote: {note}" for note in notes)
    return f"The new version is complete ({rel}), and NineS now runs {now or 'its home folder'}." + tail


def apply(home: Path, rel: Path = RELEASE) -> str:
    ready(home, rel)
    version = release_version(rel)
    new = f"NineS_v{version}"
    before = read_current(home)
    if before == new:
        return f"NineS is already set to {new}; nothing to change."
    spare = home.parent / "backups" / "NineS"
    spare.mkdir(parents=True, exist_ok=True)
    backup = spare / f"{before or 'NineS_home'}_before_v{version}_{stamp()}.zip"
    old = home.parent / before if before else None
    saved = 0
    tools_saved = []
    with zipfile.ZipFile(backup, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("CURRENT", "CHANGELOG.md"):
            if (home / name).is_file():
                z.write(home / name, name)
        for name in HOME_TOOLS:                 # the launcher scripts as they were, so rollback can put them back
            if (home / name).is_file():
                z.write(home / name, "home/" + name)
                tools_saved.append(name)
        for name in (old_code_files(old) if old else []):
            try:
                z.write(old / name, f"{before}/{name}")
                saved += 1
            except OSError:
                pass
    laid = []
    for name, source in overlay_files(home, rel):
        shutil.copyfile(source, rel / name)
        laid.append(name)
    (rel / OVERLAY_NOTE).write_text(json.dumps({"files": laid, "when": stamp()}, indent=1), encoding="utf-8")
    tools_changed = []
    for name in HOME_TOOLS:
        src, dst = rel / name, home / name
        if src.is_file() and (not dst.is_file() or src.read_bytes() != dst.read_bytes()):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            tools_changed.append(name)
    memo = {"installed": datetime.now(timezone.utc).isoformat(), "before": before, "now": new,
            "backup": str(backup), "backup_program_files": saved, "overlay": laid,
            "home_tools_saved": tools_saved, "home_tools_changed": tools_changed}
    (home / MEMO).write_text(json.dumps(memo, indent=1), encoding="utf-8")
    write_current(home, new)
    changelog(home, f"- v{version} | {time.strftime('%Y-%m-%d')} | install_nines | NineS {version} installed over "
                    f"{before or 'the home folder'} with tools/install_nines.py (backup {backup.name}).")
    extra = f"; {len(laid)} overlay file(s) laid over it" if laid else ""
    return (f"CURRENT now names {new} (it named {before or 'nothing'}). Backup: {backup} "
            f"({saved} program files of {before or 'the old version'}, plus CURRENT, CHANGELOG.md and the "
            f"launcher scripts){extra}")


def wait(home: Path, rel: Path = RELEASE, seconds: int = WAIT_SECONDS) -> str:
    """Healthy = the new folder's own health.json, written after the install, names the new version."""
    version = release_version(rel)
    try:
        since = datetime.fromisoformat(read_memo(home)["installed"])
    except (ValueError, KeyError, TypeError):
        since = datetime.now(timezone.utc)
    health = rel / "health.json"
    deadline = time.time() + seconds
    while True:
        try:
            beat = json.loads(health.read_text(encoding="utf-8"))
            if str(beat.get("version")) == version and datetime.fromisoformat(beat["ts"]) >= since:
                return f"NineS {version} is up and connected to Discord."
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if time.time() >= deadline:
            break
        time.sleep(5)
    raise Stop(f"NineS {version} did not report in within {max(1, seconds // 60)} minutes.")


def rollback(home: Path, rel: Path = RELEASE) -> str:
    version = release_version(rel)
    new = f"NineS_v{version}"
    now = read_current(home)
    memo = read_memo(home)
    before = memo.get("before")
    if memo.get("now") != new or not before:
        # No guessing: going "back" to the wrong version would be worse than staying where NineS is.
        if now != new:
            return f"NineS runs {now or 'its home folder'}, not {new}; nothing to change."
        raise Stop(f"I can't tell which version ran before {version}: the install note ({MEMO}) is missing or is "
                   "about another install. Nothing was changed. To go back by hand, write the old folder's name "
                   "(for example NineS_v1.6.2) into the file CURRENT and restart NineS.")
    if not (home.parent / before / "run.py").is_file():
        raise Stop(f"The old version's folder {home.parent / before} is missing; CURRENT was left as it is.")
    if now == before:
        return f"NineS already runs {before}; nothing to change."
    restored = []
    try:
        with zipfile.ZipFile(memo.get("backup", "")) as z:
            for name in memo.get("home_tools_changed") or []:
                if name in HOME_TOOLS and ("home/" + name) in z.namelist():
                    (home / name).write_bytes(z.read("home/" + name))
                    restored.append(name)
    except (OSError, zipfile.BadZipFile, KeyError):
        pass                                    # the newer launcher scripts also start the old version
    write_current(home, before)
    try:
        (home / MEMO).replace(home / MEMO.replace(".json", f".rolled_back_{stamp()}.json"))
    except OSError:
        pass
    changelog(home, f"- rollback | {time.strftime('%Y-%m-%d')} | NineS back to {before} (from {now}) with "
                    f"tools/install_nines.py rollback. The {version} folder was left in place.")
    tail = f" Launcher scripts put back: {', '.join(restored)}." if restored else ""
    return f"CURRENT names {before} again (it named {now}).{tail}"


def restart(home: Path, full: bool = False) -> str:
    """Restart NineS with the home folder's own script (Windows). `full` restarts the whole background task,
    which is needed when the loop script itself changed."""
    script = home / "windows" / "restart_nines.ps1"
    if sys.platform != "win32" or not script.is_file():
        return "Restart NineS yourself now (this is not Windows, or the restart script is missing)."
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    if full:
        cmd.append("-Full")
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    lines = (done.stdout or "").strip().splitlines()
    return lines[-1] if lines else f"The restart script ended with code {done.returncode}."


def upgrade(home: Path, rel: Path = RELEASE) -> str:
    """ready, apply, restart, wait; when the new version does not report in: rollback and restart again."""
    out = [apply(home, rel)]
    if "nothing to change" in out[0]:
        return out[0]
    full = "windows/service_loop.ps1" in (read_memo(home).get("home_tools_changed") or [])
    out.append(restart(home, full))
    try:
        out.append(wait(home, rel))
    except Stop as exc:
        back = rollback(home, rel)
        again = restart(home, True)
        raise Stop(f"{exc} Went back: {back} {again}")
    return "\n".join(out)


def desktop(home: Path, rel: Path = RELEASE) -> str:
    """The desktop program's own environment and a shortcut in the home folder. Safe to run again. NineS itself does
    not need it, and it never touches NineS's environment (.venv)."""
    if sys.platform != "win32":
        raise Stop("The desktop program's set-up is for Windows. Elsewhere: pip install -r requirements-desktop.txt, "
                   "then python -m desktop --home <home>.")
    if not (rel / "desktop" / "__main__.py").is_file():
        raise Stop(f"This release ({rel.name}) has no desktop program.")
    folder = home / ".venv-desk"
    python = folder / "Scripts" / "python.exe"
    if not python.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(folder)], check=True, timeout=300)
    if subprocess.run([str(python), "-c", "import PySide6.QtQuick, segno"], capture_output=True, timeout=120).returncode != 0:
        done = subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r",
                               str(rel / "requirements-desktop.txt")], capture_output=True, text=True, timeout=1200)
        if done.returncode != 0:
            raise Stop("The desktop program's parts could not be installed: " + ((done.stderr or "").strip().splitlines() or ["no reason given"])[-1])
    launcher = home / "windows" / "open_nines.pyw"
    if not launcher.is_file():
        shutil.copyfile(rel / "windows" / "open_nines.pyw", launcher)
    icon = home / "windows" / "nines.ico"           # a copy in the home folder: version folders come and go
    shutil.copyfile(rel / "desktop" / "assets" / "nines.ico", icon)
    sys.path.insert(0, str(rel))
    from desktop import native
    if not native.make_shortcut(home / "NineS.lnk", folder / "Scripts" / "pythonw.exe", f'"{launcher}"', home, icon):
        raise Stop("Everything is installed, but Windows did not make the shortcut.")
    return f"The desktop program is ready. Open it with {home / 'NineS.lnk'}"


def env_names(home: Path) -> set:
    """The NAMES of the settings in the home folder's .env that have a value. Values are never kept."""
    names = set()
    try:
        for line in (home / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                name, _, value = line.partition("=")
                if value.strip().strip("\"'"):
                    names.add(name.strip())
    except OSError:
        pass
    return names


ADVICE = (       # (settings that must all have a value, what is lost without them)
    (("DISCORD_BOT_TOKEN",), "NineS cannot sign in to Discord"),
    (("DISCORD_DEFAULT_USER_ID",), "NineS does not know who its owner is and will refuse to start"),
    (("HOME_LAT", "HOME_LON"), "NineS cannot tell when you are away from home, so the out-of-town note and "
                               "the away-from-home morning briefs and evening digests stay off"),
    (("TRACKER_SECRET_TOKEN",), "the phone's location link and the status page have no private token"),
)


def advice(home: Path, rel: Path = RELEASE) -> list:
    """2.9.0: things worth knowing before an install, in plain words. Never stops an install."""
    notes = []
    have = env_names(home)
    if "DISCORD_TOKEN" in have:
        have.add("DISCORD_BOT_TOKEN")       # the older name still works
    if not (home / ".env").is_file():
        notes.append("There is no .env in the home folder: copy .env.example to .env and fill it in.")
    else:
        for names, loss in ADVICE:
            missing = [n for n in names if n not in have]
            if missing:
                notes.append(f"{' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} not set in .env: {loss}.")
    now = read_current(home)
    old = home.parent / now if now else None
    if old and old.is_dir() and old != rel:
        for name in ("services/roundtable.py", "services/partners.py"):
            a, b, o = old / name, rel / name, home / "overlay" / name
            try:
                differs = a.is_file() and b.is_file() and a.read_bytes() != b.read_bytes()
            except OSError:
                differs = False
            if differs and not o.is_file():
                notes.append(f"{name} differs from the running version's and there is no overlay\\{name.replace('/', chr(92))}: "
                             "if other agents on this PC share that file, copy the running one into the overlay folder first.")
    return notes


def status(home: Path, rel: Path = RELEASE) -> str:
    now = read_current(home)
    memo = read_memo(home)
    lines = [f"NineS runs: {now or 'its home folder (no CURRENT file)'}"]
    try:
        beat = json.loads(((home.parent / now) if now else home).joinpath("health.json").read_text(encoding="utf-8"))
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(beat["ts"])).total_seconds()
        lines.append(f"Heartbeat: version {beat.get('version')}, {int(age)} seconds ago"
                     + ("" if age < 180 else "  (STALE: NineS may be down)"))
    except (OSError, ValueError, KeyError, TypeError):
        lines.append("Heartbeat: none found")
    if memo:
        lines.append(f"Last install: {memo.get('now')} over {memo.get('before')} at {memo.get('installed')}")
        lines.append(f"Backup: {memo.get('backup')}")
    lines.append(f"This installer belongs to: NineS_v{release_version(rel)}")
    lines += [f"Note: {note}" for note in advice(home, rel)]
    return "\n".join(lines)


COMMANDS = {"ready": ready, "apply": apply, "wait": wait, "rollback": rollback, "upgrade": upgrade,
            "status": status, "desktop": desktop}


def main(argv: list) -> int:
    if len(argv) != 3 or argv[1] not in COMMANDS:
        print(__doc__)
        return 2
    home = Path(argv[2]).resolve()
    try:
        print(COMMANDS[argv[1]](home))
        return 0
    except Stop as exc:
        print("STOPPED: " + str(exc))
        return 1
    except Exception as exc:                    # never a traceback full of paths; the reason in one line
        print(f"STOPPED: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
