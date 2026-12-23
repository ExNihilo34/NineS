"""The few things that are Windows' own: a title bar in NineS's color, sound, shortcuts and starting NineS.
Every function is safe to call elsewhere (it then does nothing and says so)."""
from __future__ import annotations

import ctypes
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)
WINDOWS = sys.platform == "win32"
TASK = "NineS Travel Companion"
NO_WINDOW = 0x08000000


def tint_title_bar(window_id: int, dark: bool, background: str, text: str) -> None:
    """Windows 11 draws the title bar itself; it only takes the colors from here (older Windows ignores them)."""
    if not WINDOWS:
        return

    def bgr(color: str) -> int:
        return int(color[5:7] + color[3:5] + color[1:3], 16)
    try:
        dwm = ctypes.windll.dwmapi
        for what, value in ((20, int(dark)), (35, bgr(background)), (36, bgr(text)), (34, bgr(background))):
            number = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(ctypes.c_void_p(window_id), what, ctypes.byref(number), 4)
    except (OSError, AttributeError, ValueError):
        logger.debug("The title bar keeps its own color", exc_info=True)


class Player:
    """Plays one short MP3 with the sound system Windows already has."""

    def __init__(self) -> None:
        self.file = ""

    def play(self, mp3: bytes) -> bool:
        if not WINDOWS or not mp3:
            return False
        self.stop()
        handle, self.file = tempfile.mkstemp(prefix="nines_", suffix=".mp3")
        with os.fdopen(handle, "wb") as f:
            f.write(mp3)
        send = ctypes.windll.winmm.mciSendStringW
        if send(f'open "{self.file}" type mpegvideo alias nines_voice', None, 0, None) != 0:
            self.stop()
            return False
        return send("play nines_voice from 0", None, 0, None) == 0

    def stop(self) -> None:
        if WINDOWS and self.file:
            ctypes.windll.winmm.mciSendStringW("close nines_voice", None, 0, None)
            try:
                os.unlink(self.file)
            except OSError:
                pass
            self.file = ""


def _powershell(script: str, **env: str) -> subprocess.CompletedProcess:
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                          timeout=60, creationflags=NO_WINDOW, env={**os.environ, **env})


def start_nines() -> str:
    """Runs the background task that already exists. "" when it worked, else the reason in plain words."""
    if not WINDOWS:
        return "NineS can only be started from here on Windows."
    try:
        done = _powershell("Start-ScheduledTask -TaskName $env:NINES_TASK -ErrorAction Stop", NINES_TASK=TASK)
    except (OSError, subprocess.SubprocessError):
        return "Windows didn't answer. Try again."
    if done.returncode != 0:
        return "NineS's background task isn't installed on this PC (install_service_windows.bat does that)."
    return ""


_SHORTCUT = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:NINES_LNK);"
             "$s.TargetPath=$env:NINES_EXE;$s.Arguments=$env:NINES_ARGS;$s.WorkingDirectory=$env:NINES_DIR;"
             "$s.IconLocation=$env:NINES_ICON;$s.Description='NineS, your travel companion';$s.Save()")


def make_shortcut(link: Path, exe: Path, args: str, folder: Path, icon: Path) -> bool:
    if not WINDOWS:
        return False
    try:
        done = _powershell(_SHORTCUT, NINES_LNK=str(link), NINES_EXE=str(exe), NINES_ARGS=args, NINES_DIR=str(folder),
                           NINES_ICON=str(icon))
        return done.returncode == 0 and link.is_file()
    except (OSError, subprocess.SubprocessError):
        return False


def desktop_folder() -> Path:
    """The real desktop (it may have been moved into OneDrive)."""
    if WINDOWS:
        try:
            done = _powershell("[Environment]::GetFolderPath('Desktop')")
            path = Path(done.stdout.strip())
            if done.stdout.strip() and path.is_dir():
                return path
        except (OSError, subprocess.SubprocessError):
            pass
    return Path.home() / "Desktop"


def safe_name(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", name).strip(". ")[:120] or "NineS.txt"
