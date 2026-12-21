"""NineS 2.8.0: /help as one short card with page buttons, and /help find:<word>."""
from __future__ import annotations

from types import SimpleNamespace

import discord

import bot as bot_module
from tests.support_v2 import UID, command, interaction, make_world, run


def test_the_start_card_is_short_and_names_the_basics(tmp_path):
    world = make_world(tmp_path)
    card = world.bot.help_start_embed()
    assert "start here" in card.title and len(card.fields) == 5 and len(card) < 1500
    text = "\n".join(f.value for f in card.fields)
    for word in ("/tracker", "/trip list", "/journal", "/health", "/whatsnew"):
        assert word in text
    assert bot_module.NINES_VERSION in card.footer.text
    index = dict(world.bot.command_index())
    for field in card.fields:                                # every command the card names really exists
        for token in field.value.split("`"):
            if token.startswith("/"):
                assert token in index, token


def test_help_sends_one_card_with_four_page_buttons(tmp_path):
    world = make_world(tmp_path)
    sent = []

    class Out:
        async def send(self, content=None, **kwargs):
            sent.append(kwargs)
            return SimpleNamespace(edit=None)

    world.bot.out = lambda interaction: Out()
    inter, _ = interaction()
    run(command(world, "help").callback(inter))
    assert len(sent) == 1 and "start here" in sent[0]["embed"].title
    view = sent[0]["view"]
    assert [b.label for b in view.children] == ["Start here", "What I can do", "Commands", "Settings & upkeep"]
    assert len(view.pages) == 4 and view.children[0].style == discord.ButtonStyle.primary


def test_a_button_turns_the_page_in_place_and_only_for_the_owner(tmp_path):
    world = make_world(tmp_path)

    async def scenario():
        view = bot_module.HelpView(world.bot)
        edits, refusals = [], []

        async def edit_message(**kwargs):
            edits.append(kwargs)

        async def send_message(content=None, **kwargs):
            refusals.append((content, kwargs))

        owner = SimpleNamespace(user=SimpleNamespace(id=UID), response=SimpleNamespace(edit_message=edit_message, send_message=send_message))
        await view.children[2].callback(owner)
        assert edits[0]["embed"].title == "📋 Commands" and view.children[2].style == discord.ButtonStyle.primary
        assert view.children[0].style == discord.ButtonStyle.secondary
        if world.bot.cfg.allowed_discord_user_ids:
            stranger = SimpleNamespace(user=SimpleNamespace(id=UID + 1), response=owner.response)
            await view.children[1].callback(stranger)
            assert len(edits) == 1 and refusals and refusals[0][1].get("ephemeral") is True
        marks = []

        async def edit(**kwargs):
            marks.append(kwargs)

        view.message = SimpleNamespace(edit=edit)
        await view.on_timeout()
        assert all(item.disabled for item in view.children) and marks
    run(scenario())


def test_help_find_lists_matching_commands_name_matches_first(tmp_path):
    world = make_world(tmp_path)
    found = world.bot.help_search_embed("  Trip ")
    lines = found.description.split("\n")
    assert "Trip" in found.title and lines[0].startswith("`/trip") and len(lines) <= 15
    assert any("/trip add" in line for line in lines)
    assert "/health" in world.bot.help_search_embed("/health").description
    nothing = world.bot.help_search_embed("zzzqqq")
    assert "No command mentions" in nothing.title and "plain words" in nothing.description
    assert len(command(world, "help").description) <= 100


def test_help_find_goes_through_the_command(tmp_path):
    world = make_world(tmp_path)
    sent = []

    class Out:
        async def send(self, content=None, **kwargs):
            sent.append(kwargs)

    world.bot.out = lambda interaction: Out()
    inter, _ = interaction()
    run(command(world, "help").callback(inter, "journal"))
    assert len(sent) == 1 and "journal" in sent[0]["embed"].title and "view" not in sent[0]
