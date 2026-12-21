"""NineS 2.7.0: the status page (/status) and the check-up it reads from /health."""
from __future__ import annotations

import re
from pathlib import Path

from services import metrics
from services.storage import CompanionStorage
from tests.support_v2 import UID, Weather, command, config, interaction, make_world, run

TOKEN = "test-token-xyz"
PAGE = Path(__file__).resolve().parents[2] / "web" / "templates" / "status.html"

FACTS = {
    "version": "2.7.0", "uptime_s": 3600,
    "discord": {"ok": True, "state": "connected"},
    "phone": {"age_s": 300, "device": "iPhone", "source": "location"},
    "budget": {"spent_usd": 0.1, "cap_usd": 2.0},
}


def _client(tmp_path, facts=FACTS, provider=True):
    from fastapi.testclient import TestClient
    from web.server import create_tracker_app
    storage = CompanionStorage(tmp_path / "t.db")
    run(storage.init_db())

    async def checkup_provider():
        if isinstance(facts, Exception):
            raise facts
        return facts

    app = create_tracker_app(config(tmp_path, db_path=tmp_path / "t.db", tracker_secret_token=TOKEN), storage, None, Weather(),
                             checkup_provider=checkup_provider if provider else None)
    return TestClient(app)


def test_without_the_token_health_says_only_ok(tmp_path):
    client = _client(tmp_path)
    assert client.get("/health").json() == {"ok": True}
    assert client.get("/health", headers={"X-NineS-Token": "wrong"}).json() == {"ok": True}


def test_with_the_token_health_carries_the_checkup_in_plain_text(tmp_path):
    client = _client(tmp_path)
    data = client.get("/health", headers={"X-NineS-Token": TOKEN}).json()
    c = data["checkup"]
    assert c["level"] == "ok" and "NineS 2.7.0" in c["footer"]
    labels = {line["label"]: line for line in c["lines"]}
    assert labels["Phone"]["text"] == "last heard from iPhone 5 min ago" and labels["Discord"]["level"] == "ok"
    assert all("`" not in line["text"] and "**" not in line["text"] for line in c["lines"])
    assert "week" not in data                                         # counting is off in tests
    assert not re.search(r"-?\d{1,3}\.\d{3,}", str(c))               # nothing that looks like a position


def test_the_week_is_added_when_counting_is_on(tmp_path):
    metrics.enable(tmp_path / "m.json")
    try:
        metrics.count("pings", "iPhone", 3)
        data = _client(tmp_path).get("/health", headers={"X-NineS-Token": TOKEN}).json()
        assert any("3 location points" in line for line in data["week"]) and all("**" not in line for line in data["week"])
    finally:
        metrics.disable()


def test_a_failing_checkup_does_not_break_health(tmp_path):
    data = _client(tmp_path, facts=RuntimeError("boom")).get("/health", headers={"X-NineS-Token": TOKEN}).json()
    assert data["ok"] is True and data["checkup_error"] == "RuntimeError" and "checkup" not in data
    assert "checkup" not in _client(tmp_path, provider=False).get("/health", headers={"X-NineS-Token": TOKEN}).json()


def test_the_page_is_served_without_secrets_and_never_cached(tmp_path):
    r = _client(tmp_path).get("/status?user_id=1&token=" + TOKEN)
    assert r.status_code == 200 and "NineS status" in r.text and TOKEN not in r.text
    assert r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"


def test_the_page_is_safe_and_self_contained():
    html = PAGE.read_text(encoding="utf-8")
    assert "innerHTML" not in html and "eval(" not in html           # server text is never run as HTML
    assert not re.search(r"""(src|href)=["']https?://""", html)       # no outside scripts, fonts or links
    assert '"X-NineS-Token": token' in html and "health?token" not in html   # the token travels in a header
    assert "prefers-color-scheme: light" in html and "never shows where you are" in html
    for word in ("All good", "Worth a look", "Needs attention", "I can't reach NineS", "Check again"):
        assert word in html


def test_tracker_message_has_a_status_page_button(tmp_path):
    world = make_world(tmp_path, public_tracker_url="https://example.test", tracker_secret_token=TOKEN)
    inter, _ = interaction()
    sent = {}

    async def send_message(content=None, **kwargs):
        sent.update(kwargs, content=content)

    inter.response.send_message = send_message
    run(command(world, "tracker").callback(inter))
    buttons = {b.label: b.url for b in sent["view"].children}
    assert buttons["Status page"].startswith("https://example.test/status?user_id=") and sent["ephemeral"] is True
    assert "/tracker?" in buttons["Open the location page"] and "Status page" in sent["content"]
    assert len(sent["content"]) < 2000
