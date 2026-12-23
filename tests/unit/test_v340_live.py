"""NineS 3.4.0: answers that can be read while they are written, and stopped."""
import asyncio

import pytest

from services import desk as desk_module
from services.llm import LIVE_TEXT, live_text
from services.oracle import OracleBackend, OracleUnavailable
from services.shapes import draft_text


def test_a_draft_shows_no_half_links_or_ids():
    assert draft_text("Try [Cafe Uno](P1) · [🧭](D1), then [Bar") == "Try Cafe Uno, then"
    assert draft_text("See [the site](https://a.b/c) and [more](https://x") == "See [the site](https://a.b/c) and"
    assert draft_text("") == "" and draft_text(None) == ""


def test_a_made_up_place_id_never_reaches_the_reader():
    from types import SimpleNamespace

    from services.agent import TravelCompanionAgent as A
    text = "**[Library](P1)** is free.\n🧭 [Directions](D1)\n**[Museum](P9)** · 🧭 [Directions](D9) too"
    assert A._expand_links(text, []) == "**Library** is free.\n\n**Museum** too"
    one = [SimpleNamespace(maps_url="https://m/1", directions_url="https://d/1")]
    assert A._expand_links(text, one) == ("**[Library](<https://m/1>)** is free.\n🧭 [Directions](<https://d/1>)\n"
                                          "**Museum** too")
    assert draft_text("Go.\n🧭 [Walking directions](D2)\nNext") == "Go.\n\nNext"
    assert draft_text("Try it.\n\n**") == "Try it." and draft_text("A **bold") == "A **bold"


class Link:
    def __init__(self, pieces, fail_after=None):
        self.pieces, self.fail_after, self.plain = pieces, fail_after, 0

    async def api(self, method, path, payload=None, timeout=0):
        if path == "/v1/models":
            return {"data": [{"id": "m/gemma", "status": {"value": "loaded"}}]}
        self.plain += 1
        return {"choices": [{"message": {"content": "plain"}, "finish_reason": "stop"}], "usage": {}}

    async def stream(self, path, payload, timeout):
        assert payload["stream"] is True
        for i, p in enumerate(self.pieces):
            if i == self.fail_after:
                raise OracleUnavailable("gone")
            yield {"choices": [{"delta": {"content": p}}]}
        yield {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 5, "completion_tokens": 3}}


def test_streaming_shows_the_text_and_returns_the_same_answer():
    seen = []

    async def go():
        be = OracleBackend(Link(["<think>hm", "</think>Hel", "lo ", "there"]))
        with live_text(seen.append):
            out = await be.generate("hi")
        return out, be.usage
    out, usage = asyncio.run(go())
    assert out == "Hello there" and seen[0] == "" and seen[-1] == "Hello there" and not any("think" in s for s in seen)
    assert usage["output_tokens"] == 3


def test_nobody_watching_means_a_plain_call_and_json_is_never_shown():
    seen = []

    async def go():
        link = Link(["x"])
        be = OracleBackend(link)
        await be.generate("hi")
        with live_text(seen.append):
            await be.generate("hi", json_mode=True)
            with live_text(None):
                await be.generate("a private note")
        return link.plain
    assert asyncio.run(go()) == 3 and seen == []


def test_a_break_in_the_middle_falls_back_and_clears_the_draft():
    seen = []

    class Other:
        name = "Claude"

        async def chat(self, messages, **kw):
            return "from the other model"

    async def go():
        be = OracleBackend(Link(["Half an ", "answer"], fail_after=1), fallback=Other())
        with live_text(seen.append):
            return await be.generate("hi")
    assert asyncio.run(go()) == "from the other model" and seen[-1] == ""


@pytest.fixture
def desk(monkeypatch):
    d = desk_module.Desk.__new__(desk_module.Desk)
    d._drafts, d._jobs = {}, {}

    async def slow(self, params):
        for text in ("One", "One two", "One two [three](P3)"):
            LIVE_TEXT.get()(text)
            await asyncio.sleep(0.02)
        await asyncio.sleep(params.get("more", 0))
        return {"text": "done"}
    monkeypatch.setitem(desk_module.ACTIONS, "slow", slow)
    return d


def test_the_window_can_read_along(desk):
    async def go():
        job = asyncio.create_task(desk.handle("slow", {"draft": "a", "more": 0.5}))
        half = {"data": {"text": ""}}
        for _ in range(200):                                # a busy computer may need a moment
            half = await desk.handle("draft", {"id": "a"})
            if half["data"]["text"].endswith("three") or job.done():
                break
            await asyncio.sleep(0.01)
        return half, await job, await desk.handle("draft", {"id": "a"})
    half, done, after = asyncio.run(go())
    assert half["data"]["text"] == "One two three" and done["data"] == {"text": "done"} and after["data"]["text"] == ""


def test_the_window_can_stop_it(desk):
    async def go():
        job = asyncio.create_task(desk.handle("slow", {"draft": "a", "more": 5}))
        await asyncio.sleep(0.03)
        stopped = await desk.handle("stop", {"id": "a"})
        return stopped, await asyncio.wait_for(job, 1), await desk.handle("stop", {"id": "a"})
    stopped, job, again = asyncio.run(go())
    assert stopped["data"]["stopped"] and job == {"ok": False, "error": "Stopped."} and not again["data"]["stopped"]
    assert desk._drafts == {} and desk._jobs == {}
