"""NineS 2.4.0: windows/ops_status.ps1 says the verdict first and stays read-only. The script itself needs
Windows, so these tests read its text (and parse it with PowerShell where there is one)."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "windows" / "ops_status.ps1"
TEXT = SCRIPT.read_text(encoding="utf-8")


def test_every_powershell_script_is_plain_ascii():
    """Windows PowerShell 5.1 reads a script without a byte-order mark as ANSI: one curly quote or dash breaks it."""
    for path in sorted((ROOT / "windows").glob("*.ps1")):
        odd = [ch for ch in path.read_text(encoding="utf-8") if ord(ch) > 127]
        assert not odd, f"{path.name} has non-ASCII characters: {odd[:5]}"


def test_the_status_script_changes_nothing():
    for verb in ("Stop-Process", "Start-ScheduledTask", "Stop-ScheduledTask", "Set-Content", "Add-Content",
                 "Remove-Item", "Out-File", "Copy-Item", "Move-Item", "New-Item", "Restart-"):
        assert verb not in TEXT, f"ops_status.ps1 must stay read-only ({verb})"


def test_the_verdict_comes_before_the_details_and_the_logs():
    headline = TEXT.index("NineS is OK.")
    assert headline < TEXT.index("What to do:") < TEXT.index("function Show-Tail")
    assert "[switch]$Brief" in TEXT and "NineS needs attention." in TEXT
    assert TEXT.index("if ($Brief) { exit") < TEXT.index("function Show-Tail")       # -Brief stops before the logs


def test_it_only_counts_this_installs_own_processes():
    assert ".venv" in TEXT and "ExecutablePath.StartsWith($venv" in TEXT
    assert "windows\\service_loop.ps1" in TEXT


def test_secrets_are_still_hidden_in_the_log_lines():
    assert "[hidden]" in TEXT and "[hidden-token]" in TEXT and "sk-ant-" in TEXT and "AIza" in TEXT
    pattern = re.compile(r'(?i)(token|key|secret|password)(["\':= ]+)[^\s"\'&,]+')
    assert pattern.sub(r"\1\2[hidden]", "GET /api/location?token=abc123 ok") == "GET /api/location?token=[hidden] ok"


def test_every_problem_comes_with_advice():
    problems = re.findall(r'Add-Check "PROBLEM" "[^"]+" "[^"]+"( "[^"]+")?', TEXT)
    assert len(problems) >= 5 and all(problems), "each PROBLEM line needs a 'what to do' sentence"


@pytest.mark.skipif(shutil.which("powershell") is None and shutil.which("pwsh") is None, reason="no PowerShell here")
def test_the_scripts_parse():
    shell = shutil.which("pwsh") or shutil.which("powershell")
    for path in sorted((ROOT / "windows").glob("*.ps1")):
        code = ("$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$e); "
                "if ($e.Count) { $e | ForEach-Object { $_.Message }; exit 1 }" % str(path).replace("'", "''"))
        done = subprocess.run([shell, "-NoProfile", "-Command", code], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, f"{path.name}: {done.stdout}{done.stderr}"
