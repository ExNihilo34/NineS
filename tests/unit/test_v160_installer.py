"""NineS 1.6.0: tools/install_v160.py on a stand-in "C:\\AI Agent" folder (home, the old folders and 1.6.0).

1.6.0 installs over a running 1.4.0 (the live case: 1.5.0 was built but never switched on) or over 1.5.0."""

from __future__ import annotations

import importlib.util
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("install_v160", ROOT / "tools" / "install_v160.py")
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "data", "logs", "proposals", ".pytest_cache", ".git",
                                "health.json", ".env", "_to_delete")


@pytest.fixture
def fleet(tmp_path):
    home = tmp_path / "NineS"
    (home / "windows").mkdir(parents=True)
    (home / "windows" / "service_loop.ps1").write_text("# loop", encoding="utf-8")
    (home / "CURRENT").write_text("NineS_v1.4.0", encoding="utf-8")
    (home / "CHANGELOG.md").write_text("- v1.4.0 | 2026-11-20 | ...\n", encoding="utf-8")
    (home / ".env").write_text("SECRET=never-copied-by-the-installer", encoding="utf-8")
    for old in ("NineS_v1.4.0", "NineS_v1.5.0", "NineS_v1.5.1"):
        (tmp_path / old).mkdir()
        (tmp_path / old / "run.py").write_text(f"# {old}", encoding="utf-8")
    shutil.copytree(ROOT, tmp_path / "NineS_v1.6.0", ignore=IGNORE)
    _write_manifest(tmp_path / "NineS_v1.6.0")
    (tmp_path / "backups" / "NineS").mkdir(parents=True)
    return home


def _write_manifest(rel: Path) -> None:
    """The manifest of the copy under test (the shipped one is written when the release is packed)."""
    import hashlib
    files = {p.relative_to(rel).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(rel.rglob("*")) if p.is_file() and p.name != "RELEASE_MANIFEST.json"}
    (rel / "docs" / "RELEASE_MANIFEST.json").write_text(json.dumps({"version": "1.6.0", "files": files}),
                                                        encoding="utf-8")


def _beat(home, version="1.6.0", when=None):
    when = when or datetime.now(timezone.utc)
    (home.parent / "NineS_v1.6.0" / "health.json").write_text(
        json.dumps({"ts": when.isoformat(), "version": version}), encoding="utf-8")


def test_ready_apply_wait_and_rollback_over_140(fleet):
    home = fleet
    assert "NineS now runs NineS_v1.4.0" in inst.ready(home)
    out = inst.apply(home)
    assert (home / "CURRENT").read_text() == "NineS_v1.6.0" and "it named NineS_v1.4.0" in out
    memo = json.loads((home / inst.MEMO).read_text())
    assert memo["before"] == "NineS_v1.4.0" and memo["now"] == "NineS_v1.6.0"
    with zipfile.ZipFile(memo["backup"]) as z:
        assert sorted(z.namelist()) == ["CHANGELOG.md", "CURRENT"]
        assert z.read("CURRENT") == b"NineS_v1.4.0"
    assert list((home.parent / "backups" / "NineS").glob("NineS_v1.4.0_before_v1.6.0_*.zip"))
    assert "v1.6.0" in (home / "CHANGELOG.md").read_text()
    _beat(home)
    assert "is up" in inst.wait(home)
    assert "names NineS_v1.4.0 again" in inst.rollback(home)
    assert (home / "CURRENT").read_text() == "NineS_v1.4.0"
    assert not (home / inst.MEMO).exists() and list(home.glob("install_v1.6.0.rolled_back_*.json"))
    assert (home.parent / "NineS_v1.6.0" / "run.py").exists()          # nothing deleted
    assert (home / ".env").read_text() == "SECRET=never-copied-by-the-installer"
    assert inst.apply(home).startswith("CURRENT now names")             # can be installed again


def test_it_also_installs_over_150_and_rolls_back_to_150(fleet):
    (fleet / "CURRENT").write_text("NineS_v1.5.0", encoding="utf-8")
    assert "it named NineS_v1.5.0" in inst.apply(fleet)
    assert list((fleet.parent / "backups" / "NineS").glob("NineS_v1.5.0_before_v1.6.0_*.zip"))
    assert "names NineS_v1.5.0 again" in inst.rollback(fleet)
    assert (fleet / "CURRENT").read_text() == "NineS_v1.5.0"


def test_it_installs_over_151_never_touches_env_and_rolls_back_to_151(fleet):
    """What Owner's PC runs on 2026-11-29: 1.5.1, with Smith on AGENT_PEERS in .env."""
    (fleet / "CURRENT").write_text("NineS_v1.5.1", encoding="utf-8")
    (fleet / ".env").write_text("AGENT_PEERS=Zapp=1,NineS=2,Key=3,Meowth=4,Smith=5\n", encoding="utf-8")
    assert "NineS now runs NineS_v1.5.1" in inst.ready(fleet)
    assert "it named NineS_v1.5.1" in inst.apply(fleet)
    assert json.loads((fleet / inst.MEMO).read_text())["before"] == "NineS_v1.5.1"
    assert list((fleet.parent / "backups" / "NineS").glob("NineS_v1.5.1_before_v1.6.0_*.zip"))
    assert "names NineS_v1.5.1 again" in inst.rollback(fleet)
    assert (fleet / "CURRENT").read_text() == "NineS_v1.5.1"
    assert (fleet / ".env").read_text() == "AGENT_PEERS=Zapp=1,NineS=2,Key=3,Meowth=4,Smith=5\n"


def test_an_old_heartbeat_is_not_a_healthy_start(fleet, monkeypatch):
    inst.apply(fleet)
    _beat(fleet, when=datetime(2026, 11, 1, tzinfo=timezone.utc))
    monkeypatch.setattr(inst, "WAIT_SECONDS", 0)
    with pytest.raises(inst.Stop):
        inst.wait(fleet)
    _beat(fleet, version="1.5.0")
    with pytest.raises(inst.Stop):
        inst.wait(fleet)
    _beat(fleet)                                                         # a fresh 1.6.0 beat counts even with no time left
    assert "is up" in inst.wait(fleet)


def test_a_damaged_new_folder_changes_nothing(fleet):
    (fleet.parent / "NineS_v1.6.0" / "services" / "trip.py").write_text("broken", encoding="utf-8")
    with pytest.raises(inst.Stop, match="missing or damaged"):
        inst.apply(fleet)
    assert (fleet / "CURRENT").read_text() == "NineS_v1.4.0" and not (fleet / inst.MEMO).exists()


def test_an_unexpected_current_version_changes_nothing(fleet):
    (fleet / "CURRENT").write_text("NineS_v1.3.1", encoding="utf-8")
    with pytest.raises(inst.Stop, match="NineS_v1.4.0 or NineS_v1.5.0"):
        inst.apply(fleet)
    assert (fleet / "CURRENT").read_text() == "NineS_v1.3.1"


def test_no_install_when_there_would_be_nothing_to_go_back_to(fleet):
    shutil.move(str(fleet.parent / "NineS_v1.4.0"), str(fleet.parent / "elsewhere"))
    with pytest.raises(inst.Stop, match="nothing to go"):
        inst.apply(fleet)
    assert (fleet / "CURRENT").read_text() == "NineS_v1.4.0"


def test_wrong_folder_and_twice(fleet, tmp_path):
    with pytest.raises(inst.Stop, match="home folder"):
        inst.ready(tmp_path / "NineS_v1.4.0")
    inst.apply(fleet)
    assert "already set" in inst.apply(fleet)


def test_rollback_without_the_old_folder_leaves_current(fleet):
    inst.apply(fleet)
    shutil.move(str(fleet.parent / "NineS_v1.4.0"), str(fleet.parent / "elsewhere"))
    with pytest.raises(inst.Stop, match="missing"):
        inst.rollback(fleet)
    assert (fleet / "CURRENT").read_text() == "NineS_v1.6.0"


def test_rollback_never_goes_to_a_version_the_memo_made_up(fleet):
    inst.apply(fleet)
    memo = json.loads((fleet / inst.MEMO).read_text())
    memo["before"] = "..\\somewhere-else"
    (fleet / inst.MEMO).write_text(json.dumps(memo), encoding="utf-8")
    with pytest.raises(inst.Stop, match="can't tell which version"):
        inst.rollback(fleet)
    assert (fleet / "CURRENT").read_text() == "NineS_v1.6.0"


def test_rollback_without_the_install_note_guesses_nothing(fleet):
    (fleet / "CURRENT").write_text("NineS_v1.5.1", encoding="utf-8")
    assert "nothing to change" in inst.rollback(fleet)           # 1.6.0 is not running: nothing to take back
    inst.apply(fleet)
    (fleet / inst.MEMO).unlink()
    with pytest.raises(inst.Stop, match="can't tell which version"):
        inst.rollback(fleet)                                     # never a silent drop to 1.4.0
    assert (fleet / "CURRENT").read_text() == "NineS_v1.6.0"


def test_main_says_stopped_in_one_line(fleet, capsys):
    (fleet / "CURRENT").write_text("NineS_v1.3.1", encoding="utf-8")
    assert inst.main(["x", "apply", str(fleet)]) == 1
    assert capsys.readouterr().out.startswith("STOPPED: ")


def test_the_backup_zip_holds_the_old_program_but_never_env_data_or_logs(fleet):
    """The zip alone can bring the old version back. A version folder also holds a copy of the live .env and links
    to the live data and logs: none of that may end up in a zip, whatever the old file list says."""
    old = fleet.parent / "NineS_v1.5.1"
    (fleet / "CURRENT").write_text("NineS_v1.5.1", encoding="utf-8")
    for name, text in {"bot.py": "# bot", "services/trip.py": "# trip", ".env.example": "KEY=", ".env": "SECRET=live",
                       "data/trips.json": "SECRET trips", "logs/nines.log": "SECRET log",
                       "docs/CHANGES_1.5.1.md": "notes"}.items():
        (old / name).parent.mkdir(parents=True, exist_ok=True)
        (old / name).write_text(text, encoding="utf-8")
    listed = ["run.py", "bot.py", "services/trip.py", ".env.example", "docs/CHANGES_1.5.1.md", "gone.py", ".env",
              "data/trips.json", "logs/nines.log", "../NineS/.env", "/etc/passwd", "C:/Users/x/.env", "sub/.env.local"]
    (old / "docs" / "RELEASE_MANIFEST.json").write_text(json.dumps({"files": {n: "x" for n in listed}}),
                                                        encoding="utf-8")
    out = inst.apply(fleet)
    memo = json.loads((fleet / inst.MEMO).read_text())
    kept = ["run.py", "bot.py", "services/trip.py", ".env.example", "docs/CHANGES_1.5.1.md",
            "docs/RELEASE_MANIFEST.json"]
    with zipfile.ZipFile(memo["backup"]) as z:
        assert sorted(z.namelist()) == sorted(["CURRENT", "CHANGELOG.md"] + ["NineS_v1.5.1/" + n for n in kept])
        assert not any(b"SECRET" in z.read(n) for n in z.namelist())
        assert z.read("NineS_v1.5.1/bot.py") == b"# bot"
    assert memo["backup_program_files"] == 6 and "6 program files of NineS_v1.5.1" in out
    spare = list((fleet.parent / "backups" / "NineS").glob("NineS_v1.5.1_before_v1.6.0_*.zip"))
    with zipfile.ZipFile(spare[0]) as z:                                # the copy in the backups folder is the same
        assert "NineS_v1.5.1/services/trip.py" in z.namelist() and "NineS_v1.5.1/.env" not in z.namelist()


def test_an_unreadable_old_file_list_still_installs_with_the_small_backup(fleet):
    old = fleet.parent / "NineS_v1.5.1"
    (fleet / "CURRENT").write_text("NineS_v1.5.1", encoding="utf-8")
    (old / "docs").mkdir()
    (old / "docs" / "RELEASE_MANIFEST.json").write_text("not json", encoding="utf-8")
    assert "0 program files" in inst.apply(fleet)
    memo = json.loads((fleet / inst.MEMO).read_text())
    with zipfile.ZipFile(memo["backup"]) as z:
        assert sorted(z.namelist()) == ["CHANGELOG.md", "CURRENT"]
    assert (fleet / "CURRENT").read_text() == "NineS_v1.6.0"


def test_installing_twice_keeps_the_first_install_note(fleet):
    """A second run (a person, or a helper program that starts update files by itself) must not rewrite the note
    that says which version to go back to."""
    (fleet / "CURRENT").write_text("NineS_v1.5.1", encoding="utf-8")
    inst.apply(fleet)
    first = (fleet / inst.MEMO).read_text()
    assert "already set to NineS_v1.6.0" in inst.apply(fleet)
    assert (fleet / inst.MEMO).read_text() == first
    assert "names NineS_v1.5.1 again" in inst.rollback(fleet)
