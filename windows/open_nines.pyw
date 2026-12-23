"""Opens the NineS window. Lives in the home folder's windows\\ (tools/install_nines.py puts it there), so the shortcut
keeps working across updates: it reads CURRENT and starts that version's desktop program.
Run by .venv-desk\\Scripts\\pythonw.exe. Standard library only."""
import ctypes
import os
import subprocess
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent


def program_folder(home: Path) -> Path:
    try:
        name = (home / "CURRENT").read_text(encoding="utf-8").strip()
    except OSError:
        name = ""
    folder = home.parent / name if name and "/" not in name and "\\" not in name and ".." not in name else home
    return folder if (folder / "run.py").is_file() else home


def say(text: str) -> None:
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, text, "NineS", 0x40)
    else:
        print(text)


def main() -> int:
    folder = program_folder(HOME)
    python = HOME / ".venv-desk" / "Scripts" / "pythonw.exe"
    if not (folder / "desktop" / "__main__.py").is_file():
        say(f"The NineS version that is installed now ({folder.name}) has no desktop program. It came with 3.0.0.")
        return 1
    if not python.is_file():
        say("The desktop program's parts are not installed yet. In a terminal, run:\n\n"
            f'"{HOME}\\.venv\\Scripts\\python.exe" "{folder}\\tools\\install_nines.py" desktop "{HOME}"')
        return 1
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    subprocess.Popen([str(python), "-m", "desktop", "--home", str(HOME)], cwd=str(folder), env=env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
