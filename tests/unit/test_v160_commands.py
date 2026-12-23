"""NineS 1.6.0: the Discord side (bot.py).

* `/trip` (add, list, show, plan, note, edit, use, remove, restore) driven with stand-in interactions;
* `place:` on `/nearby`, `/briefing`, `/log`, `/digest`, and `when:` on `/log`;
* `/itinerary` keeps working for the trip in focus;
* a command that breaks says so instead of hanging on "thinking...";
* every command and help page stays inside Discord's limits (one over-long description makes the whole
  command sync fail, which would take ALL slash commands down);
* the one-time "what's new" note, and the public place facts in #break_room.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import re
import time
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from discord import app_commands

import bot as bot_module
from config import Config
from services import agent as agent_module
from services import fleet_gate, live_config
from services import trip as trips
from services.agent import TravelCompanionAgent
from services.fleet_budget import FleetBudget
from services.fleet_gate import ChatBudget
from services.location import GeoDetail, GeoPlace
from services.places import PlaceFocus
from services.roundtable import Decision
from services.storage import CompanionStorage
from services.trip import Trip

UID = 4242
TODAY = date.today()
NOON = datetime(2026, 11, 26, 12, 0, 0)
COLOGNE = (50.938, 6.960)
_ids = itertools.count(1)

GEO = {
    "tokyo, japan": GeoPlace(35.6764, 139.65, "", "Tokyo", "Tokyo", "Japan", "JP", "Tokyo, Japan"),
    "osaka, japan": GeoPlace(34.6937, 135.5023, "", "Osaka", "Osaka", "Japan", "JP", "Osaka, Japan"),
    "rome, italy": GeoPlace(41.9, 12.49, "", "Rome", "Lazio", "Italy", "IT", "Rome, Italy"),
}
DETAILS = {
    "cologne": GeoDetail(place=GeoPlace(*COLOGNE, "", "Cologne", "NRW", "Germany", "DE", "Cologne, Germany"),
                         name="Cologne", scope="city", viewport_radius_m=12000),
}


class Map:
    async def geocode(self, query):
        return GEO.get(query.lower())

    async def geocode_detail(self, query, near=None):
        return DETAILS.get(query.lower())


class Weather:
    async def get_local_weather(self, lat, lon):
        return SimpleNamespace(timezone="Asia/Tokyo" if lon > 100 else "Europe/Berlin", temp_f=41, temp_c=5,
                               condition="Overcast", precip_probability=20)

    async def get_country_context(self, cc):
        return None

    async def get_daily_forecast(self, lat, lon, start, end):
        return None


class Followup:
    def __init__(self):
        self.sent: list[str] = []

    async def send(self, content=None, **kwargs):
        self.sent.append(content or "")
        return SimpleNamespace(jump_url="https://discord.example/m")


def interaction():
    followup = Followup()

    async def defer(**_kwargs):
        return None

    inter = SimpleNamespace(user=SimpleNamespace(id=UID), response=SimpleNamespace(defer=defer), followup=followup,
                            channel_id=1, channel=None, id=next(_ids))
    return inter, followup.sent


def run(coro):
    async def settled():
        result = await coro
        await asyncio.sleep(0.02)
        return result
    return asyncio.run(settled())


def day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "data" / "trips.json")
    monkeypatch.setattr(trips, "get_setting", lambda key, default=None: default)
    monkeypatch.setattr(agent_module, "get_setting", lambda key, default=None: default)

    async def build():
        storage = CompanionStorage(tmp_path / "nines.db")
        await storage.init_db()
        cfg = Config(
            discord_bot_token="fake", discord_default_user_id=UID, discord_alert_channel_id=None,
            allowed_discord_user_ids=frozenset({UID}), gemini_api_key="", gemini_model="gemini-2.5-flash",
            google_maps_api_key=None, tracker_host="127.0.0.1", tracker_port=8765,
            public_tracker_url="http://localhost:8765", tracker_secret_token="x" * 40,
            proactive_distance_meters=500.0, proactive_cooldown_minutes=20, dwell_minutes=15,
            dwell_radius_meters=120.0, location_history_days=90, db_path=tmp_path / "nines.db",
        )
        agent = TravelCompanionAgent("", "", storage, location_service=None, weather_currency=None)
        agent.location_service, agent.weather_currency = Map(), Weather()
        agent.chat_budget = ChatBudget(FleetBudget("NineS", tmp_path / "fleet", now=lambda: NOON))
        bot = bot_module.TravelCompanionBot(cfg, storage, agent.location_service, agent.weather_currency, agent)
        return SimpleNamespace(bot=bot, agent=agent, storage=storage, tmp=tmp_path)

    return asyncio.run(build())


def call(world, name: str, **options):
    """Run a slash command the way Discord would; returns what NineS posted."""
    command = world.bot.tree
    for part in name.split():
        command = command.get_command(part)
    inter, sent = interaction()
    run(command.callback(inter, **options))
    return sent


def save(city="Tokyo", country="Japan", start=None, end=None, **more) -> Trip:
    geo = GEO[f"{city}, {country}".lower()]
    return trips.save_trip(UID, Trip(
        destination=f"{city}, {country}", city=city, country=country, country_code=geo.country_code,
        lat=geo.latitude, lon=geo.longitude, start=start.isoformat() if start else None,
        end=end.isoformat() if end else None, **more))


# =========================================================================== /trip
def test_trip_add_saves_a_trip_with_its_note_and_builds_nothing(world):
    calls = []
    world.agent._client = SimpleNamespace(name="Claude", generate=lambda *a, **k: calls.append(a))
    sent = call(world, "trip add", destination="Tokyo, Japan", start=day(40).isoformat(), end=day(47).isoformat(),
                interests="ramen", note="book the teamLab tickets")
    saved = trips.list_trips(UID)
    assert len(saved) == 1 and saved[0].city == "Tokyo" and saved[0].itinerary == ""
    assert saved[0].notes == ["book the teamLab tickets"] and saved[0].interests == "ramen"
    text = "\n".join(sent)
    assert "Saved: Tokyo, Japan" in text and "in 40 days" in text and "book the teamLab tickets" in text
    assert calls == []                                           # no model call: nothing was built


def test_trip_add_without_dates_and_with_bad_dates(world):
    sent = call(world, "trip add", destination="Rome, Italy")
    assert "Saved: Rome, Italy" in sent[0] and "dates not set" in sent[0]
    sent = call(world, "trip add", destination="Tokyo, Japan", start="sometime")
    assert sent == [bot_module.BAD_DATES]
    sent = call(world, "trip add", destination="Tokyo, Japan", end="3/10")
    assert "needs a first day" in sent[0]
    sent = call(world, "trip add", destination="Tokyo, Japan", start="2027-03-10", end="2027-03-03")
    assert "needs to end after it starts" in sent[0]
    sent = call(world, "trip add", destination="Atlantis")
    assert "couldn't find **Atlantis**" in sent[0]
    assert [t.city for t in trips.list_trips(UID)] == ["Rome"]


def test_an_end_typed_without_a_year_follows_a_start_in_a_later_year(world):
    year = TODAY.year + 2
    call(world, "trip add", destination="Tokyo, Japan", start=f"{year}-03-03", end="3/10")
    trip = trips.list_trips(UID)[0]
    assert (trip.start, trip.end) == (f"{year}-03-03", f"{year}-03-10")


def test_trip_list_show_use_remove_restore(world):
    tokyo = save("Tokyo", "Japan", day(30), day(37), itinerary="**Day 1** Senso-ji")
    rome = save("Rome", "Italy", day(90), day(95))
    assert trips.get_trip(UID).id == rome.id                     # saved last, so in focus
    listing = call(world, "trip list")[0]
    assert "Tokyo, Japan" in listing and "Rome, Italy" in listing and f"`{tokyo.id}`" in listing

    shown = call(world, "trip show", trip=tokyo.id)
    assert "Tokyo, Japan" in shown[0] and shown[-1] == "**Day 1** Senso-ji"
    assert trips.get_trip(UID).id == tokyo.id                    # showing a trip puts it in focus

    assert "Rome, Italy" in call(world, "trip use", trip="rome")[0]
    assert trips.get_trip(UID).id == rome.id

    gone = call(world, "trip remove", trip=rome.id)[0]
    assert "Removed **Rome, Italy**" in gone and "/trip restore" in gone
    assert [t.id for t in trips.list_trips(UID)] == [tokyo.id]
    back = call(world, "trip restore")[0]
    assert "Back again" in back and "Rome, Italy" in back
    assert {t.id for t in trips.list_trips(UID)} == {tokyo.id, rome.id}
    assert "Nothing to restore" in call(world, "trip restore")[0]


def test_commands_say_so_when_there_is_no_such_trip_or_none_at_all(world):
    assert "No trips saved yet" in call(world, "trip show")[0]
    assert "No trips saved yet" in call(world, "trip list")[0]
    save("Tokyo", "Japan", day(30), day(37))
    assert "don't have exactly one saved trip called **lisbon**" in call(world, "trip show", trip="lisbon")[0]
    assert "don't have exactly one" in call(world, "trip remove", trip="lisbon")[0]
    assert len(trips.list_trips(UID)) == 1


def test_trip_note_goes_to_the_named_trip_or_the_one_in_focus(world):
    tokyo = save("Tokyo", "Japan", day(30), day(37))
    rome = save("Rome", "Italy", day(90), day(95))
    assert "Noted for **Rome, Italy**: pack an umbrella" in call(world, "trip note", text="pack an umbrella")[0]
    assert "Noted for **Tokyo, Japan**" in call(world, "trip note", text="  buy a Suica card ", trip=tokyo.id)[0]
    assert trips.find_trip(UID, tokyo.id).notes == ["buy a Suica card"]
    assert trips.find_trip(UID, rome.id).notes == ["pack an umbrella"]
    assert "empty" in call(world, "trip note", text="   ")[0]


def test_trip_plan_builds_for_the_named_trip_and_revises_only_with_a_request(world, monkeypatch):
    tokyo = save("Tokyo", "Japan", day(30), day(37))
    planned: list[dict] = []

    async def plan(user_id, destination, start, end, interests, request, revise=False, trip_id=None, build=True):
        planned.append({"destination": destination, "request": request, "revise": revise, "trip_id": trip_id,
                        "build": build})
        return "**Day 1** Senso-ji"

    monkeypatch.setattr(world.agent.trips, "plan", plan)
    sent = call(world, "trip plan", trip=tokyo.id)
    assert "Planning **Tokyo, Japan**" in sent[0] and "about a minute" in sent[0] and sent[-1] == "**Day 1** Senso-ji"
    assert planned[-1] == {"destination": None, "request": "Plan my trip to Tokyo, Japan.", "revise": False,
                           "trip_id": tokyo.id, "build": True}
    call(world, "trip plan", request="more ramen")               # no plan yet: a first build with that wish
    assert planned[-1]["revise"] is False and planned[-1]["request"] == "more ramen"
    trips.update_trip(UID, tokyo.id, itinerary="**Day 1** Senso-ji")
    sent = call(world, "trip plan", request="swap day 1 for something indoors")
    assert "Reworking the plan" in sent[0]
    assert planned[-1]["revise"] is True and planned[-1]["trip_id"] == tokyo.id
    call(world, "trip plan")                                     # no request: a fresh plan, not a revision
    assert planned[-1]["revise"] is False


def test_trip_edit_changes_dates_place_and_interests(world):
    tokyo = save("Tokyo", "Japan", day(30), day(37), itinerary="**Day 1** Senso-ji", searched=["top sights"],
                 places=[{"name": "Senso-ji"}])
    sent = call(world, "trip edit", trip=tokyo.id, start=day(44).isoformat(), end=day(50).isoformat())
    trip = trips.find_trip(UID, tokyo.id)
    assert (trip.start, trip.end) == (day(44).isoformat(), day(50).isoformat())
    assert "may not fit any more" in sent[-1] and "/trip plan" in sent[-1]

    sent = call(world, "trip edit", interests="jazz bars")
    assert trips.find_trip(UID, tokyo.id).interests == "jazz bars" and "may not fit" not in "\n".join(sent)

    call(world, "trip edit", destination="Osaka, Japan")
    trip = trips.find_trip(UID, tokyo.id)
    assert trip.city == "Osaka" and trip.searched == [] and trip.places == [] and trip.id == tokyo.id
    assert abs(trip.lat - 34.6937) < 1e-6

    call(world, "trip edit", start="none")
    trip = trips.find_trip(UID, tokyo.id)
    assert trip.start is None and trip.end is None

    assert "Nothing to change" in call(world, "trip edit")[0]
    assert "couldn't find **Atlantis**" in call(world, "trip edit", destination="Atlantis")[0]
    assert bot_module.BAD_DATES in call(world, "trip edit", start="whenever")
    assert trips.find_trip(UID, tokyo.id).city == "Osaka"


def test_trip_edit_refuses_a_first_day_after_the_last_day(world):
    tokyo = save("Tokyo", "Japan", day(30), day(37))
    assert "needs to end after it starts" in call(world, "trip edit", start=day(60).isoformat())[0]
    assert trips.find_trip(UID, tokyo.id).start == day(30).isoformat()


def test_trip_autocomplete_offers_the_saved_trips(world):
    tokyo = save("Tokyo", "Japan", day(30), day(37))
    save("Rome", "Italy")
    callback = world.bot.tree.get_command("trip").get_command("show")._params["trip"].autocomplete
    inter, _sent = interaction()
    every = run(callback(inter, ""))
    assert {c.value for c in every} == {tokyo.id, "rome"} and all(len(c.name) <= 100 for c in every)
    assert [c.value for c in run(callback(inter, "tok"))] == [tokyo.id]
    assert run(callback(inter, "zzz")) == []


# =========================================================================== /itinerary still works
def test_itinerary_show_and_clear_act_on_the_trip_in_focus(world):
    assert "No saved trip yet" in call(world, "itinerary show")[0]
    tokyo = save("Tokyo", "Japan", day(30), day(37))
    card = call(world, "itinerary show")[0]
    assert "Tokyo, Japan" in card and "No day-by-day plan yet" in card
    trips.update_trip(UID, tokyo.id, itinerary="**Day 1** Senso-ji")
    assert call(world, "itinerary show") == ["**Day 1** Senso-ji"]
    cleared = call(world, "itinerary clear")[0]
    assert cleared.startswith("🗑️ Saved trip cleared") and "/trip restore" in cleared
    assert trips.list_trips(UID) == []
    assert "There was no saved trip" in call(world, "itinerary clear")[0]
    assert "Back again" in call(world, "trip restore")[0]         # cleared means moved to the trash


def test_itinerary_plan_still_plans_and_saves(world, monkeypatch):
    planned = []

    async def plan(user_id, destination, start, end, interests, request, **more):
        planned.append((destination, start, end, interests, more))
        return "**Day 1** Colosseum"

    monkeypatch.setattr(world.agent.trips, "plan", plan)
    sent = call(world, "itinerary plan", destination="Rome, Italy", start="2027-05-01", end="2027-05-06")
    assert sent[-1] == "**Day 1** Colosseum"
    assert planned == [("Rome, Italy", date(2027, 5, 1), date(2027, 5, 6), None, {})]


# =========================================================================== place: and when:
def test_nearby_with_a_place_asks_about_that_place_and_needs_no_gps(world, monkeypatch):
    asked = []

    async def ask(user_id, prompt, **kwargs):
        asked.append((prompt, kwargs))
        return "Try Vagabund."

    monkeypatch.setattr(world.agent, "ask", ask)
    assert call(world, "nearby", category="ramen", place="  Shinjuku,  Tokyo ") == ["Try Vagabund."]
    prompt, kwargs = asked[0]
    assert kwargs == {"include_nearby_category": "ramen", "place": "Shinjuku, Tokyo"}
    assert "Shinjuku, Tokyo" in prompt and "NOT where their phone is" in prompt
    assert "don't have your phone's GPS fix" in call(world, "nearby", category="ramen")[0]     # unchanged without one
    assert len(asked) == 1


def test_briefing_with_a_place_posts_the_place_report(world, monkeypatch):
    written = []

    async def report(user_id, focus):
        written.append(focus)
        return "Cologne is a cathedral city."

    monkeypatch.setattr(world.agent, "generate_place_briefing", report)
    sent = call(world, "briefing", place="Cologne")
    assert sent == ["🛰️ **Report — Cologne, Germany**\nCologne is a cathedral city."]
    assert isinstance(written[0], PlaceFocus) and written[0].city == "Cologne"
    assert "couldn't find **Atlantis** on the map" in call(world, "briefing", place="Atlantis")[0]
    assert len(written) == 1


def test_log_files_a_note_at_another_place_on_another_day(world):
    sent = call(world, "log", note="Best Kölsch of the trip", rating=5, place="Cologne", when="yesterday")
    yesterday = TODAY - timedelta(days=1)
    assert "Saved to Travel Journal" in sent[0] and f"filed for {yesterday:%b} {yesterday.day}" in sent[0]
    entry = run(world.storage.get_journal_entries(UID, limit=10))[0]
    assert entry.city == "Cologne" and entry.country_code == "DE" and abs(entry.latitude - COLOGNE[0]) < 1e-6
    assert entry.rating == 5 and entry.weather_summary == ""
    stamp = datetime.fromtimestamp(entry.created_at, bot_module.ZoneInfo("Europe/Berlin"))
    assert stamp.date() == yesterday and stamp.hour == 12        # noon by Cologne's clock


def test_log_saves_nothing_when_the_place_or_the_day_cannot_be_read(world):
    assert "Nothing was saved" in call(world, "log", note="hm", place="Atlantis")[0]
    assert "Nothing was saved" in call(world, "log", note="hm", when="next blue moon")[0]
    assert "Nothing was saved" in call(world, "log", note="hm", when=(TODAY + timedelta(days=400)).isoformat())[0]
    assert run(world.storage.get_journal_entries(UID, limit=10)) == []


def test_a_plain_log_calls_the_journal_exactly_as_before(world, monkeypatch):
    seen = []

    async def log_user_moment(**kwargs):
        seen.append(kwargs)
        return SimpleNamespace(id=7, title="Belltown", body=kwargs["note"], rating=None, weather_summary="")

    monkeypatch.setattr(world.agent, "log_user_moment", log_user_moment)
    assert "Saved to Travel Journal #7" in call(world, "log", note="Great tacos")[0]
    assert seen == [{"user_id": UID, "note": "Great tacos", "rating": None, "media_url": None, "entry_type": "note"}]


def test_past_day_reads_what_a_journal_note_means():
    today = date(2026, 11, 29)
    assert bot_module.past_day("yesterday", today) == date(2026, 11, 28)
    assert bot_module.past_day("Today", today) == today
    assert bot_module.past_day("3 days ago", today) == date(2026, 11, 26)
    assert bot_module.past_day("11/13", today) == date(2026, 11, 13)
    assert bot_module.past_day("12/25", today) == date(2025, 12, 25)      # the last Christmas, not the next
    assert bot_module.past_day("Nov 13", today) == date(2026, 11, 13)
    assert bot_module.past_day("2027-01-01", today) is None                # the future
    assert bot_module.past_day("soonish", today) is None


def test_digest_with_a_place_asks_for_that_visit(world):
    asked = []

    async def place_digest(uid, focus, days=None):
        asked.append((focus.city, days))
        return "📓 **Journal digest — Cologne, Germany**\nA fine day."

    async def build_digest(uid, since, until, kind="day"):
        asked.append(("here", round((until - since) / 86400), kind))
        return "A day at home."

    world.bot.updates = SimpleNamespace(place_digest=place_digest, build_digest=build_digest)
    assert call(world, "digest", place="Cologne")[0].startswith("📓 **Journal digest — Cologne, Germany**")
    call(world, "digest", place="Cologne", days=3)
    assert "couldn't find **Atlantis**" in call(world, "digest", place="Atlantis")[0]
    assert "last 1 day(s)" in call(world, "digest")[0]
    assert "last 4 day(s)" in call(world, "digest", days=4)[0]
    assert asked == [("Cologne", None), ("Cologne", 3), ("here", 1, "day"), ("here", 4, "trip")]


# =========================================================================== failures and limits
def test_a_command_that_breaks_says_so(world, monkeypatch):
    def boom(_uid):
        raise RuntimeError("the trips file is on fire")

    monkeypatch.setattr(trips, "trips_overview", boom)
    assert call(world, "trip list") == [bot_module.OOPS]

    async def no_place(*_args, **_kwargs):
        raise OSError("map down")

    monkeypatch.setattr(world.agent.places, "resolve", no_place)
    assert call(world, "briefing", place="Cologne") == [bot_module.OOPS]
    assert call(world, "log", note="x", place="Cologne") == [bot_module.OOPS]


NAME = re.compile(r"^[-_a-z0-9]{1,32}$")


def _walk(commands, prefix=""):
    for cmd in commands:
        if isinstance(cmd, app_commands.Group):
            yield prefix + cmd.name, cmd
            yield from _walk(cmd.commands, f"{prefix}{cmd.name} ")
        else:
            yield prefix + cmd.name, cmd


def test_every_slash_command_fits_discords_limits(world):
    top = world.bot.tree.get_commands()
    assert len(top) <= 100
    seen = 0
    for path, cmd in _walk(top):
        seen += 1
        assert NAME.match(cmd.name), path
        assert 1 <= len(cmd.description) <= 100, f"/{path}: description has {len(cmd.description)} characters"
        if isinstance(cmd, app_commands.Group):
            assert 1 <= len(cmd.commands) <= 25, path
            continue
        params = cmd.parameters
        assert len(params) <= 25, path
        optional_seen = False
        for p in params:
            assert NAME.match(p.name), f"/{path} {p.name}"
            assert 1 <= len(p.description) <= 100, f"/{path} {p.name}: {len(p.description)} characters"
            assert len(p.choices) <= 25, f"/{path} {p.name}"
            assert not (p.required and optional_seen), f"/{path}: required option {p.name} after an optional one"
            optional_seen = optional_seen or not p.required
    assert seen > 30
    payload = [cmd.to_dict(world.bot.tree) for cmd in top]       # what the command sync sends to Discord
    assert len(json.dumps(payload)) > 1000
    for item in payload:
        assert len(json.dumps(item)) <= 8000, item["name"]        # Discord's cap per command, with room to spare
    group = world.bot.tree.get_command("trip")
    assert sorted(c.name for c in group.commands) == ["add", "edit", "list", "note", "plan", "ready", "remove", "restore",
                                                      "show", "use"]
    for name in ("show", "plan", "note", "edit", "use", "remove"):
        assert group.get_command(name)._params["trip"].autocomplete is not None, name
    for name, option in (("nearby", "place"), ("briefing", "place"), ("log", "place"), ("log", "when"),
                         ("digest", "place")):
        assert option in world.bot.tree.get_command(name)._params, f"/{name} {option}"


def test_the_help_pages_and_the_whats_new_note_fit_discords_limits(world):
    embeds = world.bot._help_embeds()
    for embed in embeds:
        assert len(embed) <= 6000 and len(embed.fields) <= 25
        assert len(embed.title or "") <= 256 and len(embed.description or "") <= 4096
        for f in embed.fields:
            assert 1 <= len(f.name) <= 256 and 1 <= len(f.value) <= 1024, f"{f.name}: {len(f.value)} characters"
    text = "\n".join(f"{f.name}\n{f.value}" for e in embeds for f in e.fields)
    assert "/trip add" in text and "🌍 Other places" in text and "any good spots in Wedding?" in text
    assert "**/trip** (" in text                                 # listed with its sub-commands
    assert bot_module.NINES_VERSION in bot_module.WHATS_NEW                 # 1.6.1: every release has its note
    assert all(len(n) <= 900 for n in bot_module.WHATS_NEW.values())
    assert "/trip add" in bot_module.WHATS_NEW["1.6.0"]


# =========================================================================== the one-time what's-new note
def test_whats_new_is_recorded_first_posted_once_and_never_in_a_rehearsal(world, monkeypatch, tmp_path):
    data = tmp_path / "live"
    monkeypatch.setattr(live_config, "DATA_DIR", data)
    posts = []

    async def announce(text):
        seen = json.loads((data / "whats_new.json").read_text(encoding="utf-8"))
        assert bot_module.NINES_VERSION in seen                  # written down BEFORE it is posted
        posts.append(text)

    bot = world.bot
    bot.announce = announce
    bot.home_channel = SimpleNamespace(id=1)
    run(bot._post_whats_new())                                   # a test run is a rehearsal: nothing
    assert posts == [] and not (data / "whats_new.json").exists()

    monkeypatch.setattr(fleet_gate, "rehearsing", lambda: False)
    bot._whats_new_done = False
    run(bot._post_whats_new())
    assert len(posts) == 1 and posts[0] == bot_module.WHATS_NEW[bot_module.NINES_VERSION]   # 1.6.1: this release's note
    assert posts[0].startswith("🆕 **")
    run(bot._post_whats_new())                                   # a reconnect
    bot._whats_new_done = False                                  # a restart
    run(bot._post_whats_new())
    assert len(posts) == 1


def test_whats_new_is_not_posted_when_it_cannot_be_recorded(world, monkeypatch, tmp_path):
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(live_config, "DATA_DIR", blocker)
    monkeypatch.setattr(fleet_gate, "rehearsing", lambda: False)
    posts = []

    async def announce(text):
        posts.append(text)

    world.bot.announce = announce
    world.bot.home_channel = SimpleNamespace(id=1)
    for _ in range(3):
        try:
            run(world.bot._post_whats_new())
        except OSError:
            pass                                                 # on_ready logs it and carries on
    assert posts == []


# =========================================================================== #break_room
class Typing:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *_exc):
        return False


def _room(world, monkeypatch, decision, facts):
    prompts = []
    asked = []

    async def answer(prompt, kind="owner"):
        prompts.append(prompt)
        return "PASS"

    async def place_facts(text):
        asked.append(text)
        if isinstance(facts, Exception):
            raise facts
        return facts

    bot = world.bot
    bot.roundtable = SimpleNamespace(decide=lambda msg: decision, prompt_for=lambda msg, d: "ROOM PROMPT",
                                     is_pass=lambda reply: True)
    monkeypatch.setattr(bot, "_roundtable_answer", answer)
    monkeypatch.setattr(world.agent, "public_place_context", place_facts)
    message = SimpleNamespace(
        author=SimpleNamespace(id=UID, display_name="Owner", bot=False), content="NineS, any good ramen in Shinjuku?",
        created_at=SimpleNamespace(timestamp=lambda: time.time()), channel=SimpleNamespace(typing=lambda: Typing()))
    run(bot._on_roundtable_message(message))
    return prompts, asked


def test_break_room_gets_public_place_facts_only_when_owner_asks_nines_by_name(world, monkeypatch):
    prompts, asked = _room(world, monkeypatch, Decision("answer", must_answer=True), "=== PLACE FACTS ===")
    assert prompts == ["ROOM PROMPT\n\n=== PLACE FACTS ==="] and asked == ["NineS, any good ramen in Shinjuku?"]
    for decision in (Decision("answer", must_answer=False), Decision("peer_reply", peer="Zapp")):
        prompts, asked = _room(world, monkeypatch, decision, "=== PLACE FACTS ===")
        assert prompts == ["ROOM PROMPT"] and asked == []


def test_break_room_answers_without_place_facts_when_they_fail_or_are_not_text(world, monkeypatch):
    for facts in ("", RuntimeError("map down"), MagicMock()):
        prompts, _asked = _room(world, monkeypatch, Decision("answer", must_answer=True), facts)
        assert prompts == ["ROOM PROMPT"]
