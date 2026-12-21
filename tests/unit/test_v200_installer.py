"""NineS 2.0.0: tools/install_nines.py, the one installer for every version, on a stand-in folder layout
(home folder NineS, the old version folder and the new one side by side). Nothing outside tmp_path is touched."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
NEW = f"NineS_v{VERSION}"
OLD = "NineS_v1.6.2"
IGNORE = shutil.ignore_patterns(".git", ".venv", "data", "logs", "proposals", "__pycache__", "health.json",
                                ".env", "*.pyc", ".pytest_cache", "_to_delete", "overlay_applied.json")


def _load(path: Path):
    spec = importlib.util.spec_from_file_location("install_nines_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _manifest(rel: Path, version: str) -> None:
    files = {p.relative_to(rel).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(rel.rglob("*")) if p.is_file() and p.name != "RELEASE_MANIFEST.json"}
    (rel / "docs").mkdir(exist_ok=True)
    (rel / "docs" / "RELEASE_MANIFEST.json").write_text(json.dumps({"version": version, "files": files}),
                                                        encoding="utf-8")


@pytest.fixture()
def fleet(tmp_path):
    """Returns (home, release folder, installer module loaded from the release folder)."""
    home = tmp_path / "NineS"
    (home / "windows").mkdir(parents=True)
    for name in ("service_loop.ps1", "restart_nines.ps1", "ops_status.ps1"):
        (home / "windows" / name).write_text("# old " + name, encoding="utf-8")
    (home / ".env").write_text("DISCORD_BOT_TOKEN=never-zip-me", encoding="utf-8")
    (home / "data").mkdir()
    (home / "data" / "nines_companion.db").write_text("private", encoding="utf-8")
    (home / "CURRENT").write_text(OLD, encoding="utf-8")
    (home / "CHANGELOG.md").write_text("# log\n", encoding="utf-8")
    old = tmp_path / OLD
    (old / "services").mkdir(parents=True)
    (old / "run.py").write_text("print('old')", encoding="utf-8")
    (old / "services" / "trip.py").write_text("x = 1", encoding="utf-8")
    (old / ".env").write_text("DISCORD_BOT_TOKEN=never-zip-me", encoding="utf-8")
    _manifest(old, "1.6.2")
    rel = tmp_path / NEW
    shutil.copytree(ROOT, rel, ignore=IGNORE)
    _manifest(rel, VERSION)
    return home, rel, _load(rel / "tools" / "install_nines.py")


def _beat(rel: Path, version: str = VERSION, when=None) -> None:
    ts = (when or datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
    (rel / "health.json").write_text(json.dumps({"ts": ts, "version": version}), encoding="utf-8")


def test_ready_apply_wait_and_rollback(fleet):
    home, rel, inst = fleet
    assert "is complete" in inst.ready(home)
    out = inst.apply(home)
    assert (home / "CURRENT").read_text() == NEW and f"it named {OLD}" in out
    memo = json.loads((home / inst.MEMO).read_text())
    assert memo["before"] == OLD and memo["now"] == NEW
    backups = list((home.parent / "backups" / "NineS").glob(f"{OLD}_before_v{VERSION}_*.zip"))
    assert len(backups) == 1 and str(backups[0]) == memo["backup"]
    with zipfile.ZipFile(backups[0]) as z:
        names = z.namelist()
    assert f"{OLD}/run.py" in names and "CURRENT" in names and "home/windows/service_loop.ps1" in names
    assert not any(".env" in n or "data/" in n or n.endswith(".db") for n in names)      # keys and travel data never
    assert f"v{VERSION}" in (home / "CHANGELOG.md").read_text()
    _beat(rel)
    assert "is up" in inst.wait(home, seconds=0)
    assert f"names {OLD} again" in inst.rollback(home)
    assert (home / "CURRENT").read_text() == OLD
    assert (home / "windows" / "service_loop.ps1").read_text() == "# old service_loop.ps1"   # put back from the zip
    assert (rel / "run.py").exists()                                                       # nothing deleted
    assert "nothing to change" in inst.rollback(home)


def test_the_launcher_scripts_in_the_home_folder_are_updated(fleet):
    home, rel, inst = fleet
    inst.apply(home)
    for name in inst.HOME_TOOLS:
        assert (home / name).read_bytes() == (rel / name).read_bytes()
    assert set(json.loads((home / inst.MEMO).read_text())["home_tools_changed"]) == set(inst.HOME_TOOLS)


def test_a_second_apply_changes_nothing(fleet):
    home, rel, inst = fleet
    inst.apply(home)
    assert "already set to" in inst.apply(home)
    assert len(list((home.parent / "backups" / "NineS").glob("*.zip"))) == 1


def test_a_damaged_release_is_refused_and_nothing_changes(fleet):
    home, rel, inst = fleet
    (rel / "services" / "trip.py").write_text("broken", encoding="utf-8")
    with pytest.raises(inst.Stop, match="missing or damaged"):
        inst.apply(home)
    assert (home / "CURRENT").read_text() == OLD and not (home / inst.MEMO).exists()


def test_a_release_in_the_wrong_place_or_an_older_one_is_refused(fleet, tmp_path):
    home, rel, inst = fleet
    (home / "CURRENT").write_text("NineS_v99.0.0", encoding="utf-8")
    (tmp_path / "NineS_v99.0.0").mkdir()
    (tmp_path / "NineS_v99.0.0" / "run.py").write_text("", encoding="utf-8")
    with pytest.raises(inst.Stop, match="newer than"):
        inst.ready(home)
    (home / "CURRENT").write_text(OLD, encoding="utf-8")
    with pytest.raises(inst.Stop, match="next to the home folder"):
        inst.ready(home, rel=ROOT)
    with pytest.raises(inst.Stop, match="does not look like"):
        inst.ready(tmp_path / "elsewhere")


def test_a_missing_old_folder_is_refused(fleet):
    home, rel, inst = fleet
    shutil.rmtree(home.parent / OLD)
    with pytest.raises(inst.Stop, match="nothing to go back to"):
        inst.ready(home)


def test_the_private_overlay_replaces_only_files_the_release_has(fleet):
    home, rel, inst = fleet
    over = home / "overlay"
    (over / "services").mkdir(parents=True)
    (over / "services" / "roundtable.py").write_text("FLEET = 'copy'\n", encoding="utf-8")
    (over / "services" / "brand_new.py").write_text("x = 1\n", encoding="utf-8")       # not in the release: ignored
    (over / ".env").write_text("TOKEN=1", encoding="utf-8")                              # never
    inst.apply(home)
    assert (rel / "services" / "roundtable.py").read_text() == "FLEET = 'copy'\n"
    assert not (rel / "services" / "brand_new.py").exists()
    assert json.loads((home / inst.MEMO).read_text())["overlay"] == ["services/roundtable.py"]
    assert inst.damaged_files(rel) == []            # an overlaid file is not "damaged"
    (home / "CURRENT").write_text(OLD, encoding="utf-8")
    assert "is complete" in inst.ready(home)       # and a second look still passes


def test_wait_wants_this_versions_fresh_beat(fleet):
    home, rel, inst = fleet
    inst.apply(home)
    _beat(rel, version="1.6.2")
    with pytest.raises(inst.Stop, match="did not report in"):
        inst.wait(home, seconds=0)
    _beat(rel, when=datetime.now(timezone.utc) - timedelta(hours=1))
    with pytest.raises(inst.Stop, match="did not report in"):
        inst.wait(home, seconds=0)


def test_rollback_does_not_guess(fleet):
    home, rel, inst = fleet
    inst.apply(home)
    (home / inst.MEMO).unlink()
    with pytest.raises(inst.Stop, match="can't tell which version"):
        inst.rollback(home)
    assert (home / "CURRENT").read_text() == NEW


def test_upgrade_goes_back_by_itself_when_the_new_version_stays_silent(fleet, monkeypatch):
    home, rel, inst = fleet
    restarts = []
    monkeypatch.setattr(inst, "restart", lambda h, full=False: restarts.append(full) or "restarted")
    monkeypatch.setattr(inst, "WAIT_SECONDS", 0)
    monkeypatch.setattr(inst, "wait", lambda h, r=rel, seconds=0: (_ for _ in ()).throw(inst.Stop("did not report in")))
    with pytest.raises(inst.Stop, match="Went back"):
        inst.upgrade(home)
    assert (home / "CURRENT").read_text() == OLD and restarts == [True, True]


def test_upgrade_and_status_when_all_is_well(fleet, monkeypatch):
    home, rel, inst = fleet
    monkeypatch.setattr(inst, "restart", lambda h, full=False: "restarted")
    monkeypatch.setattr(inst, "wait", lambda h, r=rel, seconds=0: "NineS is up")
    assert "NineS is up" in inst.upgrade(home)
    _beat(rel)
    text = inst.status(home)
    assert f"NineS runs: {NEW}" in text and f"version {VERSION}" in text and "Last install" in text


def test_main_prints_one_line_and_an_exit_code(fleet, capsys):
    home, rel, inst = fleet
    assert inst.main(["x", "ready", str(home)]) == 0
    assert inst.main(["x", "nonsense", str(home)]) == 2
    assert inst.main(["x", "ready", str(home.parent / "nowhere")]) == 1
    assert "STOPPED" in capsys.readouterr().out


# ------------------------------------------------------------------ 2.9.0: plain-word notes before an install
def test_ready_and_status_say_what_is_missing_without_stopping(fleet):
    home, rel, inst = fleet
    text = inst.ready(home, rel)
    assert text.startswith("The new version is complete")
    assert "HOME_LAT and HOME_LON are not set in .env" in text and "DISCORD_DEFAULT_USER_ID is not set" in text
    assert "DISCORD_BOT_TOKEN" not in text and "never-zip-me" not in text          # set, and its value is never shown
    (home / ".env").write_text("DISCORD_BOT_TOKEN=a\nDISCORD_DEFAULT_USER_ID=1\nHOME_LAT=1.5\nHOME_LON=\"2.5\"\n"
                               "TRACKER_SECRET_TOKEN=s\n# HOME_X=1\nEMPTY=\n", encoding="utf-8")
    assert inst.env_names(home) == {"DISCORD_BOT_TOKEN", "DISCORD_DEFAULT_USER_ID", "HOME_LAT", "HOME_LON",
                                    "TRACKER_SECRET_TOKEN"}
    assert "Note:" not in inst.ready(home, rel) and "Note:" not in inst.status(home, rel)


def test_a_shared_file_that_would_change_without_an_overlay_is_pointed_out(fleet):
    home, rel, inst = fleet
    old = home.parent / OLD
    (old / "services" / "roundtable.py").write_text("FLEET = 1", encoding="utf-8")
    notes = inst.advice(home, rel)
    assert any("services/roundtable.py differs" in n and "overlay" in n for n in notes)
    (home / "overlay" / "services").mkdir(parents=True)
    (home / "overlay" / "services" / "roundtable.py").write_text("FLEET = 1", encoding="utf-8")
    assert not any("roundtable" in n for n in inst.advice(home, rel))
