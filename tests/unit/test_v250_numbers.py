"""NineS 2.5.0: NineS's own numbers (services/metrics.py), their line in /health, and the iteration brief."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest

from services import metrics

def _load_brief():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "tools" / "iteration_brief.py"
    spec = importlib.util.spec_from_file_location("iteration_brief", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


iteration_brief = _load_brief()


@pytest.fixture
def numbers(tmp_path):
    metrics.enable(tmp_path / "metrics.json")
    yield tmp_path / "metrics.json"
    metrics.disable()


def test_off_by_default_so_tests_and_dry_runs_write_nothing(tmp_path):
    assert not metrics.enabled()
    metrics.count("commands", "health")
    metrics.timed("chats", 2.0)
    metrics.flush()
    assert list(tmp_path.iterdir()) == []


def test_counts_add_up_and_survive_a_restart(numbers):
    for _ in range(3):
        metrics.count("pings", "iPhone")
    metrics.count("pings", "iPad")
    metrics.count("commands", "health")
    metrics.count("commands", "trip", 2)
    metrics.count("failed", "trip")
    metrics.timed("chats", 2.0)
    metrics.timed("chats", 6.0)
    metrics.count("weather_failures")
    metrics.flush()
    metrics.enable(numbers)                      # a restart reads the file back
    s = metrics.summary(7)
    assert s["pings"] == {"iPhone": 3, "iPad": 1} and s["pings_total"] == 4
    assert s["commands_total"] == 3 and s["failed"] == {"trip": 1}
    assert s["chats"] == 2 and s["chat_typical_s"] == 4.0 and s["chat_slowest_s"] == 6.0
    assert s["weather_failures"] == 1 and s["pings_per_day"][-1] == 4 and len(s["pings_per_day"]) == 7


def test_the_file_holds_counts_only(numbers):
    metrics.count("pings", "iPhone")
    metrics.timed("chats", 1.5)
    metrics.flush()
    data = json.loads(numbers.read_text(encoding="utf-8"))
    day = data["days"][date.today().isoformat()]
    assert set(day) == {"pings", "chats", "chats_seconds", "chats_slowest"}


def test_old_days_are_dropped_and_names_are_capped(numbers):
    old = (date.today() - timedelta(days=metrics.KEEP_DAYS + 3)).isoformat()
    numbers.write_text(json.dumps({"days": {old: {"starts": 4}}}), encoding="utf-8")
    metrics.enable(numbers)
    for i in range(metrics.MAX_NAMES + 20):
        metrics.count("pings", f"device-{i}")
    metrics.flush()
    data = json.loads(numbers.read_text(encoding="utf-8"))["days"]
    assert old not in data
    group = data[date.today().isoformat()]["pings"]
    assert len(group) == metrics.MAX_NAMES + 1 and group["other"] == 20


def test_a_damaged_file_starts_fresh_instead_of_stopping_nines(numbers):
    numbers.write_text("{not json", encoding="utf-8")
    metrics.enable(numbers)
    metrics.count("starts")
    assert metrics.summary(7)["restarts"] == 1


def test_the_spark_line_draws_one_bar_per_day():
    assert metrics.spark([0, 0, 0]) == "···"
    line = metrics.spark([0, 1, 4, 8])
    assert len(line) == 4 and line[0] == "·" and line[-1] == "█" and line[1] != line[2]


def test_plain_lines_and_the_shared_channel_never_sees_the_phone(numbers):
    assert "No numbers yet" in metrics.lines(metrics.summary(7))[0]
    metrics.count("pings", "iPhone", 12)
    metrics.count("commands", "health", 2)
    metrics.count("failed", "health")
    metrics.timed("chats", 3.0)
    private = "\n".join(metrics.lines(metrics.summary(7)))
    assert "12 location points" in private and "iPhone" in private
    assert "2 commands" in private and "1 failed" in private and "1 question answered" in private
    public = "\n".join(metrics.lines(metrics.summary(7), public=True))
    assert "location" not in public and "iPhone" not in public and "2 commands" in public


def test_health_card_gets_the_week_only_when_counting_is_on(numbers, tmp_path):
    from tests.support_v2 import make_world, run
    bot = make_world(tmp_path / "w").bot
    metrics.count("commands", "health")
    embed = run(bot.checkup_embed())
    assert any(f.name == "Last 7 days" and "1 command" in f.value for f in embed.fields)
    assert all("location" not in f.value for f in run(bot.checkup_embed(public=True)).fields)
    metrics.disable()
    assert not run(bot.checkup_embed()).fields


def test_the_brief_reads_numbers_and_groups_log_problems(tmp_path):
    home = tmp_path
    (home / "data").mkdir()
    (home / "logs").mkdir()
    (home / "CURRENT").write_text("NineS_v2.5.0\n", encoding="utf-8")
    today = date.today().isoformat()
    (home / "data" / "metrics.json").write_text(json.dumps({"days": {today: {
        "pings": {"iPhone": 30}, "commands": {"trip": 2}, "failed": {"trip": 2}, "weather_failures": 14}}}), encoding="utf-8")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    old = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    (home / "logs" / "nines.log").write_text(
        f"{now},101 [WARNING] services.weather_currency: Weather lookup failed after 3 tries (47.61)\n"
        f"{now},102 [WARNING] services.weather_currency: Weather lookup failed after 3 tries (48.20)\n"
        f"{now},103 [INFO] bot: all fine\n"
        f"{old},104 [ERROR] bot: an old problem\n", encoding="utf-8")
    before = sorted(p.name for p in home.rglob("*"))
    brief = iteration_brief.build(home, 7)
    text = iteration_brief.render(brief)
    assert sorted(p.name for p in home.rglob("*")) == before          # read-only
    assert brief["log"]["levels"] == {"WARNING": 2} and brief["log"]["top"][0]["count"] == 2
    assert "Running: NineS_v2.5.0" in text and "Fix these first" in text and "second weather source" in text
    assert "an old problem" not in text and iteration_brief.main([str(home), "--days", "7"]) == 0
