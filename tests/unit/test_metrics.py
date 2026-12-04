"""Unit tests for nines.metrics: the reply_seconds JSON-lines hook."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from nines import metrics


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@pytest.fixture()
def in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _metrics_path(base: Path) -> Path:
    return base / "logs" / "metrics.jsonl"


def test_constants_name_the_metric_and_file():
    assert metrics.REPLY_METRIC == "reply_seconds"
    assert metrics.METRICS_FILE == "metrics.jsonl"


def test_row_has_exact_shape(in_tmp):
    metrics.after_discord_reply(started_at=1_700_000_000.0, finished_at=1_700_000_001.25)
    rows = _rows(_metrics_path(in_tmp))
    assert rows == [{"ts": 1_700_000_001.25, "metric": "reply_seconds", "seconds": 1.25}]


def test_seconds_are_rounded_to_avoid_float_noise(in_tmp):
    metrics.after_discord_reply(started_at=0.1, finished_at=0.3)
    rows = _rows(_metrics_path(in_tmp))
    assert rows[0]["seconds"] == 0.2


def test_appends_one_line_per_reply(in_tmp):
    for offset in range(3):
        metrics.after_discord_reply(started_at=10.0 + offset, finished_at=10.5 + offset)
    rows = _rows(_metrics_path(in_tmp))
    assert len(rows) == 3
    assert [row["seconds"] for row in rows] == [0.5, 0.5, 0.5]
    assert [row["ts"] for row in rows] == [10.5, 11.5, 12.5]


def test_existing_lines_are_preserved(in_tmp):
    path = _metrics_path(in_tmp)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"ts": 1, "metric": "other", "value": 9}) + "\n", encoding="utf-8")

    metrics.after_discord_reply(started_at=2.0, finished_at=3.0)

    rows = _rows(path)
    assert rows[0] == {"ts": 1, "metric": "other", "value": 9}
    assert rows[1] == {"ts": 3.0, "metric": "reply_seconds", "seconds": 1.0}


def test_reply_object_is_returned_unchanged(in_tmp):
    reply = {"id": "900000000000000001", "content": "hello"}
    snapshot = dict(reply)
    returned = metrics.after_discord_reply(reply, started_at=1.0, finished_at=2.0)
    assert returned is reply
    assert reply == snapshot


def test_missing_reply_returns_none(in_tmp):
    assert metrics.after_discord_reply(started_at=1.0, finished_at=2.0) is None


def test_finished_at_defaults_to_now(in_tmp):
    import time

    started = time.time()
    metrics.after_discord_reply(started_at=started)
    rows = _rows(_metrics_path(in_tmp))
    assert len(rows) == 1
    assert rows[0]["metric"] == "reply_seconds"
    assert math.isfinite(rows[0]["seconds"])
    assert rows[0]["seconds"] >= 0
    assert rows[0]["ts"] >= started


@pytest.mark.parametrize(
    ("started", "finished"),
    [
        (float("nan"), 1.0),
        (1.0, float("nan")),
        (float("inf"), 1.0),
        (1.0, float("inf")),
        (float("-inf"), 1.0),
    ],
)
def test_non_finite_times_are_rejected_without_raising(in_tmp, started, finished):
    reply = object()
    assert metrics.after_discord_reply(reply, started_at=started, finished_at=finished) is reply
    assert _rows(_metrics_path(in_tmp)) == []


def test_negative_duration_is_rejected_without_raising(in_tmp):
    reply = {"content": "x"}
    assert metrics.after_discord_reply(reply, started_at=5.0, finished_at=4.0) is reply
    assert _rows(_metrics_path(in_tmp)) == []


def test_unwritable_location_does_not_raise(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    reply = {"content": "still delivered"}

    returned = metrics.after_discord_reply(reply, started_at=1.0, finished_at=2.0, base_dir=blocker)

    assert returned is reply
    assert blocker.read_text(encoding="utf-8") == "not a directory"


def test_record_metric_writes_and_returns_path(in_tmp):
    path = metrics.record_metric("reply_seconds", 1.5, 100.0)
    assert path is not None
    assert Path(path).resolve() == _metrics_path(in_tmp).resolve()
    assert _rows(Path(path)) == [{"ts": 100.0, "metric": "reply_seconds", "seconds": 1.5}]


def test_record_metric_rejects_nan(in_tmp):
    assert metrics.record_metric("reply_seconds", float("nan"), 100.0) is None
    assert _rows(_metrics_path(in_tmp)) == []


def test_package_reexports_hook():
    import nines

    assert nines.after_discord_reply is metrics.after_discord_reply
    assert nines.__version__ == "1.1.0"
