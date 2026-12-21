"""NineS 2.11.0: Oracle writes NineS's words, and the phone's own photos and videos enrich the digests.

Offline and deterministic: a fake SSH link stands in for the Oracle computer (its model server and
its Photos library), a fake searcher for the web, a temp SQLite file for NineS's own GPS trail."""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
import time
from types import SimpleNamespace

from services import fleet_gate, llm, websearch
from services.llm import make_backend, usage_scope, user_message
from services.oracle import (OracleBackend, OracleUnavailable, clean_answer, fit_to_window, search_query,
                             to_openai_messages)
from services.phone_photos import (APPLE_EPOCH, Moment, PhonePhotos, Shot, group_moments, photo_footer,
                                   photo_lines, place_shots)
from services.storage import CompanionStorage
from services.updates import DIGEST_PROMPT, UpdateScheduler

UID = 4242
SEATTLE = (47.6062, -122.3321)
JPEG = b"\xff\xd8\xff\xe0fake-jpeg"


def run(coro):
    return asyncio.run(coro)


def models_payload(loaded="vendor/gemma-4-E4B:BF16", kinds=("text", "image")):
    return {"data": [
        {"id": "vendor/big-model:Q4", "status": {"value": "unloaded"}, "architecture": {"input_modalities": ["text"]}},
        {"id": loaded, "status": {"value": "loaded" if loaded else "unloaded"},
         "architecture": {"input_modalities": list(kinds)}, "context_length": 16384},
    ]}


class FakeLink:
    """Oracle's model server and the Photos library, as seen through NineS's SSH link."""

    target = "owner@oracle-box"

    def __init__(self, answer="Hello from Oracle.", models=None, down=False, rows=None):
        self.answer = answer
        self.models = models or models_payload()
        self.down = down
        self.rows = rows or []
        self.posts: list[dict] = []
        self.commands: list[str] = []

    async def api(self, method, path, payload=None, timeout=120.0):
        if self.down:
            raise OracleUnavailable("the SSH tunnel to Oracle closed right away (is the Oracle computer on?)")
        if path == "/v1/models":
            return self.models
        self.posts.append(payload)
        return {"choices": [{"message": {"content": self.answer}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30}}

    async def run(self, cmd, timeout=30.0):
        self.commands.append(cmd)
        if self.down:
            raise OracleUnavailable("SSH to the Oracle computer failed")
        if cmd.startswith("sqlite3"):
            return json.dumps(self.rows).encode()
        return base64.b64encode(JPEG)


class FakeFallback:
    name = "Claude"

    def __init__(self):
        self.calls = 0

    async def chat(self, messages, **kw):
        self.calls += 1
        return "Claude stood in."


# --- Oracle as the writer ------------------------------------------------------------------------

def test_oracle_writes_with_the_loaded_model_and_never_thinks_out_loud():
    link = FakeLink()
    be = OracleBackend(link, preferred_model="big-model")
    text = run(be.generate("Hi", system="You are NineS."))
    assert text == "Hello from Oracle."
    sent = link.posts[0]
    assert sent["model"] == "vendor/gemma-4-E4B:BF16"            # the loaded one, not ORACLE_MODEL
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}
    assert sent["messages"][0] == {"role": "system", "content": "You are NineS."}
    assert "gemma-4-E4B" in be.status_line()


def test_oracle_asks_for_oracle_model_only_when_nothing_is_loaded():
    payload = models_payload(loaded="vendor/gemma-4-E4B:BF16")
    payload["data"][1]["status"]["value"] = "unloaded"
    link = FakeLink(models=payload)
    run(OracleBackend(link, preferred_model="big-model").generate("Hi"))
    assert link.posts[0]["model"] == "vendor/big-model:Q4"


def test_oracle_away_means_the_fallback_answers_and_health_says_so():
    fb = FakeFallback()
    be = OracleBackend(FakeLink(down=True), fallback=fb)
    assert run(be.generate("Hi")) == "Claude stood in."
    assert fb.calls == 1
    line = be.status_line()
    assert "not reachable" in line and "1 answer(s) came from Claude" in line


def test_oracle_away_without_a_fallback_raises_like_any_model_error():
    be = OracleBackend(FakeLink(down=True), fallback=None)
    try:
        run(be.generate("Hi"))
    except OracleUnavailable:
        return
    raise AssertionError("expected OracleUnavailable")


def test_oracle_costs_nothing_in_the_fleet_budget():
    be = OracleBackend(FakeLink())

    async def go():
        with usage_scope() as spent:
            await be.generate("Hi")
        return spent

    spent = run(go())
    assert spent and spent[0]["model"].startswith("oracle/")
    assert fleet_gate.cost_usd(spent) == 0.0


def test_web_questions_get_looked_up_and_the_results_go_to_oracle():
    seen = {}

    async def searcher(query, limit):
        seen["q"] = query
        return [{"title": "Cafe list", "url": "https://example.org/cafes", "snippet": "Ten cafes."}]

    link = FakeLink()
    be = OracleBackend(link, searcher=searcher)
    prompt = "context lines\n=== USER REQUEST ===\nbest coffee nearby?"
    text = run(be.chat([user_message(prompt)], web_search=True, search_location={"city": "Lisbon"}))
    assert seen["q"] == "best coffee nearby? Lisbon"
    last = link.posts[0]["messages"][-1]["content"]
    assert "WEB RESULTS" in last and "example.org/cafes" in last
    assert text.endswith("- [Cafe list](<https://example.org/cafes>)")


def test_a_failed_lookup_still_answers():
    async def broken(query, limit):
        raise RuntimeError("no network")

    assert run(OracleBackend(FakeLink(), searcher=broken).generate("x", web_search=True)) == "Hello from Oracle."


def test_photos_go_to_a_model_that_can_see_and_a_note_to_one_that_cannot():
    msg = user_message("What is this?", [(JPEG, "image/jpeg")])
    seeing = to_openai_messages([msg], None, can_see=True)
    assert seeing[0]["content"][0]["type"] == "image_url"
    blind = to_openai_messages([msg], None, can_see=False)
    assert isinstance(blind[0]["content"], str) and "can't look at photos" in blind[0]["content"]


def test_long_conversations_lose_their_oldest_turns_first():
    msgs = [{"role": "system", "content": "S"}]
    for i in range(30):
        msgs += [{"role": "user", "content": f"q{i} " + "x" * 3000}, {"role": "assistant", "content": f"a{i}"}]
    msgs.append({"role": "user", "content": "newest"})
    fitted = fit_to_window(msgs, 5000)
    assert fitted[0]["content"] == "S" and fitted[-1]["content"] == "newest"
    assert fitted[1]["role"] == "user" and len(fitted) < len(msgs)
    assert "q29" in fitted[-3]["content"]


def test_answers_are_cleaned_of_thinking_and_fences():
    assert clean_answer("<think>hmm</think>Hi", False) == "Hi"
    assert clean_answer('```json\n{"a": 1}\n```', True) == '{"a": 1}'
    assert search_query("blah\n=== USER REQUEST ===\n  where to eat  ") == "where to eat"


def test_make_backend_builds_oracle_with_a_fallback_or_without_one():
    be = make_backend("oracle", "", "", "", "", oracle_ssh="owner@box", oracle_fallback="off")
    assert be.name == "Oracle" and be.fallback is None
    assert make_backend("oracle", "", "", "", "", oracle_ssh="") is None      # no key either: offline mode
    assert llm.make_backend("claude", "", "", "", "") is None


def test_duckduckgo_results_are_read_and_unwrapped():
    page = ('<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa&rut=1">'
            'A <b>title</b></a><a class="result__snippet" href="x">Some &amp; snippet</a>')
    assert websearch.parse_results(page) == [
        {"title": "A title", "url": "https://example.org/a", "snippet": "Some & snippet"}]


# --- the phone's photos and videos ---------------------------------------------------------------

def trail_point(ts, lat=SEATTLE[0], lon=SEATTLE[1], hood="Belltown", city="Seattle"):
    return {"recorded_at": ts, "latitude": lat, "longitude": lon, "neighborhood": hood, "city": city}


def test_shots_are_placed_by_their_own_gps_or_by_the_trail_at_that_time():
    now = 1_800_000_000.0
    trail = [trail_point(now - 3600), trail_point(now, 47.62, -122.35, "Queen Anne")]
    tagged = Shot("a", now - 3500, False, 47.6205, -122.3493)     # by the Queen Anne point
    untagged = Shot("b", now - 3400, True, None, None, seconds=12)
    far = Shot("c", now, False, 40.0, -100.0)                     # nowhere near the trail
    place_shots([tagged, untagged, far], trail)
    assert tagged.place == "Queen Anne, Seattle"
    assert untagged.place == "Belltown, Seattle"
    assert far.place == ""


def test_shots_close_together_at_one_place_are_one_moment():
    s = [Shot(str(i), 1000 + i * 600, i == 2, None, None, seconds=65, place="Belltown, Seattle") for i in range(3)]
    s.append(Shot("x", 1000 + 3 * 3600, False, None, None, place="Belltown, Seattle"))
    moments = group_moments(s)
    assert [len(m.shots) for m in moments] == [3, 1]
    line = moments[0].line(lambda t: "Sat 1 PM")
    assert line == "Sat 1 PM @ Belltown, Seattle: 2 photos, 1 video (1:05)"
    assert photo_lines(moments, lambda t: "T").startswith("3 photos and 1 videos in all.")
    assert photo_footer(moments) == "From your phone: 3 photos and 1 video at 1 place. A few are below."


def test_screenshots_and_saved_images_are_left_out_by_the_query():
    from services.phone_photos import QUERY
    q = " ".join(QUERY.split())
    assert "ZISDETECTEDSCREENSHOT = 0" in q and "ZIMPORTEDBY in (1, 2)" in q and "ZTRASHEDSTATE = 0" in q


def test_moments_get_one_described_photo_and_descriptions_are_remembered(tmp_path):
    now = time.time()
    rows = [{"uuid": "U1", "ts": now - 600, "kind": 0, "lat": SEATTLE[0], "lon": SEATTLE[1], "dir": "U", "score": 0.9},
            {"uuid": "U2", "ts": now - 500, "kind": 0, "lat": -180.0, "lon": -180.0, "dir": "U", "score": 0.1}]
    asked = []

    async def describer(jpeg, instruction):
        asked.append(jpeg)
        return "A bowl of ramen on a wooden counter."

    link = FakeLink(rows=rows)
    pp = PhonePhotos(link, captions_path=tmp_path / "photo_captions.json", describer=describer)
    moments = run(pp.moments(now - 3600, now, [trail_point(now - 550)]))
    assert len(moments) == 1 and moments[0].caption.startswith("A bowl of ramen")
    assert asked == [JPEG] and pp.last_count == 2
    assert f"{now - 3600 - APPLE_EPOCH}" in link.commands[0]          # Photos counts from 2001
    again = PhonePhotos(link, captions_path=tmp_path / "photo_captions.json", describer=describer)
    run(again.moments(now - 3600, now, [trail_point(now - 550)]))
    assert len(asked) == 1                                              # looked at once, ever
    assert run(pp.previews_for(moments)) == [("moment_1.jpg", JPEG)]


def test_photos_unreachable_means_a_digest_without_them(tmp_path):
    pp = PhonePhotos(FakeLink(down=True))
    assert run(pp.moments(0, 10, [])) == [] and "SSH" in pp.last_error


class FakeModel:
    name = "Fake"

    def __init__(self):
        self.prompts = []

    async def generate(self, prompt, **kw):
        self.prompts.append(prompt)
        return "We photographed ramen in Belltown."


def test_a_day_with_only_photos_still_gets_a_digest_with_the_pictures(tmp_path):
    storage = CompanionStorage(tmp_path / "nines.db")
    run(storage.init_db())
    now = time.time()
    with sqlite3.connect(storage.db_path) as db:
        db.execute("INSERT INTO location_history (user_id, latitude, longitude, neighborhood, city, country, "
                   "source, recorded_at) VALUES (?, ?, ?, 'Belltown', 'Seattle', 'US', 'location', ?)",
                   (UID, SEATTLE[0], SEATTLE[1], now - 7200))
    posts = []

    async def announce(text, files=None):
        posts.append((text, files))

    model = FakeModel()
    agent = SimpleNamespace(_client=model, weather_currency=SimpleNamespace(), system_prompt=lambda: "system")
    sched = UpdateScheduler(agent, storage, cfg=SimpleNamespace(), announce=announce)

    async def describer(jpeg, instruction):
        return "Steam rising from a bowl of ramen."

    rows = [{"uuid": "U1", "ts": now - 7000, "kind": 0, "lat": SEATTLE[0], "lon": SEATTLE[1], "dir": "U"}]
    sched.photos = PhonePhotos(FakeLink(rows=rows), describer=describer)
    assert run(sched.post_digest(UID, now - 86400, now, kind="day"))
    prompt = model.prompts[0]
    assert "@ Belltown, Seattle: 1 photo. One of them shows: Steam rising from a bowl of ramen." in prompt
    text, files = posts[0]
    assert "📸 *From your phone: 1 photo at 1 place." in text and files == [("moment_1.jpg", JPEG)]


def test_without_photos_the_digest_post_is_as_before(tmp_path):
    storage = CompanionStorage(tmp_path / "nines.db")
    run(storage.init_db())
    posts = []

    async def announce(text):                     # the old one-argument form still works
        posts.append(text)

    agent = SimpleNamespace(_client=FakeModel(), weather_currency=SimpleNamespace(), system_prompt=lambda: "s")
    sched = UpdateScheduler(agent, storage, cfg=SimpleNamespace(), announce=announce)
    assert run(sched.post_digest(UID, time.time() - 86400, time.time())) is False
    assert "{photos}" in DIGEST_PROMPT and Moment
