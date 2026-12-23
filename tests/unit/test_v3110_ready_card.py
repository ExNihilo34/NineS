"""NineS 3.11.0: `/trip ready`, the same list as in the desktop program, as a card with a menu."""
import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("discord")

import bot as nines_bot
from services import checklist, trip as trips
from services.trip import Trip


@pytest.fixture
def saved(tmp_path, monkeypatch):
    monkeypatch.setattr(trips, "TRIPS_FILE", tmp_path / "trips.json")
    t = trips.save_trip(5, Trip.from_dict({"destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 1, "lon": 2}))
    return trips.update_trip(5, t.id, todo=checklist.starter("PT"))


def test_the_menu_is_the_list(saved):
    async def run():
        view = nines_bot.ReadyView(SimpleNamespace(), 5, saved.id)
        assert [o.label for o in view.menu.options] == view.shown == [i["text"][:100] for i in saved.todo]
        view.apply({0, 2})
        view._fill()
        now = trips.list_trips(5)[0].todo
        assert [i["text"] for i in now if i["done"]] == [saved.todo[0]["text"], saved.todo[2]["text"]]
        assert [o.default for o in view.menu.options].count(True) == 2 and view.menu.options[-1].default      # done sinks
        card = view.embed()
        assert f"**2 of {len(now)}** done" in card.description and "✅" in card.description and "Lisbon" in card.title
        view.apply(set())                                                          # taking a tick away works as well
        assert checklist.ready(trips.list_trips(5)[0].todo)[0] == 0
    asyncio.run(run())


def test_more_than_the_menu_can_show_and_a_trip_that_is_gone(saved):
    async def run():
        many = [{"text": f"thing {n} " + "x" * 120, "done": False, "by": 1} for n in range(30)] + [{"text": "old", "done": True, "by": 1}]
        trips.update_trip(5, saved.id, todo=many)
        view = nines_bot.ReadyView(SimpleNamespace(), 5, saved.id)
        assert len(view.menu.options) == 25 and all(len(o.label) <= 100 for o in view.menu.options)
        view.apply({24})
        now = trips.list_trips(5)[0].todo
        assert sum(i["done"] for i in now) == 2 and now[-1]["done"]                 # what was not shown stays as it was
        assert len(view.embed().description) <= 4000
        trips.remove_trip(5, saved.id)
        view._fill()
        assert "gone" in view.embed().title and not view.children
        view.apply({0})                                                            # no error
    asyncio.run(run())


def test_only_its_owner_can_tick(saved):
    async def run():
        view, said = nines_bot.ReadyView(SimpleNamespace(), 5, saved.id), []

        async def refuse(text, ephemeral=False):
            said.append((text, ephemeral))
        await view._picked(SimpleNamespace(user=SimpleNamespace(id=6), response=SimpleNamespace(send_message=refuse)))
        assert said and said[0][1] and checklist.ready(trips.list_trips(5)[0].todo)[0] == 0
    asyncio.run(run())
