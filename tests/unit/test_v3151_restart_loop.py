"""NineS 3.15.1: the restart loop waits for NineS only, not for the ssh connection NineS leaves behind."""
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

LOOP = Path(__file__).resolve().parents[2] / "windows" / "service_loop.ps1"


def test_the_loop_does_not_wait_for_the_whole_family():
    code = re.sub(r"#.*", "", LOOP.read_text(encoding="ascii"))
    start = code[code.index("Start-Process -FilePath $Py"):]
    assert "-Wait" not in start.split("$StdErr")[0] and "$p.WaitForExit()" in start and "$p.Handle" in start


@pytest.mark.skipif(sys.platform != "win32" or not shutil.which("powershell"), reason="needs Windows")
def test_a_child_that_lives_on_does_not_stop_the_loop(tmp_path):
    (tmp_path / "windows").mkdir()
    (tmp_path / "run.py").write_text(
        "import subprocess, sys\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(25)'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, "
        "stderr=subprocess.DEVNULL, creationflags=0x08000000)\nsys.exit(7)\n", encoding="utf-8")
    code = re.sub(r"(?m)^\$Py = .*$", lambda _: f'$Py = "{sys.executable}"', LOOP.read_text(encoding="ascii"))
    (tmp_path / "windows" / "service_loop.ps1").write_text(code.replace("-Seconds 10", "-Seconds 1"), encoding="ascii")
    loop = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp_path / "windows" / "service_loop.ps1")],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    log, end = tmp_path / "logs" / "service.err.log", time.time() + 20

    def exits():
        try:
            return log.read_text(errors="replace").count("exited with code 7")
        except (FileNotFoundError, PermissionError):              # not there yet, or PowerShell is writing the line right now
            return 0
    try:
        seen = exits()
        while time.time() < end and seen < 2:
            time.sleep(0.3)
            seen = exits()
        assert seen >= 2
    finally:
        loop.kill()
