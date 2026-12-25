"""5.9.0: /today, /spent and /find on Discord, with stand-ins for Discord itself."""
import asyncio
import itertools
from types import SimpleNamespace

import pytest

from services import on_discord, spending, trip as trips
from tests.support_v2 import UID, run
from tests.unit.test_phone_contract import full, world  # noqa: F401

_ids = itertools.count(1)


class Sender:
    def __init__(self):
        self.cards, self.said, self.private = [], [], []

    async def send(self, content=None, embed=None, view=None, ephemeral=False):
        self.cards.append(embed)
        self.said.append(content or "")
        self.private.append(ephemeral)
        return SimpleNamespace(edit=None)


class Bot:
    """Only what on_discord uses of the real one."""

    def __init__(self, pocket):
        self.pocket, self.commands, self.home = pocket, {}, Sender()
        self.tree = SimpleNamespace(command=self._command)

    def _command(self, name, description):
        assert len(description) <= 100

        def keep(fn):
            self.commands[name] = fn
            return fn
        return keep

    def _guarded(self, label):
        return lambda fn: fn

    def out(self, interaction):
        return self.home


def call(bot, name, user=UID, **options):
    deferred = []

    async def defer(ephemeral=False, thinking=False):
        deferred.append(ephemeral)
    inter = SimpleNamespace(user=SimpleNamespace(id=user), id=next(_ids), response=SimpleNamespace(defer=defer), followup=Sender())

    async def go():
        await bot.commands[name](inter, **options)
    asyncio.run(go())
    return inter.followup, deferred


@pytest.fixture
def bot(full):                                                              # noqa: F811
    b = Bot(full.phone)
    on_discord.register(b)
    return b


def test_today_shows_the_next_stop_the_booking_and_the_money(bot):
    call(bot, "today")
    card = bot.home.cards[0]
    assert card.title.startswith("🗺️ ") and "➡️ **[Miradouro da Graça](https://www.google.com/maps/dir/" in card.description
    fields = {f.name: f.value for f in card.fields}
    assert "**8:30 PM** Dinner with fado · Rua dos Remédios" in fields["Booked"] and "$7.44 of $" in fields["Money"]
    whole = card.description + "".join(fields.values())
    assert "SECRET-7" not in whole and "38.71," not in whole.replace("maps/dir/", "")


def test_been_there_moves_the_card_on(bot):
    async def go():
        view = on_discord.TodayView(bot, UID, await bot.pocket.look())
        assert [b.label for b in view.children] == ["Take me to Miradouro da Graça", "Been there"]
        shown, refused = [], []

        async def nothing():
            return None

        async def edit(embed, view):
            shown.append(embed)

        async def send_message(text, ephemeral):
            refused.append(ephemeral)
        response = SimpleNamespace(defer=nothing, send_message=send_message)
        await view.been(SimpleNamespace(user=SimpleNamespace(id=UID + 1), response=response, edit_original_response=edit))
        assert refused == [True] and not shown
        await view.been(SimpleNamespace(user=SimpleNamespace(id=UID), response=response, edit_original_response=edit))
        assert "✅ ~~Miradouro da Graça~~" in shown[0].description and view.children == []
    run(go())
    assert any(trips.list_trips(UID)[0].been.values())


def test_a_day_without_a_plan_says_what_to_do(bot):
    trips.update_trip(UID, trips.list_trips(UID)[0].id, itinerary="", places=[], bookings=[])
    call(bot, "today")
    assert "There is no plan for today" in bot.home.cards[0].description


def test_a_cost_is_written_and_summed(bot):
    call(bot, "spent", what="12.50 USD lunch")
    card = bot.home.cards[0]
    assert "✅ Lunch: 12.50 USD" in card.description and "**$20** of $900" in card.description and "Food and drink: $19.94" in card.description
    call(bot, "spent")
    assert "✅" not in bot.home.cards[1].description and len(trips.list_trips(UID)[0].spent) == 2


def test_a_cost_that_cannot_be_read_or_has_no_trip(bot):
    call(bot, "spent", what="lunch")
    assert bot.home.said[0].startswith("❌") and len(trips.list_trips(UID)[0].spent) == 1
    trips.remove_trip(UID, trips.list_trips(UID)[0].id)
    call(bot, "spent")
    assert "none is saved yet" in bot.home.said[1]


def test_find_answers_only_the_one_who_asked(bot):
    followup, deferred = call(bot, "find", words="fado")
    assert deferred == [True] and followup.private == [True] and not bot.home.cards
    assert "🎫 **Dinner with fado**" in followup.cards[0].description and "SECRET-7" in followup.cards[0].description
    followup, _ = call(bot, "find", words="zebra")
    assert "Nothing of yours" in followup.cards[0].description


def test_nobody_else_and_nothing_before_the_engine_is_up(bot):
    followup, _ = call(bot, "find", user=UID + 1, words="fado")
    assert followup.cards == [None] and "belongs to" in followup.said[0]
    bot.pocket = None
    for name, options in (("today", {}), ("spent", {}), ("find", {"words": "fado"})):
        followup, _ = call(bot, name, **options)
        assert followup.said == [on_discord.NOT_READY]


def test_a_card_never_grows_past_discords_limit():
    hits = [{"kind": "journal", "title": "*" * 90, "detail": "_" * 160, "more": "", "day": "2026-12-24", "at": 0}] * 12
    card = on_discord.found_card("x" * 80, hits)
    assert len(card.description) <= 4000 and "Dec 24, 2026" in card.description


@pytest.mark.parametrize("text, amount, what", [
    ("spent 12.50 on lunch", 12.5, "Lunch"), ("I paid 38 EUR for dinner.", 38, "Dinner"), ("just spent $20 on a taxi", 20, "Taxi"),
    ("I spent 1,500 yen on ramen", 1500, "Ramen"), ("paid 9 euros for the museum!", 9, "Museum")])
def test_a_message_that_says_a_cost_is_written_down(bot, text, amount, what):
    card = run(on_discord.said_cost(bot.pocket, UID, text, 1))
    row = trips.list_trips(UID)[0].spent[-1]
    assert (row["amount"], row["what"]) == (amount, what) and card.description.startswith("✅ ")


@pytest.mark.parametrize("text", ["I spent 3 days on the coast", "spent 20 minutes on hold", "how much have I spent on food?", "should I have paid 20 for that?",
                                  "I spent the day on the beach", "paid for lunch", "spent 12.50 on lunch, where can I get coffee?"])
def test_other_messages_are_left_to_nines(bot, text):
    assert run(on_discord.said_cost(bot.pocket, UID, text, 1)) is None
    assert len(trips.list_trips(UID)[0].spent) == 1


def test_a_said_cost_needs_the_owner_and_a_trip(bot):
    assert run(on_discord.said_cost(bot.pocket, UID + 1, "spent 12.50 on lunch", 1)) is None
    assert run(on_discord.said_cost(None, UID, "spent 12.50 on lunch", 1)) is None
    trips.remove_trip(UID, trips.list_trips(UID)[0].id)
    assert run(on_discord.said_cost(bot.pocket, UID, "spent 12.50 on lunch", 1)) is None


@pytest.mark.parametrize("line, local, code, what", [
    ("1500 yen ramen", "EUR", "JPY", "Ramen"), ("12 euros lunch", "USD", "EUR", "Lunch"), ("9 dollars coffee", "CAD", "CAD", "Coffee"), ("9 dollars coffee", "EUR", "USD", "Coffee"),
    ("200 pesos taxi", "PHP", "PHP", "Taxi"), ("200 pesos taxi", "EUR", "MXN", "Taxi"), ("40 pounds hotel", "EUR", "GBP", "Hotel"), ("5 pounds of cherries", "EUR", "EUR", "Pounds of cherries"),
    ("12 yens", "EUR", "JPY", "")])
def test_money_by_its_name_is_that_money(line, local, code, what):
    got = spending.read(line, local)
    assert (got["currency"], got["what"]) == (code, what)
