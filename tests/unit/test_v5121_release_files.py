"""5.12.1: a release lists the checksums a fresh copy from git really has."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))


def test_files_with_other_line_ends_than_git_gives_out_stop_a_release(tmp_path, monkeypatch):
    import make_release

    def git(*words):
        subprocess.run(["git", "-C", str(tmp_path), *words], check=True, capture_output=True)
    try:
        git("init", "-q")
    except OSError:
        pytest.skip("git is not here")
    (tmp_path / ".gitattributes").write_bytes(b"* text=auto eol=lf\n*.bat text eol=crlf\n")
    (tmp_path / "VERSION").write_bytes(b"9.9.9\n")
    (tmp_path / "good.py").write_bytes(b"a = 1\n")
    (tmp_path / "start.bat").write_bytes(b"echo\r\n")
    git("add", "-A")
    monkeypatch.setattr(make_release, "ROOT", tmp_path)
    assert make_release.other_endings() == [] and "good.py" in make_release.build()["files"]
    (tmp_path / "good.py").write_bytes(b"a = 1\r\n")
    (tmp_path / "start.bat").write_bytes(b"echo\n")
    assert sorted(make_release.other_endings()) == ["good.py", "start.bat"]
    with pytest.raises(SystemExit, match="line ends"):
        make_release.build()
