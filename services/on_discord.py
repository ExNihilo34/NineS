"""5.9.0: what the desktop and the phone page can do, on Discord: `/today`, `/spent` and `/find`, and "spent 12.50 on lunch" as a message.

The three commands ask the same `services.phone.Phone` the iPhone page asks (`bot.pocket`, set by run.py), so a cost written
here counts everywhere and nothing is worked out twice. No model is asked. They answer the owner only: the command tree
refuses everybody else and every channel but NineS's own, so nothing of this can reach #break_room. `/find` looks through
bookings and the journal, so its answer is shown to the one who asked and to nobody else.
"""
from __future__ import annotations

import logging
import re
import secrets
import time
from datetime import date, datetime
from typing import Any, Optional

import discord
from discord import app_commands

from services import spending
from services.phone import PhoneError

logger = logging.getLogger(__name__)

NOT_READY = "⏳ I'm still starting up. Try again in a few seconds."
NOTHING_PLANNED = ("There is no plan for today. `/trip plan` builds one day by day for a saved trip, and *what's around me?* "
                   "works anywhere.")
MARKS = {"kept": "⭐", "trip": "✈️", "booking": "🎫", "cost": "💵", "plan": "🗺️", "journal": "📓", "stop": "📍", "phrase": "💬", "chat": "🗨️"}
BOOKED = {"flight": "✈️", "train": "🚆", "bus": "🚌", "ferry": "⛴️", "car": "🚗", "stay": "🏨", "table": "🍽️"}


# "spent 12.50 on lunch", "I paid 38 EUR for dinner". An amount, a currency or nothing, then on or for: "spent 3 days on it" is no cost.
_SPENT = re.compile(r"^(?:i\s+)?(?:just\s+)?(?:spent|paid)\s+((?:[$€£¥]\s?)?\d[\d.,]*(?:\s?[€£¥]|\s?(?:usd|eur|gbp|jpy|chf|cad|aud|mxn|thb|krw|(?:" + "|".join(spending.NAMES)
                    + r")s?))?)\s+(?:on|for)\s+(?:the\s+|an?\s+|my\s+)?([^?]{2,100})$", re.IGNORECASE)


def _safe(text: Any, size: int = 200) -> str:
    """Text of the traveler inside a card: no formatting by accident, no line breaks."""
    text = " ".join(str(text or "").split())
    return discord.utils.escape_markdown(text if len(text) <= size else text[: size - 1] + "…")


def _day(iso: str) -> str:
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return ""
    return f"{d:%b} {d.day}, {d.year}"


def today_card(seen: dict) -> discord.Embed:
    """`Phone.look()` as a card: what is next first, then the rest of the day, what is booked, and the money."""
    plan, facts, costs = seen.get("today"), seen.get("facts") or {}, seen.get("costs")
    line = " · ".join(x for x in (facts.get("weather"), facts.get("sky"), facts.get("rate")) if x)
    if not plan:
        card = discord.Embed(title="🧭 Today", description=NOTHING_PLANNED + (f"\n\n{line}" if line else ""), color=discord.Color.blurple())
    else:
        places = plan["places"]
        seen_now = sum(1 for p in places if p["been"])
        rows = []
        for p in places:
            name = _safe(p["name"], 90)
            when = f" · {_safe(p['when'], 30)}" if p["when"] else ""
            if p["been"]:
                rows.append(f"✅ ~~{name}~~")
            elif p["n"] == plan["next"]:
                rows.append(f"➡️ **[{name}]({p['go']})**{when}")
            else:
                rows.append(f"▫️ [{name}]({p['go']}){when}")
        count = f"{seen_now} of {len(places)} seen" if places else ""
        head = " · ".join(x for x in (_safe(plan["label"], 60) if plan["title"] else "", _safe(plan["trip"], 80), count) if x)
        card = discord.Embed(title=f"🗺️ {plan['title'] or plan['label'] or 'Today'}"[:250], description="\n".join([f"*{head}*", "", *rows])[:3900],
                             color=discord.Color.green() if places and seen_now == len(places) else discord.Color.blurple())
        booked = [f"{BOOKED.get(b['kind'], '🎫')} **{_safe(b['at'], 20) or 'Today'}** {_safe(b['name'], 80)}" + (f" · {_safe(b['place'], 80)}" if b["place"] else "")
                  for b in plan["booked"]]
        if booked:
            card.add_field(name="Booked", value="\n".join(booked)[:1000], inline=False)
        if line:
            card.add_field(name="Right now", value=line[:1000], inline=False)
    if costs and (costs["today"] or costs["each"] is not None):
        left = f" of ${costs['each']:,.2f} for the day" if costs["each"] is not None else ""
        card.add_field(name="Money", value=f"${costs['today']:,.2f}{left}", inline=False)
    card.set_footer(text="/spent 12.50 lunch writes down a cost · the same plan is in the desktop program and on your phone")
    return card


def money_card(trip: str, s: dict, said: str = "") -> discord.Embed:
    """What a trip costs so far: the sum, a bar when there is a budget, and what it went on."""
    parts = [f"✅ {_safe(said)}"] if said else []
    if s["budget"]:
        part = min(1.0, s["total"] / s["budget"])
        parts.append("🟦" * round(10 * part) + "⬜" * (10 - round(10 * part)) + f"  **${s['total']:,.0f}** of ${s['budget']:,.0f}")
    else:
        parts.append(f"**${s['total']:,.2f}** so far")
    if s["each"] is not None:
        days = "today is the last day" if s["days_left"] == 1 else f"{s['days_left']} days left"
        parts.append(f"${s['each']:,.2f} a day, {days}. Today so far: ${s['today']:,.2f}")
    if s["kinds"]:
        parts.append("\n".join(f"{k['name']}: ${k['usd']:,.2f}" for k in s["kinds"]))
    over = s["left"] is not None and s["left"] < 0
    card = discord.Embed(title=f"💵 {trip}"[:250], description="\n\n".join(parts)[:3900], color=discord.Color.orange() if over else discord.Color.green())
    if s["unknown"]:
        card.set_footer(text=f"{s['unknown']} without an exchange rate, so not in the sum")
    return card


async def said_cost(pocket: Any, uid: int, text: str, message_id: int) -> Optional[discord.Embed]:
    """A message that only says what something cost is written down at once, without asking a model. None: it is something else."""
    hit = _SPENT.match(" ".join(text.split()).rstrip(".! "))
    if hit is None or pocket is None or uid != pocket.desk.uid:
        return None
    t = pocket._trip()
    if t is None or t.status(pocket.desk._trip_today(t)) == "past":
        return None                                     # no trip to put it on: NineS answers as to any message
    try:
        said = (await pocket.write("cost", {"key": f"discord-{message_id}", "at": time.time(), "text": f"{hit.group(1)} {hit.group(2)}"}))["said"]
    except PhoneError:
        return None
    return money_card(t.title(), _sums(pocket, pocket._trip()), said)


def _sums(pocket: Any, t: Any) -> dict:
    return spending.summary(t.spent, t.budget, t.start_date, t.end_date, pocket.desk._trip_today(t))


def found_card(asked: str, hits: list[dict]) -> discord.Embed:
    if not hits:
        return discord.Embed(title=f"🔎 {asked}"[:250], color=discord.Color.light_grey(),
                             description="Nothing of yours has these words. I looked in your trips, bookings, costs, journal, kept places, phrases and our chats.")
    rows = []
    for h in hits[:12]:
        when = h["more"] or _day(h["day"]) or (_day(datetime.fromtimestamp(h["at"]).date().isoformat()) if h["at"] else "")
        detail = f"\n{_safe(h['detail'], 160)}" if h["detail"] and h["detail"] != h["title"] else ""
        rows.append(f"{MARKS.get(h['kind'], '•')} **{_safe(h['title'], 90)}**" + (f" · {when}" if when else "") + detail)
    text = ""
    for row in rows:                                    # whole finds only: a card holds about 4,000 characters
        if len(text) + len(row) > 3800:
            break
        text += ("\n\n" if text else "") + row
    return discord.Embed(title=f"🔎 {asked}"[:250], description=text, color=discord.Color.blurple())


class TodayView(discord.ui.View):
    """The way to the next stop, and one tap to say it is done."""

    def __init__(self, bot: Any, uid: int, seen: dict) -> None:
        super().__init__(timeout=3 * 3600)
        self.bot, self.uid, self.message = bot, uid, None
        self.fill(seen)

    def fill(self, seen: dict) -> None:
        self.clear_items()
        plan = seen.get("today")
        self.stop_ = next((p for p in plan["places"] if p["n"] == plan["next"]), None) if plan else None
        self.plan = plan
        if self.stop_ is None:
            return
        self.add_item(discord.ui.Button(label=f"Take me to {self.stop_['name']}"[:80], url=self.stop_["go"], emoji="🧭"))
        been = discord.ui.Button(label="Been there", emoji="✅", style=discord.ButtonStyle.success, custom_id="today:been")
        been.callback = self.been
        self.add_item(been)

    async def been(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.uid:
            await interaction.response.send_message("This plan belongs to someone else.", ephemeral=True)
            return
        await interaction.response.defer()
        pocket = self.bot.pocket
        try:
            await pocket.write("been", {"key": secrets.token_hex(8), "trip": self.plan["id"], "date": self.plan["date"], "name": self.stop_["name"]})
        except PhoneError as exc:                       # the plan changed since: the card below shows the new one
            logger.info("/today: %s", exc)
        seen = await pocket.look()
        self.fill(seen)
        await interaction.edit_original_response(embed=today_card(seen), view=self)

    async def on_timeout(self) -> None:
        for item in self.children:
            if not getattr(item, "url", None):
                item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except Exception:
                logger.debug("The /today card could not be closed", exc_info=True)


def register(bot: Any) -> None:
    """Add the three commands. `bot.pocket` is there once the engine is up; until then they say so."""
    guarded = bot._guarded

    async def ready(interaction: discord.Interaction) -> Optional[Any]:
        """The traveler's own Phone, or None after saying why not. Everything here belongs to one person."""
        pocket = bot.pocket
        if pocket is None or interaction.user.id != pocket.desk.uid:
            await interaction.followup.send(NOT_READY if pocket is None else "🔒 This belongs to NineS's owner.", ephemeral=True)
            return None
        return pocket

    @bot.tree.command(name="today", description="Today's plan of your trip: what is next, the way there, what is booked, the money")
    @guarded("today")
    async def cmd_today(interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        pocket = await ready(interaction)
        if pocket is None:
            return
        seen = await pocket.look()
        view = TodayView(bot, interaction.user.id, seen)
        view.message = await bot.out(interaction).send(embed=today_card(seen), view=view)

    @bot.tree.command(name="spent", description="Write down a cost of your trip, e.g. 12.50 lunch. Empty shows what it cost so far")
    @app_commands.describe(what="The amount and what it was, e.g. 12.50 lunch, $20 taxi or 1500 JPY ramen")
    @guarded("spent")
    async def cmd_spent(interaction: discord.Interaction, what: Optional[str] = None) -> None:
        await interaction.response.defer(thinking=True)
        pocket = await ready(interaction)
        if pocket is None:
            return
        said = ""
        if what and what.strip():
            try:
                said = (await pocket.write("cost", {"key": f"discord-{interaction.id}", "at": time.time(), "text": what}))["said"]
            except PhoneError as exc:
                await bot.out(interaction).send(f"❌ {exc}")
                return
        t = pocket._trip()
        if t is None:
            await bot.out(interaction).send("Costs belong to a trip, and none is saved yet. `/trip add` saves one.")
            return
        await bot.out(interaction).send(embed=money_card(t.title(), _sums(pocket, t), said))

    @bot.tree.command(name="find", description="Find anything of yours: a booking code, a note, a stop, a cost. Only you see the answer")
    @app_commands.describe(words="Part of a name or a word you wrote, e.g. hotel, ramen or TAP")
    @guarded("find")
    async def cmd_find(interaction: discord.Interaction, words: str) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        pocket = await ready(interaction)
        if pocket is None:
            return
        asked = " ".join(words.split())[:80]
        await interaction.followup.send(embed=found_card(asked, (await pocket.desk.recall({"q": asked}))["hits"]), ephemeral=True)
