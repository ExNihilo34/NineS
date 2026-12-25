from __future__ import annotations

import asyncio
import functools
import inspect
import io
import json
import time
import re
import logging
from datetime import date, datetime, timedelta
from typing import Any, Callable, Literal, Optional
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands

import nines
from config import Config
from services.agent import TravelCompanionAgent
from services.location import LocationService, extract_shared_location
from services.fleet_gate import OWNER, PEER
from services.llm import usage_scope
from services import checklist, notices, on_discord, meeting as meeting_room
from services import metrics
from services import partners
from services import trip as trips
from services.phone_photos import why_not
from services.roundtable import Message as RtMessage, Roundtable, parse_peers
from services.storage import CompanionStorage
from services.weather_currency import WeatherAndCurrencyService

logger = logging.getLogger("nines.bot")

# Version string posted on startup and written to health.json (Claudia's heartbeat patch).
NINES_VERSION = nines.RUNTIME_VERSION

# logs\metrics.jsonl lives in the agent's own folder, whatever the working directory is.
AGENT_DIR = Path(__file__).resolve().parent

BOT_NAME = "NineS"
# Home channel: new name first, then the name it had while the agent was called 9S.
HOME_CHANNEL_NAMES = ("nines", "9s")
LEGACY_CHANNEL_NAMES = ("9s",)
# Only a bot still called this (the old name, any case) is renamed to BOT_NAME on start-up.
LEGACY_BOT_NAMES = ("9s",)

POSITIVE_EMOJIS = {"👍", "❤️", "❤", "🔥", "⭐", "🌟", "🙌", "✅"}
NEGATIVE_EMOJIS = {"👎", "🔇", "⏳", "❌", "😕"}
JOURNAL_EMOJIS = {"📓", "📔", "📖", "📌"}

IMAGE_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/heic",
    "image/heif",
}


# --- 1.6.0 -------------------------------------------------------------------
OOPS = "⚠️ Something went wrong on my side. Try again in a moment."
BAD_DATES = "❌ I couldn't read those dates. Use something like `11/13` and `11/19`, or `2026-11-13`."

# Posted once in #nines after an update (see _post_whats_new). Keep each note under 900 characters.
WHATS_NEW = {
    "1.6.0": (
        "🆕 **What's new in NineS 1.6.0**\n"
        "**✈️ Trip planner.** I now keep as many trips as you like. Tell me about one (*I'm going to Tokyo "
        "March 3–10*) or use `/trip add`: I save it, count down to it (a heads-up 14, 7 and 1 days before) "
        "and build its day-by-day plan when you ask (*plan my Tokyo trip*). `/trip list` shows them all, and "
        "*note for Tokyo: book teamLab* keeps a to-do with the trip.\n"
        "**🌍 Other places.** Ask about anywhere, not only where your phone is: *any good spots in Wedding?*, "
        "*best ramen in Shinjuku*, *brief me on Lisbon*, *what did I do in Munich?* "
        "`/nearby`, `/briefing`, `/log` and `/digest` take a `place:` too.\n"
        "`/help` has the details."
    ),
    # 1.6.1 (2026-12-09): only the shared #break_room rules changed (roundtable.py revision 4).
    "1.6.1": (
        "🆕 **NineS 1.6.1**: a small update to the #break_room rules all the agents share. "
        "`@Zapp !news` and `@Meowth !news` now work there (the market news those two keep). "
        "Nothing about trips, places or your journal changed."
    ),
    # 1.6.2 (2026-12-11): fixes under the hood only (weather retry, background tasks, heartbeat).
    "1.6.2": (
        "🆕 **NineS 1.6.2**: small fixes under the hood. A weather lookup that gets no answer is tried "
        "once more, and my log now says why a lookup failed. "
        "Nothing about trips, places or your journal changed."
    ),
    # 2.0.0 (2026-12-20): the public GitHub line and the PC's own line became one program again.
    "2.0.0": (
        "🆕 **NineS 2.0.0**: a tidy-up under the hood, and a new look for the phone page.\n"
        "**📱 Location page.** `/tracker` opens a cleaner page that shows *Last sent 12 seconds ago*, "
        "says in plain words when something is off, and picks live tracking back up by itself.\n"
        "**🧰 Updates.** One installer now handles every version and goes back by itself if a new one "
        "does not start. Nothing about trips, places or your journal changed."
    ),
    "2.1.0": (
        '🆕 **NineS 2.1.0**: a check-up you can ask for.\n'
        "**🩺 `/health`** shows one card: green, amber or red, with a line each for Discord, the AI, your phone's link, the daily notes, the chat budget and the backup. `@NineS !status` in #break_room shows it too (without the phone line).\n"
        '**📱 Which phone.** Each location point now remembers which device sent it, so two phones on one link can be told apart.'
    ),
    "2.2.0": (
        '🆕 **NineS 2.2.0**: lighter on its feet.\n'
        '**📍 `/tracker`** is rewritten in plain words, easiest way first, with a button that opens the location page.\n'
        '**⚡ Less wasted work.** Background location points from OwnTracks no longer trigger a weather and exchange-rate lookup that nobody saw, and when the weather service is down I wait two minutes before asking it again (showing the last reading meanwhile).'
    ),
    "2.3.0": (
        '🆕 **NineS 2.3.0**: I notice when your phone goes quiet.\n'
        '**📵 Quiet-phone heads-up.** If your phone has sent no location for 48 hours I tell you once (in the daytime), and once more when it is back. `/settings set phone_quiet_hours 24` changes the wait; `0` turns it off.\n'
        '**⚙️ `/settings view`** is now one tidy card, grouped by topic, and each line shows the exact name to type after `/settings set`.'
    ),
    "2.4.0": (
        '🆕 **NineS 2.4.0**: a clearer status report on the PC.\n'
        "**🖥️ The PC's status script** (`windows\\ops_status.ps1`) now says the verdict first, *NineS is OK* or what is wrong and what to do about it, then one coloured line per check: version, background task, restart loop, process, heartbeat and the phone link. `-Brief` leaves the log lines out.\n"
        'Nothing about trips, places or your journal changed.'
    ),
    "2.5.0": (
        '🆕 **NineS 2.5.0**: I keep my own numbers now.\n'
        '**📊 `/health` shows the last 7 days**: location points per day as a tiny bar chart, which commands you used and whether any failed, how many questions I answered and how fast, and weather hiccups. Counts only: no text, no places.\n'
        '**🧭 Better upgrades.** The same numbers feed a weekly brief, so each new version starts from what really happened.'
    ),
    "2.6.0": (
        '🆕 **NineS 2.6.0**: catch up on what you missed.\n'
        '**📚 `/whatsnew`** shows what changed in this version as a card, lists the versions before it, and `/whatsnew version:2.1.0` opens any of them. After an update that jumps several versions I also post one short list of everything in between.\n'
        '**🧹 A calmer log.** A dropped Discord connection is now one warning line (and counted on `/health`) instead of a long error, so real errors stand out.'
    ),
    "2.7.0": (
        '🆕 **NineS 2.7.0**: a status page for your phone.\n'
        '**🩺 Status page.** `/tracker` now has a second button, *Status page*: one screen in your browser with a green, amber or red light, a line per check and the last 7 days. It refreshes by itself, works in light and dark, and never shows where you are. *Add to Home Screen* makes it one tap.\n'
        '**🔗** It also links straight to the location page.'
    ),
    "2.8.0": (
        '🆕 **NineS 2.8.0**: an easier `/help`.\n'
        '**🧭 Start here.** `/help` now opens one short card with the five things worth knowing, and buttons that turn to the full guide in place (what I can do, every command, settings) instead of three long cards at once.\n'
        '**🔎 Find a command.** `/help find:trip` lists every command about a word.'
    ),
    "2.9.0": (
        '🆕 **NineS 2.9.0**: the redesign, rounded off.\n'
        '**🔗 Linked up.** The location page now links to the status page and back, so both are one tap apart.\n'
        '**🧰 Safer updates.** Before installing, the installer says in plain words what is missing from my settings (for example a home location), without showing any secret.\n'
        'New since 1.6.2: `/health`, the status page, `/whatsnew`, a shorter `/help`, a quiet-phone heads-up and less wasted work. `/whatsnew` has the details.'
    ),
    "2.10.0": (
        '🆕 **NineS 2.10.0**: the NineS app for your iPhone.\n'
        '• `/tracker` has a new **📱 iPhone app** button. Open it in Safari, tap Share › *Add to Home Screen*, and NineS gets its own icon.\n'
        '• Three tabs: **Here** (where I last heard from you, Check in, Brief me here), **Trips** (every saved trip with its countdown) and **Status** (the green, amber or red check-up).\n'
        '• It remembers your private link on the phone, opens on the tab you used last, and never shows coordinates or addresses.'
    ),
    "2.11.0": (
        "🆕 **NineS 2.11.0**: written at home by Oracle, and your phone's photos in the journal.\n"
        '• Everything I write (chat, briefs, digests, #break_room) now comes from **Oracle** on your Mac mini, with whatever model it has loaded. It costs nothing per word.\n'
        '• Web questions still work: I look them up and hand Oracle the results, with links under the answer.\n'
        '• Journal digests now include the **photos and videos you take**, matched to where and when you took them. Oracle looks at the best shot of each moment, and a few of them come with the digest.\n'
        '• If the Mac mini is off, Claude stands in. `/health` shows who wrote last and how the photos are doing.'
    ),
    "3.0.0": (
        '🆕 **NineS 3.0.0**: I have my own window on your PC now.\n'
        '• A real Windows program, not a web page: nine screens for today, chat, map, places nearby, trips, journal, toolkit, my health and settings.\n'
        '• **Your trail on a real map**, day by day or all of it, with every stop and city.\n'
        '• **Ctrl+K** finds anything: a page, a tool, or just a question for me.\n'
        '• Everything I do on Discord works there too: briefings, check-in, digests, phrases with sound, the taxi card, the offline pack.\n'
        "• It opens even when I'm not running, shows what I saved, and has a Start button.\n"
        '• Place searches no longer fail when the free map servers are down.\n'
        'Open it with the **NineS** shortcut in my folder.'
    ),
    "3.1.0": (
        '🆕 **NineS 3.1.0**: frosted glass, and opening hours you can read.\n'
        '• Cards over a map are real frosted glass now, and the page goes softly out of focus behind a dialog.\n'
        '• **Nearby says "Open until 7 PM" or "Opens at 7 AM"** instead of "Mo-Fr 07:00-19:00".\n'
        '• The chat shows what you asked ("How do I say: the check, please"), not my own instructions.\n'
        "• The calendar for a trip's last day opens at the first day.\n"
        '• Places you stayed are listed by street address, so you can tell them apart.'
    ),
    "3.2.0": (
        '🆕 **NineS 3.2.0**: look back, and play your trail.\n'
        '• **Looking back** (Journal): miles for every day, the hours you move, the addresses that got most of your time, your biggest day and your farthest stop. Click a place to see it on the map.\n'
        '• **Play the trail** (Map): watch your days run across the map, with the date and time. Pause it, drag it, or speed it up.\n'
        '• Flights are counted apart from the ground, and false GPS jumps no longer draw lines across the ocean.\n'
        '• While NineS is off, saved trips show plain dates and a countdown.'
    ),
    "3.3.0": (
        '🆕 **NineS 3.3.0**: trip plans you can walk through, and safer facts.\n'
        '• **A plan is now a timeline**: morning, afternoon, evening, with numbered places that match the numbers on the map. Click one to fly there.\n'
        '• **Fixed: web searches.** Plans and reports were looking up the wrong words, so they rarely found real events. Now they do, with links.\n'
        '• **Fixed: plugs and voltage.** NineS could guess these. For 70 countries they now come from public tables, and it never fills gaps from memory.\n'
        '• **Keep a plan in Discord** with one button.\n'
        "• The plan opens at today's day while you're on the trip, and works while NineS is off."
    ),
    "3.4.0": (
        '🆕 **NineS 3.4.0**: read answers while they are being written.\n'
        '• **No more long waits.** In the desktop program, chat answers, briefings, trip plans, digests and stories appear word by word.\n'
        '• **Stop really stops.** The Stop button now also ends the work inside NineS and gives you your question back to change.\n'
        '• **Cleaner answers.** Codes like "(D1)" that sometimes slipped into an answer are gone, also from older chats.\n'
        '• Pages that are loading shimmer the way they should.'
    ),
    "3.5.0": (
        '🆕 **NineS 3.5.0**: a living sky, and a taxi card you can trust.\n'
        "• **The sky on your Today screen**: the sun's path with sunrise and sunset, warm light at dusk, and rain or snow while it falls outside.\n"
        '• **Taxi card, rebuilt**: before, the address was written by the AI and could be wrong. Now it comes straight from the map, big, in the local script.\n'
        '• **Scan to connect your phone**: Settings shows a code for your camera.\n'
        '• **NineS learns more carefully**: one question no longer becomes a rule.'
    ),
    "3.6.0": (
        '🆕 **NineS 3.6.0**: safer when it matters, and your photos.\n'
        '• **Emergency numbers** for more than 150 countries and territories, each used only where two public lists agree.\n'
        '• **Real hospitals first**: places with an emergency room come before clinics, and real pharmacies before herb shops.\n'
        "• **Photos in your journal** (desktop): your phone's pictures by time and place. macOS has to allow it first; the page tells you which switch.\n"
        '• **Nearby** no longer misses the closest places in busy streets when it uses the free map.'
    ),
    "3.7.0": (
        '🆕 **NineS 3.7.0**: get ready, one tick at a time.\n'
        '• **A "get ready" list for every trip** (desktop, Trips): made for the destination, with your own things added. The countdown notes here say what\'s still left.\n'
        '• **Nearby starts with ideas that fit the hour**: breakfast in the morning, the way home at night.\n'
        '• **"Open now" means it**: on the free map it used to list closed places too.\n'
        '• **"Pick for me"** now chooses from the list you\'re looking at.'
    ),
    "3.8.0": (
        '🆕 **NineS 3.8.0**: the window has a message center.\n'
        '• **A bell in the desktop program**: morning briefs, trip countdowns, digests, arrivals and warnings are now listed there too, with the new ones marked. They still come to Discord as before.\n'
        '• **Windows notifications** when something new arrives and the window is open but not in front (Settings turns them off).\n'
        "• **An icon near the clock** while the window is open: open NineS, what's nearby, ask something."
    ),
    "3.9.0": (
        '🆕 **NineS 3.9.0**: the weather, hour by hour.\n'
        '• **"Dry until about 3 PM, then rain. Take a warm coat and an umbrella."** Today in the desktop program now says it in one line, with a chart of the next 24 hours.\n'
        '• **Better answers here too**: I now know the coming hours, so "will it rain tonight?" gets a real answer.\n'
        '• **Three steps to start** for a fresh NineS: where you are, your phone, your next trip.'
    ),
    "3.10.0": (
        '🆕 **NineS 3.10.0**: usable without a mouse, and money over time.\n'
        '• **Is it a good moment to change money?** The Toolkit shows how the rate moved in three months, in one line and a chart ("1 USD buys 6% more EUR than three months ago").\n'
        '• **The whole window works with the keyboard**: Tab no longer gets stuck in the chat box and the page follows along. Names for screen readers are checked on every page.\n'
        '• **Light look**: green, amber and red text is easier to read.'
    ),
    "3.11.0": (
        '🆕 **NineS 3.11.0**: get ready from your phone.\n'
        '• **`/trip ready`** shows what is left to do before a trip, here on Discord. Tap the menu to tick things off; it is the same list as in the desktop program. `add:` puts something of your own on it.\n'
        '• **Trip countdowns** now point to that list, or offer to make one.\n'
        '• **The right "good morning"**: the desktop greeting goes by the clock where you are, not where the PC is.'
    ),
    "3.12.0": (
        '🆕 **NineS 3.12.0**: the desktop window is there at once.\n'
        '• **No empty start**: the window opens with your last Today screen and fills in what is new a moment later.\n'
        '• **A calmer entrance**: everything settles into place once, or not at all if you turned animations off.\n'
        '• **Tried for real**: phrases spoken aloud, pasted pictures and saved files.'
    ),
    "3.13.0": (
        '🆕 **NineS 3.13.0**: what the weather will probably be like on a trip.\n'
        '• **What to expect**: for a trip further away than the forecast, NineS now shows how warm, cold and wet those dates really were in the last five years, and what to pack. On the desktop, in `/trip show`, and for writing the plan.\n'
        '• **Fewer guesses**: the day-by-day plan used to describe "typical weather" from memory. Now it gets the records.\n'
        '• **Looks**: slim scroll bars that hide when not needed; golden stars and sun in the light look.'
    ),
    "3.14.0": (
        '🆕 **NineS 3.14.0**: help without waiting.\n'
        '• **Emergency on the desktop**: the number to call and the address where you are stand there at once, even while NineS is off. Hospitals and pharmacies follow when the map answers. Before, everything waited for the map.\n'
        '• **Small window**: the hint for an icon no longer covers the icon above it.\n'
        '• **Looking back** no longer says the farthest place twice.'
    ),
    "3.15.0": (
        '🆕 **NineS 3.15.0**: the right time in your journal.\n'
        '• **Journal, stops and the trail player** on the desktop now show the time it was at that place. Before, a 9:33 AM coffee in Lisbon read "1:33 AM" on a PC in Seattle.\n'
        '• NineS asks the weather service once per area which time zone it is in, then remembers it.'
    ),
    "3.15.1": (
        '🆕 **NineS 3.15.1**: a program of its own on your PC.\n'
        '• **Open NineS from the NineS shortcut**: today, chat, map, places nearby, trips, journal, toolkit. Its own window, no browser.\n'
        '• **Always comes back**: after a crash or `/restart`, NineS could stay off since 2.11.0, because its restarter waited for the connection to the Mac to end. Fixed.\n'
        '• **New here on Discord**: `/trip ready`, a list to tick off before a trip.'
    ),
    "3.15.2": (
        '🆕 **NineS 3.15.2**: two honest little things.\n'
        '• **Today** no longer asks you to connect a phone that is already connected.\n'
        '• **How NineS is** says so when the Mac refuses to show your phone photos, and what to switch on.'
    ),
    "4.0.0": (
        '🆕 **4.0.0**: the window is rebuilt around one map.\n'
        '• **Here** joins Today, Map, Nearby and Ask. The map stays; the panel beside it changes.\n'
        '• **One box** for everything: type "ramen" and press Enter to find it, or ask a question. Ctrl+Enter always asks.\n'
        '• Click a place, then **Ask about it**: the answer comes beside the map, and Esc takes you back to the list.\n'
        "• Five pages instead of nine: Here, Trips, Journal, Toolkit, NineS (settings, health, what's new).\n"
        '• On a wide screen the conversation has its own column.'
    ),
    "4.1.0": (
        '🆕 **4.1.0**: trips moved onto the map.\n'
        '• Every stop of a day has its number on the map, joined in the order you see them. **All** shows the whole trip, numbered by day.\n'
        "• **Open the day's route** puts a day's stops into Google Maps as one route.\n"
        '• The days, the list to get ready and what is good to know each have their own tab. On a wide screen you see the days and the list side by side.\n'
        '• All trips sit on a world map with the days left until each one.'
    ),
    "4.2.0": (
        '🆕 **4.2.0**: keep the places you like.\n'
        '• **Keep** on any place in a search puts it on your list, with a note if you want one. The star beside the search box opens the list.\n'
        '• Kept places are gold on the map. When one is close to where you are, it is on the first screen.\n'
        '• Going there on a trip? What you kept goes into the plan when it is written.\n'
        '• Searching for museums finds museums. Before, every tiled wall and plaque counted as one.'
    ),
    "4.3.0": (
        '🆕 **4.3.0**: the journal, day by day.\n'
        "• Every day in one list: where you stopped and what you wrote, in the order it happened. The map beside it draws that day's walk and follows as you read.\n"
        '• Click a stop or a note to see it on the map, or a pin to find its line.\n'
        '• An entry can now be **changed** or **taken out**, with an Undo.\n'
        '• In Looking back, click a day in the calendar to read it.'
    ),
    "4.4.0": (
        '🆕 **4.4.0**: a toolkit that works when it matters.\n'
        '• **Say it** is now a phrasebook: every phrase stays, with how to say it and its sound, and plays again with no signal. One button adds twelve essentials for where you are or for your next trip.\n'
        '• **Show it big** fills the screen with a phrase or your taxi card, to hold up to somebody.\n'
        '• **Emergency** puts hospitals and pharmacies on the map.\n'
        "• The list of tools already says the number to call and today's rate.\n"
        '• The offline pack carries your phrases.'
    ),
    "4.5.0": (
        '🆕 **4.5.0**: the day you are on.\n'
        "• While a trip is on, the first screen shows **today's plan**: what is behind you, what is next, how far it is, and one button to get there.\n"
        '• Places tick themselves once your phone has stayed there. You can tick them by hand, too.\n'
        '• The day changes at the time of the place, not at home.\n'
        "• **To my calendar**, under a trip's days, saves the trip as a file any calendar opens.\n"
        '• Numbers on the map are easier to read.'
    ),
    "4.6.0": (
        '🆕 **4.6.0**: bookings in your trips.\n'
        '• **Add** under *Booked*: paste the text of a flight, hotel or restaurant confirmation. You see what was read, correct it, and only then is it kept.\n'
        "• Every booking stands on its day, with its time and a button that copies the booking code. Today's are on the first screen, too.\n"
        '• The day-by-day plan is written around them, and the calendar file and offline pack carry them.\n'
        '• Codes and times that are not in your text are left out, and card numbers are blanked before anything is read.'
    ),
    "4.7.0": (
        '🆕 **4.7.0**: searches that are there at once.\n'
        '• Look for a café you looked for before, and the last answer is on the screen immediately while the map services are asked again.\n'
        '• When they are busy, or there is no internet, the last answer stays, and it says how old it is.\n'
        '• Opening hours are worked out for the time it is there now, not copied from yesterday.\n'
        '• **Find a place** lists what you looked for lately. *Forget these* empties the list.'
    ),
    "4.8.0": (
        '🆕 **4.8.0**: answers you can walk to.\n'
        '• When I name places I looked up, they stand under the answer with a number, and the map shows them with the same number.\n'
        '• Click one for the distance, the opening hours, directions, or to keep it.\n'
        '• It works for older answers too, and while I am off.\n'
        '• Only places I really looked up on the map get a number.'
    ),
    "4.9.0": (
        '🆕 **4.9.0**: what the trip costs.\n'
        '• Trips has a new part, **Money**. Type `12.50 lunch` and press Enter: the local currency, the kind and the dollars are filled in.\n'
        "• Set a budget and see what is left for each day. Your first screen shows today's share.\n"
        '• One bar shows where it went, and the list can be saved for a spreadsheet.\n'
        '• The dollars stay as they were on the day you wrote it down.'
    ),
    "5.0.0": (
        '🆕 **5.0.0**: one search for everything that is yours.\n'
        '• Press **Ctrl K** and type a few letters: a booking code, a journal note, a kept place, a cost, a phrase, a stop or something you once asked.\n'
        '• Enter opens it in the right place: the day of the trip, the day in the journal, the spot on the map.\n'
        "• Accents don't matter: `sao miguel` finds São Miguel.\n"
        '• It works without internet and while the background part of the program is off.'
    ),
    "5.1.0": (
        '🆕 **5.1.0**: write now, the rest comes after.\n'
        '• A journal note is saved the moment you press Save. The weather is added a little later.\n'
        '• Press **Later** and an unfinished note waits for you, even after a restart.\n'
        '• **Where**: one click files the note at a stop from today or yesterday, with its hour.\n'
        '• In the Journal, a pencil on every stop starts a note about it.'
    ),
    "5.2.0": (
        '🆕 **5.2.0**: larger text and buttons.\n'
        '• Under NineS, Settings, **Text and buttons**: 110, 125 or 150 percent, for the whole window. It closes for a moment and comes back in the new size, on the same page.\n'
        '• Only sizes that fit your screen are offered.\n'
        '• The window can be made lower than before, so it fits small laptop screens.'
    ),
    "5.3.0": (
        '🆕 **5.3.0**: the iPhone app, rebuilt.\n'
        '• **Today\'s plan** with the next stop, "Take me there" and "Been there", what is booked today, and what the trip costs.\n'
        '• **+** writes down a cost ("12.50 lunch") or a journal note with stars.\n'
        '• **It opens without a signal.** What you write stays on the phone and goes out by itself later, with the time and the place where you wrote it.\n'
        '• Nothing to install: open the icon you already have. No icon yet? `/tracker`, then **iPhone app**.'
    ),
    "5.4.0": (
        '🆕 **5.4.0**: your phrasebook on the iPhone.\n'
        '• **Say it**, new in the bar at the bottom: every sentence in your book, with how it sounds. Tap one to show it big.\n'
        "• **It works without a signal**, because the book is on the phone. **Hear it** uses the iPhone's own voice.\n"
        '• With a signal you can write a new sentence there, or add the twelve essentials for your next country.\n'
        '• *Status* moved: tap the little light at the top right.'
    ),
    "5.5.0": (
        "🆕 **5.5.0**: change a trip's plan by hand.\n"
        '• **Move** a stop to another day or time, or **Take out** what does not fit. Pick a stop under a day in Trips to see the buttons.\n'
        '• **Put it in the plan**: the small calendar beside a place you found or kept. NineS points out the day that already goes closest to it.\n'
        '• It happens at once, no writing and no waiting, and everything else in the plan stays as it was. **Undo** takes the last change back.\n'
        '• A trip with dates and no plan can be filled by hand, too.'
    ),
    "5.6.0": (
        '🆕 **How the trip went**\n'
        "• Open a trip that has started or ended and pick **So far** or **How it went**: each day with its miles, the places you saw, your notes and what it cost. Pick a day and the map shows that day's way.\n"
        '• **Save as a booklet** makes a PDF with the map, your days and your notes, to keep or to send to someone. Booking codes stay out.\n'
        '• What an iPhone app can ask of NineS is now written down and stays the same from here on.'
    ),
    "5.7.0": (
        '🆕 **Near me, on the phone**\n'
        '• The iPhone page has a row of buttons for what a traveler needs: food, coffee, a restroom, a pharmacy, cash, groceries, or any word you type. Touch a place and Maps takes you there.\n'
        '• **Kept** shows the places you like, sorted by how far they are from you. That works without a signal, too.\n'
        "• Touch the star beside a place to keep it. It is on the PC's map a moment later."
    ),
    "5.8.0": (
        '🆕 **5.8.0**: a tidy page for NineS itself.\n'
        '• The NineS page is a list now: health, news, what it learned, and every group of settings. Each line says how it stands, such as "Dark, 100%" or "Everything works".\n'
        '• Click a line and only that part opens beside it. No more scrolling past everything to reach one switch.\n'
        '• **Ctrl+K finds a setting.** Type "radius" or "countdown" and it opens at the right line.'
    ),
    "5.9.0": (
        '🆕 **5.9.0**: your day and your money, here on Discord.\n'
        '• `/today` shows today\'s plan: what is next with the way there, what is booked, and the money left for the day. One tap says "been there".\n'
        '• Write *spent 12.50 on lunch* and it is in your trip. `/spent` does the same and shows the sum so far.\n'
        '• `/find` looks through everything of yours: bookings, notes, stops, costs, phrases. Only you see the answer.\n'
        '• *1500 yen ramen* is yen now. The word was read past, and the amount was taken for the local money.'
    ),
    "5.10.0": (
        '🆕 **5.10.0**: the tools know your trips.\n'
        '• A taxi card for a hotel you booked is one click. It goes to the address in your booking, never to a hotel that only has the same name.\n'
        '• *Before a trip* and *Report on a place* offer the places you are going to, with the day filled in.\n'
        '• A trip that is going on says "Now" in the list. It said "-1 days".\n'
        '• A plan that comes out the same as before is said in one line, no longer as a wall of red text.'
    ),
    "5.11.0": (
        '🆕 **5.11.0**: room for a wide screen, and a map that is there at once.\n'
        '• On a very wide window the map stays beside every tool and beside *Looking back*. Click a place there and the map goes to it.\n'
        '• The NineS page shows its health, what is new and what it learned next to each other, instead of an empty half.\n'
        '• After a jump to another place the map is complete in under a second. It took one to six before.'
    ),
    "5.12.0": (
        '🆕 **5.12.0**: clear from the first minute.\n'
        '• When NineS is off and there is nothing saved yet, every page says so and what to do. Before, there were empty panels and a *One moment…* that never ended.\n'
        '• The red line at the top says once that NineS is off. The same message no longer pops up on every page.\n'
        '• *Money* starts with euros and dollars until your place is known. It used to turn 100 dollars into 100 dollars.'
    ),
    "5.12.1": (
        '🆕 **5.12.1**: the last check before release.\n'
        '• Two files had checksums that a fresh copy of NineS could not match. They match now, and a release with such files is refused.\n'
        '• Nothing else changes for you.'
    ),
    "5.13.0": (
        '🆕 **5.13.0**: connecting a phone, step by step.\n'
        '• *NineS*, then *Your phone*: choose the iPhone app, OwnTracks or one of the pages. The steps stand on the left, the code to scan on the right.\n'
        '• The code is private, so it hides when you leave the page, and by itself after three minutes.'
    ),
}


def past_day(text: str, today: Optional[date] = None) -> Optional[date]:
    """The day a `/log when:` means: "today", "yesterday", "3 days ago" or a date. A date typed without a
    year is the last time that day came round (a journal note is about the past). None when it cannot be
    read or lies in the future."""
    today = today or date.today()
    t = " ".join((text or "").lower().split())
    if t in ("today", "now"):
        return today
    if t == "yesterday":
        return today - timedelta(days=1)
    if m := re.fullmatch(r"(\d{1,3}) days? ago", t):
        return today - timedelta(days=int(m[1]))
    day = trips.parse_date(t, today)
    if day is None:
        return None
    if day > today and not re.search(r"\d{4}|^\d{1,2}/\d{1,2}/\d{2}$", t):
        try:
            day = day.replace(year=day.year - 1)
        except ValueError:
            return None
    return day if day <= today else None


_MD_LINK = re.compile(r"\]\((https?://[^)\s>]+)\)")
_BARE_URL = re.compile(r"(?<![<(\w])(https?://[^\s)>\]]+)")


def suppress_link_previews(text: str) -> str:
    """Stop Discord from adding a preview card for every link (the stack of
    "Google Maps" cards under a reply): [name](<url>) and <url> don't unfurl."""
    text = _MD_LINK.sub(r"](<\1>)", text)
    return _BARE_URL.sub(r"<\1>", text)


def split_discord_message(text: str, max_len: int = 1950) -> list[str]:
    """Safely chunk responses exceeding Discord's 2000-character message limit."""
    text = suppress_link_previews(text)
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_len:
        split_idx = remaining.rfind("\n", 0, max_len)
        if split_idx == -1:
            split_idx = max_len
        chunks.append(remaining[:split_idx].strip())
        remaining = remaining[split_idx:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


class _SafeSender:
    """Wraps wherever a reply goes and splits anything over Discord's 2000-character
    limit into several messages, so no command can fail with "Must be 2000 or fewer"
    (which leaves Discord stuck on "thinking...")."""

    def __init__(self, target) -> None:  # type: ignore[no-untyped-def]
        self._target = target

    async def send(self, content: Optional[str] = None, **kwargs):  # type: ignore[no-untyped-def]
        if content is None or len(content) <= 2000:
            return await self._target.send(content, **kwargs)
        chunks = split_discord_message(content)
        msg = await self._target.send(chunks[0], **kwargs)
        extra = {k: v for k, v in kwargs.items() if k == "ephemeral"}
        for chunk in chunks[1:]:
            await self._target.send(chunk, **extra)
        return msg


class _RoutedFollowup:
    """Stands in for interaction.followup: posts into the NineS home channel instead.

    The first post also resolves the slash command's "thinking..." state with a
    short pointer, so the command doesn't hang where it was typed.
    """

    def __init__(self, interaction: discord.Interaction, channel: discord.abc.Messageable) -> None:
        self.interaction = interaction
        self.channel = channel
        self._acked = False

    async def send(self, content: Optional[str] = None, **kwargs):  # type: ignore[no-untyped-def]
        if kwargs.get("ephemeral"):
            # Private replies (e.g. anything containing secrets) stay where they were asked.
            return await self.interaction.followup.send(content, **kwargs)
        kwargs.pop("thinking", None)
        kwargs.pop("ephemeral", None)
        msg = await self.channel.send(content, **kwargs)
        if not self._acked:
            self._acked = True
            try:
                await self.interaction.followup.send(f"📨 Answered in {msg.jump_url}", ephemeral=True)
            except Exception:
                pass
        return msg


class OwnerOnlyTree(app_commands.CommandTree):
    """Rejects slash commands from anyone not in ALLOWED_DISCORD_USER_IDS, and any typed
    in a server channel other than #nines (DMs still work)."""

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        allowed = getattr(self.client, "cfg", None)
        allowed_ids = allowed.allowed_discord_user_ids if allowed else frozenset()
        if allowed_ids and interaction.user.id not in allowed_ids:
            await interaction.response.send_message(
                "🔒 NineS is a private travel companion and only answers its owner.", ephemeral=True
            )
            return False
        if interaction.guild_id is not None and not (
            interaction.channel is not None and self.client.is_own_channel(interaction.channel)
        ):
            # Autocomplete runs through here too and can't take a message; only answer real commands.
            if interaction.type is discord.InteractionType.application_command:
                await interaction.response.send_message("🛰️ Use NineS's commands in #nines.", ephemeral=True)
            return False
        return True

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        """A slash command that fails without its own @guarded wrapper still answers, instead of leaving
        "NineS is thinking..." up forever (discord.py's default only logs)."""
        name = interaction.command.qualified_name if interaction.command is not None else "?"
        logger.error("/%s failed", name, exc_info=error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(OOPS)
            else:
                await interaction.response.send_message(OOPS, ephemeral=True)
        except Exception:
            logger.debug("Could not report that /%s failed", name, exc_info=True)


def settings_embed(saved: dict, defaults: dict) -> discord.Embed:
    """2.3.0: /settings view as one card, grouped by what the settings are about. Each line shows the value
    and the exact name to type after `/settings set`."""
    from services import live_config
    embed = discord.Embed(title="⚙️ NineS settings", color=0x6EA8FF,
                          description="Change one with `/settings set`, put it back with `/settings reset`.")
    for title, keys in live_config.sections():
        rows = []
        for key in keys:
            spec = live_config.SETTINGS[key]
            if key in saved:
                value = f"**{live_config.describe(key, saved[key])}** ✏️"
            else:
                value = f"{live_config.describe(key, defaults.get(key))}"
            rows.append(f"**{spec.label}** · {value}\n-# `{key}` · {spec.help}")
        embed.add_field(name=title, value="\n".join(rows)[:1024], inline=False)
    embed.set_footer(text="✏️ = changed by you. Briefing values you set win over what NineS has learned.")
    return embed


def tracker_message(url: str, api_url: str, owntracks_url: str, uid: int, token: str,
                    dwell_minutes: int, distance_m: int) -> str:
    """2.2.0: what /tracker says. Three ways to share the phone's location, easiest first, in plain words."""
    return (
        "📍 **Connect your phone's location**\n"
        "Only you can see this message. Pick one way:\n\n"
        "📱 **The NineS app.** Tap **iPhone app** below, open it in Safari, then Share › *Add to Home "
        "Screen*. Today's plan, costs, notes and check-in behind one icon, also without a signal.\n\n"
        "**1 · Easiest: the location page**\n"
        f"Tap the button below (or [open it here](<{url}>)), then **Start live tracking**. "
        "It works while the page is open. Tip: *Add to Home Screen* makes it one tap next time.\n\n"
        "**2 · Hands-free: the OwnTracks app** (keeps working with the phone locked)\n"
        "In OwnTracks choose mode **HTTP** and paste this address:\n"
        f"`{owntracks_url}`\n\n"
        "**3 · iOS Shortcuts**\n"
        f"Send a POST to `{api_url}` with this JSON body:\n"
        "```json\n"
        f'{{\n  "user_id": {uid},\n  "token": "{token}",\n  "lat": <Current Latitude>,\n  "lon": <Current Longitude>\n}}\n'
        "```\n"
        "🔒 Keep these links private: anyone who has them can post locations as you.\n"
        f"When you stay **{dwell_minutes}+ minutes** somewhere new (more than {distance_m} m from the last "
        "briefing), I post a neighborhood briefing and log the stop for `/recap` and `/journal`. "
        "`/health` shows when I last heard from your phone, and the **Status page** button shows the same "
        "check-up in your browser (it never shows where you are)."
    )


HELP_START = (            # 2.8.0: the "start here" card of /help
    ("💬 Ask anything", "*Where should I eat?* · *Is it safe to walk here at night?* · *What's on tonight?* A photo of a menu or sign works too."),
    ("📍 Share your location", "`/tracker` connects your phone once. After that I know where you are and brief you on new places."),
    ("✈️ Plan a trip", "*I'm going to Tokyo March 3 to 10* saves it. *Plan my Tokyo trip* builds it day by day. `/trip list` shows all. On the way, `/today` shows what is next, and `/spent` writes down a cost like *12.50 lunch*."),
    ("📓 Keep a journal", "`/log` saves a moment, `/journal` shows the day, `/recap` tells the story of a trip."),
    ("🩺 Is everything OK?", "`/health` checks me over. `/whatsnew` shows what changed. `/settings view` shows what you can tune."),
)


class HelpView(discord.ui.View):
    """2.8.0: /help as one card with buttons that turn its pages in place."""

    LABELS = (("Start here", "🧭"), ("What I can do", "🛰️"), ("Commands", "📋"), ("Settings & upkeep", "🛠️"))

    def __init__(self, bot: "TravelCompanionBot") -> None:
        super().__init__(timeout=900)
        self.bot = bot
        self.pages = [bot.help_start_embed(), *bot._help_embeds()]
        self.message: Any = None
        for index, (label, emoji) in enumerate(self.LABELS[: len(self.pages)]):
            button = discord.ui.Button(label=label, emoji=emoji, custom_id=f"help:{index}",
                                       style=discord.ButtonStyle.primary if index == 0 else discord.ButtonStyle.secondary)
            button.callback = self._turner(index)
            self.add_item(button)

    def _turner(self, index: int):  # type: ignore[no-untyped-def]
        async def turn(interaction: discord.Interaction) -> None:
            if not self.bot.is_allowed(interaction.user.id):
                await interaction.response.send_message("This guide belongs to someone else.", ephemeral=True)
                return
            for i, item in enumerate(self.children):
                item.style = discord.ButtonStyle.primary if i == index else discord.ButtonStyle.secondary
            await interaction.response.edit_message(embed=self.pages[index], view=self)
        return turn

    async def on_timeout(self) -> None:
        for item in self.children:
            item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass


class ReadyView(discord.ui.View):
    """3.11.0: `/trip ready`: the trip's "get ready" list as a card. What is picked in the menu is what is done."""

    SHOWN = 25                                          # Discord's limit for one menu

    def __init__(self, bot: "TravelCompanionBot", uid: int, trip_id: str) -> None:
        super().__init__(timeout=1800)
        self.bot, self.uid, self.trip_id = bot, uid, trip_id
        self.message: Any = None
        self._fill()

    def _trip(self) -> Any:
        return next((t for t in trips.list_trips(self.uid) if t.id == self.trip_id), None)

    def _fill(self) -> None:
        self.clear_items()
        t = self._trip()
        items = t.todo if t else []
        self.shown = ([i["text"] for i in items if not i["done"]] + [i["text"] for i in items if i["done"]])[: self.SHOWN]
        if not self.shown:
            return
        done = {i["text"] for i in items if i["done"]}
        menu = discord.ui.Select(
            placeholder="Tap to tick things off", min_values=0, max_values=len(self.shown),
            options=[discord.SelectOption(label=text if len(text) <= 100 else text[:97] + "...", value=str(n), default=text in done)
                     for n, text in enumerate(self.shown)])
        menu.callback = self._picked
        self.menu = menu
        self.add_item(menu)

    async def _picked(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.uid:
            await interaction.response.send_message("This list belongs to someone else.", ephemeral=True)
            return
        self.apply({int(v) for v in self.menu.values})
        self._fill()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    def apply(self, picked: set[int]) -> None:
        """The menu's picks are the things that are done; what it did not show stays as it was."""
        t = self._trip()
        if t is None:
            return
        done = {text: n in picked for n, text in enumerate(self.shown)}
        trips.update_trip(self.uid, t.id, todo=[{**i, "done": done.get(i["text"], i["done"])} for i in t.todo])

    def embed(self) -> discord.Embed:
        t = self._trip()
        if t is None:
            return discord.Embed(title="That trip is gone", description="`/trip list` shows the ones you have.", color=discord.Color.orange())
        done, total = checklist.ready(t.todo)
        days = t.days_until()
        bar = "🟩" * round(10 * done / max(1, total)) + "⬜" * (10 - round(10 * done / max(1, total)))
        now = [i for i in t.todo if not i["done"] and days is not None and i["by"] >= days]
        later = [i for i in t.todo if not i["done"] and i not in now]
        parts = [f"{bar}  **{done} of {total}** done"]
        for title, rows, mark in (("Due now", now, "🔸"), ("Still to do", later, "▫️"), ("Done", [i for i in t.todo if i["done"]], "✅")):
            if rows:
                parts.append(f"**{title}**\n" + "\n".join(f"{mark} {i['text']}" for i in rows))
        card = discord.Embed(title=f"🧳 Ready for {t.title()}?", description="\n\n".join(parts)[:4000], color=discord.Color.blurple() if done < total else discord.Color.green())
        card.set_footer(text="/trip ready add: puts something of your own on it. The same list is in the desktop program.")
        return card

    async def on_timeout(self) -> None:
        for item in self.children:
            item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass


PRESENCE = "the map"            # Discord shows "Watching the map" next to NineS (Zapp: the markets, Key: the kitchen)


class TravelCompanionBot(commands.Bot):
    """NineS Discord Travel Companion Bot with Camera Vision, Travel Journal, and Autonomous Strategy."""

    pocket: Any = None                                   # 5.9.0: services.phone.Phone, set by run.py; /today, /spent and /find ask it

    def __init__(
        self,
        config: Config,
        storage: CompanionStorage,
        location_service: LocationService,
        weather_currency: WeatherAndCurrencyService,
        agent: TravelCompanionAgent,
    ) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        intents.dm_messages = True
        intents.reactions = True
        super().__init__(command_prefix="!", intents=intents, tree_cls=OwnerOnlyTree, status=discord.Status.online,
                         activity=discord.Activity(type=discord.ActivityType.watching, name=PRESENCE))

        self.cfg = config
        self.storage = storage
        self.location_service = location_service
        self.weather_currency = weather_currency
        self.agent = agent
        self.home_channel: Optional[discord.TextChannel] = None
        self._routers: dict[int, _RoutedFollowup] = {}
        # Set by run.py: the proactive-update scheduler (/digest) and proposal writer (/propose).
        self.updates: Any = None
        self.proposals: Any = None
        # Covers every "!" command, the built-in !help included.
        self.add_check(self._only_in_nines)
        # #agents: the channel shared with Owner, Zapp, Key and Meowth (off until AGENTS_CHANNEL_ID is set).
        self.roundtable = Roundtable(
            "NineS", config.agents_channel_id, parse_peers(config.agent_peers),
            config.discord_default_user_id, str(config.db_path.parent),
        )
        self._roundtable_task: Optional[asyncio.Task] = None
        # 1.5.0: NineS's seat in the meeting room (services/meeting.py), set up on the first on_ready.
        self.meeting: Any = None
        self._meeting_task: Optional[asyncio.Task] = None
        self._meeting_channel_id: int = 0
        # Set by run.py: starts the health.json heartbeat. Called once, on the first
        # on_ready, so a bot that never connects never looks healthy to Claudia.
        self.on_ready_callback: Optional[Callable[[], object]] = None
        self._ready_callback_done = False
        self._whats_new_done = False      # 1.6.0: the one-time "what's new" note (see _post_whats_new)
        self._started_at = time.time()
        # Set by run.py: the same facts /health on the web server shows (2.1.0: also behind the /health command).
        self.status_report: Optional[Callable[[], Any]] = None
        self._register_commands()
        on_discord.register(self)

    def set_ready_callback(self, fn: Optional[Callable[[], object]]) -> None:
        """Register what to run once Discord has connected (the heartbeat start)."""
        self.on_ready_callback = fn
        self._ready_callback_done = False

    async def _fire_ready_callback(self) -> None:
        if self._ready_callback_done or self.on_ready_callback is None:
            return
        self._ready_callback_done = True
        try:
            result = self.on_ready_callback()
            if inspect.isawaitable(result):
                await result
            logger.info("Heartbeat started after Discord connected.")
        except Exception:
            logger.exception("Could not start the heartbeat after on_ready")

    def in_agents_channel(self, channel) -> bool:  # type: ignore[no-untyped-def]
        return self.roundtable.enabled and channel.id == self.roundtable.channel_id

    def is_own_channel(self, channel) -> bool:  # type: ignore[no-untyped-def]
        """#nines (and its threads) or #agents: the only server channels NineS acts in."""
        return self.in_nines_channel(channel) or self.in_agents_channel(channel)

    def in_nines_channel(self, channel) -> bool:  # type: ignore[no-untyped-def]
        """True for NineS's own channel (DISCORD_ALERT_CHANNEL_ID) and threads inside it.
        Matched by ID only, so other agents' channels never count, whatever they're named."""
        want = self.cfg.discord_alert_channel_id
        if not want:
            return False
        return channel.id == want or getattr(channel, "parent_id", None) == want

    async def _only_in_nines(self, ctx: commands.Context) -> bool:
        return ctx.guild is None or self.in_nines_channel(ctx.channel)

    async def _resolve_home_channel(self) -> None:
        """Find the channel every NineS message goes to (#nines in the Agents server)."""
        ch = None
        if self.cfg.discord_alert_channel_id:
            ch = self.get_channel(self.cfg.discord_alert_channel_id)
            if ch is None:
                try:
                    ch = await self.fetch_channel(self.cfg.discord_alert_channel_id)
                except Exception as exc:
                    logger.error("Couldn't open DISCORD_ALERT_CHANNEL_ID: %s", exc)
        elif self.cfg.discord_home_channel:
            want_guild = self.cfg.discord_home_guild.lower()
            want_channel = self.cfg.discord_home_channel.lower()
            # The agent was renamed 9S -> NineS: accept the channel under either name.
            names = [want_channel] + [n for n in HOME_CHANNEL_NAMES if want_channel in HOME_CHANNEL_NAMES and n != want_channel]
            for name in names:
                for g in self.guilds:
                    if want_guild and g.name.lower() != want_guild:
                        continue
                    ch = discord.utils.find(lambda c, n=name: c.name.lower() == n, g.text_channels)
                    if ch:
                        break
                if ch:
                    break
            if ch is None:
                seen = "; ".join(
                    f"{g.name}: " + ", ".join("#" + c.name for c in g.text_channels) for g in self.guilds
                ) or "no servers"
                logger.error(
                    "Couldn't find #%s in server '%s'. Channels NineS can see: %s",
                    self.cfg.discord_home_channel, self.cfg.discord_home_guild or "(any)", seen,
                )
        if isinstance(ch, discord.TextChannel):
            self.home_channel = ch
            logger.info("All NineS messages will be posted in #%s (%s)", ch.name, ch.guild.name)
            perms = ch.permissions_for(ch.guild.me)
            if not (perms.send_messages and perms.view_channel):
                logger.error("NineS can't send messages in #%s. Give its role View + Send in that channel.", ch.name)
        elif ch is not None:
            logger.error("The configured NineS channel isn't a normal text channel; replying in place instead.")

    def out(self, interaction: discord.Interaction):  # type: ignore[no-untyped-def]
        """Where a slash command's output goes: the home channel if there is one."""
        if self.home_channel is None or interaction.channel_id == self.home_channel.id or (
            interaction.channel is not None and self.in_agents_channel(interaction.channel)
        ):
            return _SafeSender(interaction.followup)
        # One router per command, so the "Answered in #nines" pointer is posted only once.
        routed = self._routers.get(interaction.id)
        if routed is None:
            if len(self._routers) > 200:
                self._routers.clear()
            routed = self._routers[interaction.id] = _RoutedFollowup(interaction, self.home_channel)
        return _SafeSender(routed)

    def is_allowed(self, user_id: int) -> bool:
        allowed = self.cfg.allowed_discord_user_ids
        return not allowed or user_id in allowed

    async def setup_hook(self) -> None:
        if not self.cfg.allowed_discord_user_ids:
            logger.warning(
                "DISCORD_DEFAULT_USER_ID is not set, so ANY Discord user who can reach this bot "
                "can use it (and your AI API credits). Set it in .env to lock NineS to you."
            )
        if not self.cfg.discord_alert_channel_id:
            logger.warning(
                "DISCORD_ALERT_CHANNEL_ID is not set, so NineS ignores every server message "
                "(DMs still work). Put #nines's channel ID in .env."
            )
        if self.cfg.agents_channel_id and not self.roundtable.enabled:
            logger.warning(
                "AGENTS_CHANNEL_ID is set but AGENT_PEERS is missing NineS (or DISCORD_DEFAULT_USER_ID is "
                "blank), so #agents is off."
            )
        try:
            synced = await self.tree.sync()
            logger.info("Synced %d NineS slash commands with Discord.", len(synced))
        except Exception as exc:
            # Don't take the whole bot down if command registration fails;
            # DMs and @mentions still work without slash commands.
            logger.error(
                "Slash command sync failed (%s). Make sure the bot was invited with the "
                "'applications.commands' scope.", exc
            )

    async def _apply_branding(self) -> None:
        """Make the Discord side say NineS (renamed from 9S): bot username, server nickname, home channel.
        Each step is skipped once done, and a failure only logs what to do by hand. Only a bot still
        called 9S is renamed; a bot you named yourself keeps its name."""
        if self.user and self.user.name.lower() in LEGACY_BOT_NAMES:
            try:
                await self.user.edit(username=BOT_NAME)
                logger.info("Renamed the Discord bot to %s.", BOT_NAME)
            except discord.HTTPException as exc:
                logger.warning(
                    "Couldn't rename the bot to %s (%s). Rename it in the Developer Portal > Bot > Username.",
                    BOT_NAME, exc.text or exc,
                )
        for g in self.guilds:
            me = g.me
            if me is not None and me.nick and "9s" in me.nick.lower():
                try:
                    await me.edit(nick=None)
                except discord.HTTPException:
                    logger.warning("Couldn't clear the old '%s' nickname in %s; change it in Server Settings.", me.nick, g.name)
        ch = self.home_channel
        if ch is not None and ch.name.lower() in LEGACY_CHANNEL_NAMES:
            try:
                await ch.edit(name=HOME_CHANNEL_NAMES[0], reason="9S was renamed to NineS")
                logger.info("Renamed #%s to #%s.", LEGACY_CHANNEL_NAMES[0], HOME_CHANNEL_NAMES[0])
            except discord.HTTPException:
                logger.warning(
                    "Couldn't rename #%s to #%s (NineS needs 'Manage Channels' for that). "
                    "Rename it yourself: right-click the channel > Edit Channel. NineS finds it under either name.",
                    ch.name, HOME_CHANNEL_NAMES[0],
                )

    async def on_ready(self) -> None:
        logger.info("NineS online as %s (ID: %s)", self.user, self.user.id if self.user else "?")
        await self._resolve_home_channel()
        # Only now, connected to Discord, does health.json start being written.
        await self._fire_ready_callback()
        # Startup line in #nines: a fallback heartbeat for Claudia's Deployer (docs/HEARTBEAT_PATCH.md).
        try:
            await self.announce(f"NineS v{NINES_VERSION} up")
        except Exception:
            logger.exception("Could not post the startup line (NineS keeps working)")
        try:
            await self._post_whats_new()
        except Exception:
            logger.exception("Could not post the what's-new note (NineS keeps working)")
        if self.roundtable.enabled and self._roundtable_task is None:
            self._roundtable_task = self.loop.create_task(self._roundtable_loop(), name="roundtable")
            logger.info("#agents is on: NineS answers there and may write to the other agents once a day.")
        if self._meeting_task is None:
            self._start_meeting_room()
        try:
            await self._apply_branding()
        except Exception:
            logger.exception("Rename to NineS on Discord failed (NineS keeps working)")
        names = ", ".join(g.name for g in self.guilds) or "none"
        logger.info("NineS is in %d Discord server(s): %s", len(self.guilds), names)
        if self.user:
            invite = discord.utils.oauth_url(
                self.user.id,
                permissions=discord.Permissions(
                    view_channel=True, send_messages=True, read_message_history=True,
                    create_public_threads=True, send_messages_in_threads=True,
                    add_reactions=True, attach_files=True, embed_links=True,
                ),
                scopes=("bot", "applications.commands"),
            )
            if not self.guilds:
                logger.warning("NineS isn't in any server yet. Invite it with: %s", invite)
            else:
                logger.info("Invite link for another server: %s", invite)

    # ------------------------------------------------------------------------
    # 2.1.0: the check-up ("is everything working?")
    # ------------------------------------------------------------------------
    async def save_plan_thread(self, user_id: int, saved: "trips.Trip", name: Optional[str] = None,
                               channel: Optional[discord.TextChannel] = None) -> tuple[str, str]:
        """A copy of a trip's plan in its own thread (from `/itinerary save` or the desktop): (title, link)."""
        s, e = saved.start_date, saved.end_date
        default = f"✈️ {saved.city}" + (
            f" · {s:%b} {s.day}–{e.day}" if s and e and s.month == e.month
            else (f" · {s:%b} {s.day}–{e:%b} {e.day}" if s and e else "")
        )
        title = (name or default).strip()[:100] or default
        thread = await (channel or self.home_channel).create_thread(
            name=title,
            type=discord.ChannelType.public_thread,
            auto_archive_duration=10080,  # 7 days; archived threads stay readable
            reason="NineS saved itinerary",
        )
        await thread.send(
            f"📌 **Saved itinerary: {saved.destination}** ({saved.date_label()})"
            + (f"\nInterests: {saved.interests}" if saved.interests else "")
        )
        for chunk in split_discord_message(saved.itinerary):
            await thread.send(chunk)
        trips.add_saved_thread(user_id, title, thread.id, thread.jump_url)
        return title, thread.jump_url

    async def health_facts(self) -> dict:
        """Plain facts for services/checkup.py. No secrets and no position: only how fresh things are."""
        facts: dict = {"version": NINES_VERSION, "uptime_s": time.time() - self._started_at}
        if self.status_report is not None:
            try:
                report = await self.status_report()
                for key in ("discord", "ai", "updates", "last_backup"):
                    if key in report:
                        facts[key] = report[key]
            except Exception:
                logger.exception("Check-up: the status report failed")
        else:
            facts["discord"] = {"ok": self.is_ready(), "state": "connected" if self.is_ready() else "connecting"}
        uid = self.cfg.discord_default_user_id
        if uid:
            try:
                point = await self.storage.last_point_info(uid)
                facts["phone"] = ({"age_s": time.time() - float(point["recorded_at"]), "device": point.get("device"),
                                   "source": point.get("source")} if point else {"age_s": None})
            except Exception:
                logger.exception("Check-up: could not read the last location point")
        try:
            facts["budget"] = await asyncio.to_thread(self.agent.chat_budget.snapshot)
        except Exception:
            logger.debug("Check-up: no chat budget", exc_info=True)
        return facts

    async def checkup_embed(self, public: bool = False) -> discord.Embed:
        from services import checkup
        result = checkup.build(await self.health_facts(), public=public)
        embed = discord.Embed(title=f"NineS check-up · {result.title}", color=result.color,
                              description="\n".join(line.render() for line in result.lines) or "Nothing to report.")
        if metrics.enabled():
            # 2.5.0: the last seven days in numbers (the shared channel never sees the phone's).
            embed.add_field(name="Last 7 days", value="\n".join(metrics.lines(metrics.summary(7), public=public))[:1024],
                            inline=False)
        if not public:
            # 2.11.0: who is writing NineS's words, and whether the phone's photos are coming through.
            lines = self.oracle_lines()
            if lines:
                embed.add_field(name="Oracle and phone photos", value="\n".join(lines)[:1024], inline=False)
        if result.footer:
            embed.set_footer(text=result.footer)
        return embed

    def oracle_lines(self) -> list[str]:
        lines: list[str] = []
        client = self.agent._client
        if client is not None and getattr(client, "name", "") == "Oracle":
            lines.append(client.status_line())
        photos = getattr(getattr(self, "updates", None), "photos", None)
        if photos is not None:
            if photos.last_error:
                lines.append(f"📸 Phone photos: {why_not(RuntimeError(photos.last_error))}")
            elif photos.last_count is None:
                lines.append("📸 Phone photos: not looked at yet since the start; the next journal digest does")
            else:
                lines.append(f"📸 Phone photos: on; the last digest found {photos.last_count}")
        return lines

    async def _post_whats_new(self) -> None:
        """1.6.0: after an update, tell the owner once in #nines what is new. The version is written to
        data/whats_new.json BEFORE the note is posted, so a file that cannot be written means no note
        rather than one note per restart. Never in tests or dry runs."""
        if self._whats_new_done:
            return
        self._whats_new_done = True
        from services import fleet_gate, live_config
        text = WHATS_NEW.get(NINES_VERSION)
        if not text or fleet_gate.rehearsing() or self.home_channel is None:
            return
        path = live_config.DATA_DIR / "whats_new.json"
        try:
            seen = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, ValueError):
            seen = {}
        if not isinstance(seen, dict):
            seen = {}
        if NINES_VERSION in seen:
            return
        from services import whatsnew
        missed = whatsnew.skipped(WHATS_NEW, list(seen), NINES_VERSION)     # 2.6.0: versions that went by unseen
        since = max((v for v in seen if whatsnew.vkey(v) < whatsnew.vkey(NINES_VERSION)), key=whatsnew.vkey, default="")
        seen[NINES_VERSION] = time.time()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(seen, indent=2), encoding="utf-8")
        tmp.replace(path)
        await self.announce(text)
        if missed:
            await self.announce(whatsnew.catch_up(WHATS_NEW, missed, since))

    def whats_new_embed(self, version: str = "") -> discord.Embed:
        """2.6.0: `/whatsnew`: one version's note as a card, with the versions before it listed below."""
        from services import whatsnew
        version = (version or "").strip().lstrip("vV") or NINES_VERSION
        versions = whatsnew.recent(WHATS_NEW, NINES_VERSION, count=25)
        if version not in WHATS_NEW:
            return discord.Embed(
                title="I have no note for that version", color=discord.Color.orange(),
                description=f"I know these: {', '.join(f'`{v}`' for v in versions)}. Try `/whatsnew` with one of them.")
        note = WHATS_NEW[version].strip()
        body = "\n".join(note.splitlines()[1:]).strip() or note
        embed = discord.Embed(title=f"🆕 NineS {version}: {whatsnew.headline(note)}"[:256], description=body[:4000],
                              color=discord.Color.blurple())
        others = [v for v in versions if v != version][:7]
        if others:
            embed.add_field(name="Other versions", inline=False,
                            value="\n".join(f"`{v}` {whatsnew.headline(WHATS_NEW[v])}" for v in others)[:1024])
        running = "the version running now" if version == NINES_VERSION else f"running now: {NINES_VERSION}"
        embed.set_footer(text=f"NineS {version} · {running} · /whatsnew version:<number> shows another")
        return embed

    async def _command_failed(self, interaction: discord.Interaction, label: str) -> None:
        """1.6.0: log what broke in a slash command and tell the user in plain words."""
        logger.exception("/%s failed", label)
        try:
            await self.out(interaction).send(OOPS)
        except Exception:
            logger.debug("Could not report that /%s failed", label, exc_info=True)

    async def _noon_on(self, user_id: int, day: date, focus: Any = None) -> float:
        """Noon of `day` as a timestamp, by the clock of the place (or of the phone), so a note logged
        for Nov 13 shows up on Nov 13 there. Never later than now."""
        spot = (focus.lat, focus.lon) if focus is not None else await self.agent._phone_position(user_id)
        zone = None
        if spot:
            try:
                weather = await self.weather_currency.get_local_weather(spot[0], spot[1])
                zone = ZoneInfo(weather.timezone) if weather and getattr(weather, "timezone", None) else None
            except Exception:
                zone = None
        noon = datetime(day.year, day.month, day.day, 12, 0, tzinfo=zone)
        return min(noon.timestamp(), time.time())

    async def send_proactive_briefing(self, user_id: int) -> bool:
        """Called by the GPS webhook server when the user's phone settles in a new neighborhood."""
        if not self.is_ready():
            return False

        try:
            briefing = await self.agent.generate_proactive_neighborhood_briefing(user_id)
            state = await self.storage.get_user_state(user_id)
            header = (
                f"🛰️ **NineS Live Location Alert — Settled in {state.neighborhood}, {state.city}**\n"
                if state
                else "🛰️ **NineS Live Location Alert**\n"
            )
            footer = "\n\n*(React 👍/👎 so NineS learns your style, or 📓 to bookmark in your Travel Journal)*"
            full_text = header + briefing + footer
            notices.add(header + briefing)

            target: Optional[discord.abc.Messageable] = self.home_channel
            if target is None and self.cfg.discord_alert_channel_id:
                ch = self.get_channel(self.cfg.discord_alert_channel_id)
                if ch is None:
                    ch = await self.fetch_channel(self.cfg.discord_alert_channel_id)
                if isinstance(ch, discord.abc.Messageable):
                    target = ch

            if target is None:
                user = self.get_user(user_id) or await self.fetch_user(user_id)
                target = user

            for chunk in split_discord_message(full_text):
                await target.send(chunk)
            return True
        except Exception as exc:
            logger.error("Failed to send proactive briefing to user %s: %s", user_id, exc)
            return False

    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        """Capture one-tap emoji feedback (👍/👎) for self-improvement or 📓 to save to Travel Journal."""
        if self.user and payload.user_id == self.user.id:
            return
        if not self.is_allowed(payload.user_id):
            return

        emoji = str(payload.emoji.name or "")
        if emoji not in (POSITIVE_EMOJIS | NEGATIVE_EMOJIS | JOURNAL_EMOJIS):
            return

        try:
            channel = self.get_channel(payload.channel_id) or await self.fetch_channel(
                payload.channel_id
            )
            if not isinstance(channel, discord.abc.Messageable):
                return
            msg = await channel.fetch_message(payload.message_id)
        except Exception:
            return

        state = await self.storage.get_user_state(payload.user_id)
        neighborhood = state.neighborhood if state else ""
        city = state.city if state else ""

        if emoji in JOURNAL_EMOJIS:
            media_url = msg.attachments[0].url if msg.attachments else None
            excerpt = msg.content or "Bookmarked photo / moment from Discord"
            await self.agent.log_user_moment(
                user_id=payload.user_id,
                note=excerpt[:800],
                media_url=media_url,
                entry_type="highlight",
            )
            try:
                await msg.add_reaction("✅")
            except Exception:
                pass
            return

        sentiment = "positive" if emoji in POSITIVE_EMOJIS else "negative"
        signals = await self.storage.log_feedback(
            user_id=payload.user_id,
            sentiment=sentiment,
            emoji=emoji,
            message_excerpt=msg.content or "",
            neighborhood=neighborhood,
            city=city,
        )
        if signals >= 4:
            self.agent._maybe_schedule_auto_evolve(payload.user_id)

    async def on_message(self, message: discord.Message) -> None:
        # Ignore Discord system messages ("pinned a message", "joined", thread created...):
        # only answer things a person actually typed.
        if message.type not in (discord.MessageType.default, discord.MessageType.reply):
            return
        if self.in_agents_channel(message.channel):
            # The other agents are bots, so this comes before the bot filter below.
            await self._on_roundtable_message(message)
            return
        if message.author.bot:
            return
        if not self.is_allowed(message.author.id):
            return

        is_dm = isinstance(message.channel, discord.DMChannel)
        if not (is_dm or self.in_nines_channel(message.channel)):
            # Another channel in the server (e.g. another agent's): stay silent.
            return
        is_mentioned = self.user is not None and self.user.mentioned_in(message)
        in_home = self.home_channel is not None and message.channel.id == self.home_channel.id
        if not (is_dm or is_mentioned or in_home):
            await self.process_commands(message)
            return

        content = message.content
        if self.user:
            content = content.replace(f"<@{self.user.id}>", "").replace(
                f"<@!{self.user.id}>", ""
            ).strip()

        # Check for attached photos (menus, street signs, receipts, train ticket machines)
        images: list[tuple[bytes, str]] = []
        first_image_url: Optional[str] = None
        for att in message.attachments[:3]:
            ctype = (att.content_type or "").split(";")[0].strip().lower()
            if ctype in IMAGE_MIME_TYPES or att.filename.lower().endswith(
                (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic")
            ):
                try:
                    img_bytes = await att.read()
                    images.append((img_bytes, ctype or "image/jpeg"))
                    if first_image_url is None:
                        first_image_url = att.url
                except Exception as exc:
                    logger.warning("Failed to read image attachment: %s", exc)

        if not content:
            if images:
                content = (
                    "Analyze this photo for an English-speaking American traveling abroad. "
                    "If it is a menu, price board, or receipt, translate the items to English, "
                    "convert every price to USD ($) using the live exchange rate, highlight top local dishes "
                    "or allergen warnings, and provide American-English phonetic pronunciation for ordering. "
                    "If it is a sign, transit screen, ticket machine, or product label, translate it and "
                    "explain step-by-step what the user should do."
                )
            else:
                content = "(The user pinged you with no text. Say hi in one short line and ask what they need.)"

        reply_channel: discord.abc.Messageable = (
            self.home_channel if (self.home_channel is not None and not in_home) else message.channel
        )
        started_at = time.time()
        async with reply_channel.typing():
            # Only a map link, or a message that is just "lat, lon", moves the stored location.
            coords = extract_shared_location(content)
            if coords:
                try:
                    geo = await self.location_service.reverse_geocode(coords[0], coords[1])
                    await self.storage.upsert_location(
                        user_id=message.author.id,
                        latitude=coords[0],
                        longitude=coords[1],
                        neighborhood=geo.neighborhood,
                        city=geo.city,
                        region=geo.region,
                        country=geo.country,
                        country_code=geo.country_code,
                        formatted_address=geo.formatted_address,
                        source="discord_link",
                        dwell_minutes_threshold=self.cfg.dwell_minutes,
                        dwell_radius_meters=self.cfg.dwell_radius_meters,
                    )
                except Exception as exc:
                    # The map service being down must not swallow the answer: reply anyway.
                    logger.warning("Could not look up the shared location; answering anyway: %s", exc)

            asked_at = time.monotonic()
            cost = None if images else await on_discord.said_cost(self.pocket, message.author.id, content, message.id)
            if cost is not None:                        # 5.9.0: "spent 12.50 on lunch" is written down, not discussed
                await reply_channel.send(embed=cost)
                return
            try:
                reply = await self.agent.ask(
                    message.author.id, content, images=images if images else None
                )
                metrics.timed("chats", time.monotonic() - asked_at)
            except Exception:
                metrics.count("chat_failures")
                logger.exception("Failed to answer message from %s", message.author.id)
                reply = "⚠️ Something went wrong on my side. Try again in a moment."
            chunks = split_discord_message(reply)
            sent = None
            if reply_channel is message.channel:
                for chunk in chunks:
                    try:
                        sent = await message.reply(chunk, mention_author=False)
                    except discord.HTTPException:
                        # The original message can't be replied to (deleted, system message...):
                        # post the answer in the channel instead of losing it.
                        sent = await message.channel.send(chunk)
                self._record_reply_seconds(sent, started_at)
            else:
                # Asked somewhere else (a DM, another channel): answer in #nines and say what it's about.
                asked = (message.content or "📷 photo").replace("\n", " ")
                quote = asked[:150] + ("…" if len(asked) > 150 else "")
                prefix = f"> {quote}\n"
                # Leave room for the quoted question so nothing gets cut off.
                chunks = split_discord_message(reply, max_len=1950 - len(prefix))
                sent = await reply_channel.send(prefix + chunks[0])
                for chunk in chunks[1:]:
                    sent = await reply_channel.send(chunk)
                self._record_reply_seconds(sent, started_at)
                try:
                    await message.add_reaction("📨")
                except Exception:
                    pass

    @staticmethod
    def _record_reply_seconds(sent, started_at: float) -> None:  # type: ignore[no-untyped-def]
        """Append reply_seconds to logs\\metrics.jsonl (Claudia's measurement). Never affects the reply."""
        try:
            nines.after_discord_reply(sent, started_at=started_at, finished_at=time.time(), base_dir=AGENT_DIR)
        except Exception:
            logger.debug("Could not record reply_seconds", exc_info=True)

    # ------------------------------------------------------------------------
    # #agents: the channel shared with Owner, Zapp, Key and Meowth (rules in services/roundtable.py)
    # ------------------------------------------------------------------------
    async def _on_roundtable_message(self, message: discord.Message) -> None:
        rt = self.roundtable
        msg = RtMessage(message.author.id, message.author.display_name, message.content or "",
                        is_bot=message.author.bot, ts=message.created_at.timestamp())
        decision = rt.decide(msg)
        if decision.kind == "ignore":
            return
        if decision.kind == "command":
            # 2.1.0: "@NineS !status" / "!health" answers with the check-up card (without the phone line:
            # this channel is shared with the other agents).
            words = (message.content or "").lower()
            if "!status" in words or "!health" in words:
                await message.channel.send(embed=await self.checkup_embed(public=True))
                return
            # NineS's commands are slash commands: "@NineS !help" (or another known command word,
            # see COMMAND_WORDS in services/roundtable.py) shows them.
            for embed in self._help_embeds():
                await message.channel.send(embed=embed)
            return
        async with message.channel.typing():
            prompt = rt.prompt_for(msg, decision)
            if decision.kind == "answer" and getattr(decision, "must_answer", False):
                # 1.6.0: Owner asked NineS about a place by name ("any good ramen in Shinjuku?"): add map
                # facts about it. Public facts only; nothing of his location, trips, journal or chats.
                try:
                    extra = await asyncio.wait_for(self.agent.public_place_context(message.content or ""), 8)
                except Exception:
                    extra = ""
                if isinstance(extra, str) and extra:
                    prompt = f"{prompt}\n\n{extra}"
            reply = await self._roundtable_answer(prompt, kind=PEER if decision.kind == "peer_reply" else OWNER)
        if not reply or rt.is_pass(reply):
            return
        if decision.kind == "peer_reply":
            reply = rt.outgoing(decision.peer, reply)
            rt.record_peer_reply()
        await self._roundtable_post(message.channel, reply, reply_to=message if decision.kind == "answer" else None)

    async def _roundtable_answer(self, prompt: str, kind: str = OWNER) -> str:
        """One answer from Claude with NineS's own system prompt; the channel's memory is inside `prompt`.

        1.4.0: checked against, and counted in, the fleet's shared daily chat budget (services/fleet_gate.py).
        `kind` is OWNER for an answer to Owner and PEER for bot-to-bot talk (an answer to another agent, or
        NineS's own daily message), which may use only a share of the day. When the budget says no, NineS
        stays quiet here, the same as when the model is unreachable."""
        client = self.agent._client
        if client is None:
            return ""
        budget = self.agent.chat_budget
        if not budget.allow(kind):
            logger.info("#agents: no reply, the fleet chat budget does not allow %s talk right now.", kind)
            return ""
        with usage_scope() as spent:
            try:
                return (await client.generate(prompt, system=self.agent.system_prompt(), max_tokens=700)).strip()
            except Exception:
                logger.exception("#agents answer failed")
                return ""
            finally:
                budget.charge(spent, kind)

    async def _roundtable_post(self, channel: discord.abc.Messageable, text: str,
                               reply_to: Optional[discord.Message] = None) -> None:
        self.roundtable.remember_mine(text)
        for i, chunk in enumerate(split_discord_message(text)):
            try:
                if reply_to is not None and i == 0:
                    await reply_to.reply(chunk, mention_author=False)
                else:
                    await channel.send(chunk)
            except discord.HTTPException as exc:
                logger.warning("#agents post failed: %s", exc)
                break

    async def _roundtable_loop(self) -> None:
        """Once a day, at a random time, NineS may write one message to Zapp, Key or Meowth."""
        await asyncio.sleep(60)
        while not self.is_closed():
            try:
                if self.roundtable.start_due():
                    await self._roundtable_start()
            except Exception:
                logger.exception("#agents daily message failed")
            await asyncio.sleep(60)

    async def _roundtable_start(self) -> None:
        rt = self.roundtable
        rt.record_start()  # one try a day, whether or not the model has something to say
        choice = rt.parse_start(await self._roundtable_answer(rt.start_prompt(), kind=PEER))
        if choice is None:
            logger.info("#agents: nothing to say to the other agents today.")
            return
        channel = self.get_channel(rt.channel_id) or await self.fetch_channel(rt.channel_id)
        if isinstance(channel, discord.abc.Messageable):
            peer, text = choice
            await self._roundtable_post(channel, rt.outgoing(peer, text))

    def _guarded(self, label: str):  # type: ignore[no-untyped-def]
        """1.6.0: a slash command that fails says so instead of leaving "NineS is thinking..." up."""
        def wrap(fn):  # type: ignore[no-untyped-def]
            @functools.wraps(fn)
            async def inner(interaction: discord.Interaction, *args: Any, **kwargs: Any) -> None:
                metrics.count("commands", label)
                try:
                    await fn(interaction, *args, **kwargs)
                except Exception:
                    metrics.count("failed", label)
                    await self._command_failed(interaction, label)
            return inner
        return wrap

    async def _find_place(self, interaction: discord.Interaction, name: str, tail: str = ""):  # type: ignore[no-untyped-def]
        """The place a `place:` option names (a PlaceFocus), or None after saying it is not on the map."""
        name = " ".join(name.split())
        focus = await self.agent.places.resolve(name, near=await self.agent._phone_position(interaction.user.id))
        if focus is None:
            await self.out(interaction).send(
                f"❌ I couldn't find **{name[:80]}** on the map. Try adding the city or country.{tail}"
            )
        return focus

    def _register_commands(self) -> None:
        guarded, find_place = self._guarded, self._find_place

        @self.tree.command(
            name="checkin",
            description="Update your location (address, landmark, or lat,lon) and get an on-the-ground briefing",
        )
        @app_commands.describe(
            location="Neighborhood, landmark, address, Google Maps link, or 'lat, lon'"
        )
        async def cmd_checkin(interaction: discord.Interaction, location: str) -> None:
            await interaction.response.defer(thinking=True)
            geo = await self.location_service.geocode(location)
            if not geo:
                await self.out(interaction).send(
                    f"❌ Could not find coordinates for `{location}`. Try a clearer landmark, city, or `lat, lon`."
                )
                return

            await self.storage.upsert_location(
                user_id=interaction.user.id,
                latitude=geo.latitude,
                longitude=geo.longitude,
                neighborhood=geo.neighborhood,
                city=geo.city,
                region=geo.region,
                country=geo.country,
                country_code=geo.country_code,
                formatted_address=geo.formatted_address,
                source="slash_checkin",
                dwell_minutes_threshold=self.cfg.dwell_minutes,
                dwell_radius_meters=self.cfg.dwell_radius_meters,
            )
            briefing = await self.agent.generate_proactive_neighborhood_briefing(
                interaction.user.id
            )
            await self.storage.mark_proactive_notified(
                interaction.user.id, geo.latitude, geo.longitude, geo.neighborhood
            )
            header = (
                f"📍 **Checked in at {geo.neighborhood}, {geo.city} ({geo.country})**\n"
                f"`{geo.latitude:.5f}, {geo.longitude:.5f}`\n\n"
            )
            for chunk in split_discord_message(header + briefing):
                await self.out(interaction).send(chunk)

        @self.tree.command(
            name="tracker",
            description="Get your personal Phone GPS Live Tracker link & iOS Shortcuts / OwnTracks setup",
        )
        async def cmd_tracker(interaction: discord.Interaction) -> None:
            uid = interaction.user.id
            url = (
                f"{self.cfg.public_tracker_url}/tracker"
                f"?user_id={uid}&token={self.cfg.tracker_secret_token}"
            )
            api_url = f"{self.cfg.public_tracker_url}/api/location"
            owntracks_url = f"{api_url}?user_id={uid}&token={self.cfg.tracker_secret_token}"
            msg = tracker_message(url, api_url, owntracks_url, uid, self.cfg.tracker_secret_token,
                                  self.cfg.dwell_minutes, int(self.cfg.proactive_distance_meters))
            # 2.2.0: a button opens the page, so there is no long link to tap in the middle of a paragraph.
            view = discord.ui.View()
            if url.startswith(("http://", "https://")) and len(url) <= 512:
                view.add_item(discord.ui.Button(label="Open the location page", url=url, emoji="📍"))
            # 2.7.0: the status page: green, amber or red at a glance, from anywhere.
            status_url = url.replace("/tracker?", "/status?", 1)
            if status_url.startswith(("http://", "https://")) and len(status_url) <= 512:
                view.add_item(discord.ui.Button(label="Status page", url=status_url, emoji="🩺"))
            # 2.10.0: the NineS app (Here, Trips, Status in one place). Open it in Safari, then Add to Home Screen.
            app_url = url.replace("/tracker?", "/app?", 1)
            if app_url.startswith(("http://", "https://")) and len(app_url) <= 512:
                view.add_item(discord.ui.Button(label="iPhone app", url=app_url, emoji="📱"))
            await interaction.response.send_message(msg, ephemeral=True, view=view)

        @self.tree.command(
            name="hotel",
            description="Save your hotel/Airbnb home base and get a local-script 'Show to Taxi Driver' card",
        )
        @app_commands.describe(
            name_or_address="Hotel name and city or full street address (e.g. 'Park Hyatt Tokyo, Shinjuku')"
        )
        async def cmd_hotel(interaction: discord.Interaction, name_or_address: str) -> None:
            await interaction.response.defer(thinking=True)
            reply = await self.agent.generate_hotel_card(interaction.user.id, name_or_address)
            for chunk in split_discord_message(reply):
                await self.out(interaction).send(chunk)

        @self.tree.command(
            name="nearby",
            description="Find verified places near your phone's GPS, or in any place you name",
        )
        @app_commands.describe(
            category="Anything: restroom, vegan ramen, cheap tacos open late, SIM card, laundry, luggage, ferry",
            place="Somewhere else than where you are, e.g. Shinjuku, Tokyo (optional)",
        )
        @guarded("nearby")
        async def cmd_nearby(
            interaction: discord.Interaction, category: str = "restaurant", place: Optional[str] = None
        ) -> None:
            await interaction.response.defer(thinking=True)
            if place and place.strip():
                # 1.6.0: somewhere else than where the phone is; no GPS fix needed.
                where = " ".join(place.split())[:120]
                reply = await self.agent.ask(
                    interaction.user.id,
                    f"The user is looking for **{category}** in or near **{where}**, which is NOT where their "
                    "phone is. Recommend the best options from the verified places list for that place, with "
                    "clickable Google Maps links and one line on why each is worth it.",
                    include_nearby_category=category, place=where,
                )
                for chunk in split_discord_message(reply):
                    await self.out(interaction).send(chunk)
                return
            state = await self.storage.get_user_state(interaction.user.id)
            if not state or (state.latitude == 0.0 and state.longitude == 0.0):
                await self.out(interaction).send(
                    "📍 I don't have your phone's GPS fix yet! Use `/tracker` on your phone or `/checkin <place>` first."
                )
                return

            prompt = (
                f"The user is looking for **{category}** near their current phone GPS location "
                f"({state.neighborhood}, {state.city}). Recommend the best options from the verified nearby places list, "
                "include walking distance in miles/minutes, clickable Google Maps links, and any American-specific payment/tipping/ordering tips."
            )
            reply = await self.agent.ask(
                interaction.user.id, prompt, include_nearby_category=category
            )
            for chunk in split_discord_message(reply):
                await self.out(interaction).send(chunk)

        @self.tree.command(
            name="prep",
            description="Prepare for an upcoming international trip (visas, plugs, USD rates, customs, packing)",
        )
        @app_commands.describe(
            destination="City and/or Country (e.g. 'Tokyo, Japan' or 'Rome, Italy')",
            departure_date="Optional departure date (e.g. 'Nov 15, 2026')",
            notes="Optional notes (e.g. '10 days, carrying prescription meds, remote work')",
        )
        async def cmd_prep(
            interaction: discord.Interaction,
            destination: str,
            departure_date: Optional[str] = None,
            notes: Optional[str] = None,
        ) -> None:
            await interaction.response.defer(thinking=True)
            await self.storage.set_trip_details(
                interaction.user.id, destination, departure_date, notes
            )
            reply = await self.agent.generate_pre_trip_briefing(
                interaction.user.id, destination, departure_date, notes
            )
            for chunk in split_discord_message(reply):
                await self.out(interaction).send(chunk)

        @self.tree.command(
            name="log",
            description="Log a memory, review, rating or photo to your Travel Journal: here, or at a place you name",
        )
        @app_commands.describe(
            note="Your travel memory, restaurant review, highlight, or expense note",
            rating="Optional 1 to 5 star rating",
            photo="Optional photo to attach to this journal entry",
            place="File it at another place than where you are, e.g. Cologne (optional)",
            when="File it on another day: yesterday, 11/13, Nov 13 or 2026-11-13 (optional)",
        )
        @guarded("log")
        async def cmd_log(
            interaction: discord.Interaction,
            note: str,
            rating: Optional[app_commands.Range[int, 1, 5]] = None,
            photo: Optional[discord.Attachment] = None,
            place: Optional[str] = None,
            when: Optional[str] = None,
        ) -> None:
            await interaction.response.defer(thinking=True)
            uid = interaction.user.id
            # 1.6.0: `place` files the note somewhere else than where the phone is, `when` on another day.
            extra: dict[str, Any] = {}
            day: Optional[date] = None
            if when and when.strip():
                day = past_day(when)
                if day is None:
                    await self.out(interaction).send(
                        "❌ I couldn't read that day (or it is in the future). Use `yesterday`, `11/13`, `Nov 13` "
                        "or `2026-11-13`. Nothing was saved."
                    )
                    return
            focus = None
            if place and place.strip():
                focus = await find_place(interaction, place, " Nothing was saved.")
                if focus is None:
                    return
                extra["place"] = focus
            if day is not None:
                extra["when"] = await self._noon_on(uid, day, focus)
            media_url = photo.url if photo else None
            entry = await self.agent.log_user_moment(
                user_id=uid,
                note=note,
                rating=rating,
                media_url=media_url,
                entry_type="photo" if media_url else "note",
                **extra,
            )
            stars = f" ({'⭐' * entry.rating})" if entry.rating else ""
            w_info = f" · `{entry.weather_summary}`" if entry.weather_summary else ""
            filed = f" · filed for {day:%b} {day.day}, {day.year}" if day is not None else ""
            await self.out(interaction).send(
                f"📓 **Saved to Travel Journal #{entry.id}** — *{entry.title}*{stars}{w_info}{filed}\n"
                f"> {entry.body}"
            )

        @self.tree.command(
            name="journal",
            description="View your chronological Travel Log, generate an AI Travelogue story, or export your Journal Book",
        )
        @app_commands.describe(
            action="'view' timeline, 'story' AI travelogue narrative, or 'export' downloadable HTML/Markdown book",
            days="How many days back to include (default: 7)",
        )
        async def cmd_journal(
            interaction: discord.Interaction,
            action: Literal["view", "story", "export"] = "view",
            days: int = 7,
        ) -> None:
            await interaction.response.defer(thinking=True)
            clamped_days = max(1, min(days, 90))
            if action == "view":
                reply = await self.agent.generate_journal_view(
                    interaction.user.id, days=clamped_days
                )
                for chunk in split_discord_message(reply):
                    await self.out(interaction).send(chunk)
            elif action == "story":
                reply = await self.agent.generate_journal_story(
                    interaction.user.id, days=clamped_days
                )
                for chunk in split_discord_message(reply):
                    await self.out(interaction).send(chunk)
            else:
                md_text, html_text, stem = await self.agent.export_travel_journal_files(
                    interaction.user.id, days=clamped_days
                )
                files = [
                    discord.File(
                        fp=io.BytesIO(html_text.encode("utf-8")),
                        filename=f"{stem}.html",
                    ),
                    discord.File(
                        fp=io.BytesIO(md_text.encode("utf-8")),
                        filename=f"{stem}.md",
                    ),
                ]
                await self.out(interaction).send(
                    f"📓 **Here is your exported Travel Journal ({clamped_days}-day window)** in both interactive HTML and Markdown:",
                    files=files,
                )

        @self.tree.command(
            name="recap",
            description="Build an evening trip-journal recap from the places you stopped today (15+ min stays)",
        )
        @app_commands.describe(
            hours="How many hours back to include in your recap (default: 18)"
        )
        async def cmd_recap(
            interaction: discord.Interaction,
            hours: int = 18,
        ) -> None:
            await interaction.response.defer(thinking=True)
            reply = await self.agent.generate_trip_journal_recap(
                interaction.user.id, hours=max(1, min(hours, 168))
            )
            for chunk in split_discord_message(reply):
                await self.out(interaction).send(chunk)

        @self.tree.command(
            name="offline",
            description="Download a single-page Offline Survival Pack (USD chart, emergency info, hotel taxi card, nearby)",
        )
        async def cmd_offline(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            html_content, filename = await self.agent.generate_offline_pack_html(
                interaction.user.id
            )
            file_obj = discord.File(
                fp=io.BytesIO(html_content.encode("utf-8")),
                filename=filename,
            )
            await self.out(interaction).send(
                "📴 **Here is your Offline Pocket Survival Pack!** Open and save this file on your phone before heading into a dead zone or subway:",
                file=file_obj,
            )

        @self.tree.command(
            name="strategy",
            description="Inspect, evolve, or reset NineS's self-improving strategy profile for your travel style",
        )
        @app_commands.describe(
            action="'view' current learned profile, 'evolve' run reflection pass now, or 'reset' clear learned rules"
        )
        async def cmd_strategy(
            interaction: discord.Interaction,
            action: Literal["view", "evolve", "reset"] = "view",
        ) -> None:
            await interaction.response.defer(thinking=True)
            uid = interaction.user.id
            if action == "reset":
                await self.storage.reset_strategy_profile(uid)
                await self.out(interaction).send(
                    "🧹 **Reset complete:** NineS's learned strategy profile has been restored to factory defaults."
                )
                return

            if action == "evolve":
                prof = await self.agent.evolve_strategy(uid)
                header = "🧠 **NineS Autonomous Strategy Reflection Complete**\n"
            else:
                prof = await self.storage.get_strategy_profile(uid)
                header = "🧠 **NineS Learned Traveler Strategy Profile**\n"

            prefs = (
                "\n".join(f"  • {p}" for p in prof.learned_preferences)
                if prof.learned_preferences
                else "  • *Collecting GPS visit & reaction telemetry...*"
            )
            rules = (
                "\n".join(f"  • {r}" for r in prof.communication_rules)
                if prof.communication_rules
                else "  • *Standard American-abroad briefing style*"
            )
            dist_m = int(prof.effective_distance_meters or self.cfg.proactive_distance_meters)
            dwell_m = int(prof.effective_dwell_minutes or self.cfg.dwell_minutes)
            cool_m = int(prof.effective_cooldown_minutes or self.cfg.proactive_cooldown_minutes)

            msg = (
                f"{header}"
                f"- **Learned Traveler Tastes:**\n{prefs}\n"
                f"- **Adapted Communication Rules:**\n{rules}\n"
                f"- **Preferred Walking Radius:** `{prof.preferred_walk_miles:.2f} miles`\n"
                f"- **Auto-Tuned Alert Thresholds:** Move `>={dist_m}m` · Dwell `>={dwell_m} min` · Cooldown `{cool_m} min`\n"
                + (
                    f"- **Latest Reflection Summary:** {prof.reflection_summary}\n"
                    if prof.reflection_summary
                    else ""
                )
                + (
                    "- **Keywords learned this time:** "
                    + "; ".join(self.agent.last_learned_keywords.get(uid, []))
                    + "\n"
                    if action == "evolve" and self.agent.last_learned_keywords.get(uid)
                    else ""
                )
                + (
                    "- **Rules added to my instructions this time:** "
                    + "; ".join(self.agent.last_learned_rules.get(uid, []))
                    + "\n"
                    if action == "evolve" and self.agent.last_learned_rules.get(uid)
                    else ""
                )
                + "\n*(Tip: React with 👍/❤️ or 👎/🔇 on any NineS message, or walk to recommended spots, and NineS automatically refines these rules!)*"
            )
            await self.out(interaction).send(msg)

        @self.tree.command(
            name="convert",
            description="Convert local prices to USD ($) with tipping and payment rules for where you are",
        )
        @app_commands.describe(
            amount="Amount to convert (e.g., 2500)",
            from_currency="3-letter currency code (leave blank to use your current country's currency)",
        )
        async def cmd_convert(
            interaction: discord.Interaction,
            amount: float,
            from_currency: Optional[str] = None,
        ) -> None:
            await interaction.response.defer(thinking=True)
            state = await self.storage.get_user_state(interaction.user.id)
            cc = state.country_code if state and state.country_code else "US"
            country_ctx = await self.weather_currency.get_country_context(cc)
            curr = (from_currency or country_ctx.currency_code or "").upper().strip()
            if not curr or curr == "USD":
                await self.out(interaction).send(
                    "💱 I don't know your local currency yet. Add a code, e.g. `/convert 2500 JPY`, "
                    "or check in first with `/checkin` or `/tracker`."
                )
                return

            try:
                res = await self.weather_currency.convert_amount(amount, curr, "USD")
                usd_val = res["amount_in_usd"]
                rate = res["usd_to_from_rate"]
                msg = (
                    f"💵 **Live USD Currency Check**\n"
                    f"- **{amount:,.2f} {curr}** = **${usd_val:,.2f} USD**\n"
                    f"- **Live Rate:** $1.00 USD = `{rate:,.2f} {curr}`\n"
                    f"- **Quick Mental Math Cheat-Sheet:**\n"
                    f"  • $5 USD ≈ `{rate * 5:,.0f} {curr}`\n"
                    f"  • $20 USD ≈ `{rate * 20:,.0f} {curr}`\n"
                    f"  • $50 USD ≈ `{rate * 50:,.0f} {curr}`\n"
                    f"- **Tipping Here:** {country_ctx.tipping_norm}\n"
                    f"- **Card Terminal Reminder:** {country_ctx.payment_norm}"
                )
                await self.out(interaction).send(msg)
            except Exception as exc:
                await self.out(interaction).send(f"❌ Currency lookup error: `{exc}`")

        @self.tree.command(
            name="phrase",
            description="Get local survival phrases with American phonetic pronunciation + playable MP3 audio",
        )
        @app_commands.describe(
            situation="What you need to say (e.g., 'ask for the check', 'no peanuts', 'where is the restroom')"
        )
        async def cmd_phrase(interaction: discord.Interaction, situation: str) -> None:
            await interaction.response.defer(thinking=True)
            reply, mp3_bytes, lang = await self.agent.generate_phrase_with_audio(
                interaction.user.id, situation
            )
            chunks = split_discord_message(reply)
            if mp3_bytes:
                audio_file = discord.File(
                    fp=io.BytesIO(mp3_bytes),
                    filename=f"pronunciation_{lang}.mp3",
                )
                await self.out(interaction).send(chunks[0], file=audio_file)
                for chunk in chunks[1:]:
                    await self.out(interaction).send(chunk)
            else:
                for chunk in chunks:
                    await self.out(interaction).send(chunk)

        @self.tree.command(
            name="emergency",
            description="Get immediate local 911 equivalents, nearest hospitals/pharmacies, and US Embassy info",
        )
        async def cmd_emergency(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            prompt = (
                "URGENT SAFETY & MEDICAL BRIEFING: Provide the user's immediate local emergency numbers "
                "(police/ambulance vs US 911), the closest verified hospitals/clinics/pharmacies from the nearby list "
                "with Google Maps links, and how an American citizen can contact the nearest US Embassy/Consulate."
            )
            reply = await self.agent.ask(
                interaction.user.id,
                prompt,
                include_nearby_category=["hospital", "pharmacy"],
                use_web_search=True,
                remember=False,
            )
            for chunk in split_discord_message(reply):
                await self.out(interaction).send(chunk)

        @self.tree.command(
            name="status",
            description="View your current tracked GPS location, local weather (°F), USD rate, and alert status",
        )
        async def cmd_status(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            context_block, state, _, _ = await self.agent.build_live_context_block(
                interaction.user.id
            )
            proactive_str = (
                "🟢 Enabled" if (not state or state.proactive_enabled) else "⚪ Paused"
            )
            # The status block has grown past one message: send it in pieces, each its own
            # code block so the formatting survives the split.
            header = f"🛰️ **NineS Companion Status** (Proactive Alerts: {proactive_str})"
            pieces = split_discord_message(context_block.strip(), max_len=1880)
            for i, piece in enumerate(pieces):
                await self.out(interaction).send((header + "\n" if i == 0 else "") + f"```\n{piece}\n```")

        @self.tree.command(name="health", description="Is NineS OK? Discord, AI, phone link, daily notes, chat budget, backup")
        @guarded("health")
        async def cmd_health(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            await self.out(interaction).send(embed=await self.checkup_embed())

        @self.tree.command(name="whatsnew", description="What changed in this version of NineS, or in an earlier one")
        @app_commands.describe(version="A version number such as 2.5.0 (leave empty for the one running now)")
        @guarded("whatsnew")
        async def cmd_whatsnew(interaction: discord.Interaction, version: Optional[str] = None) -> None:
            await interaction.response.defer(thinking=True)
            await self.out(interaction).send(embed=self.whats_new_embed(version or ""))

        @self.tree.command(
            name="reset",
            description="Clear NineS's memory of your recent conversation",
        )
        async def cmd_reset(interaction: discord.Interaction) -> None:
            await interaction.response.defer(ephemeral=True, thinking=True)
            await self.agent.clear_history(interaction.user.id)
            await interaction.followup.send("🧹 Conversation memory cleared (recent turns and the summary).")

        @self.tree.command(
            name="briefing",
            description="The full report on where you are now, or on any place you name: vibe, weather, money, spots",
        )
        @app_commands.describe(place="Somewhere else than where you are, e.g. Shibuya, Tokyo (optional)")
        @guarded("briefing")
        async def cmd_briefing(interaction: discord.Interaction, place: Optional[str] = None) -> None:
            await interaction.response.defer(thinking=True)
            uid = interaction.user.id
            if place and place.strip():
                # 1.6.0: the report on a place the phone is not at (nothing is marked as "briefed" for it).
                focus = await find_place(interaction, place)
                if focus is None:
                    return
                text = await self.agent.generate_place_briefing(uid, focus)
                for chunk in split_discord_message(f"🛰️ **Report — {focus.label}**\n{text}"):
                    await self.out(interaction).send(chunk)
                return
            state = await self.storage.get_user_state(uid)
            if not state or (state.latitude == 0.0 and state.longitude == 0.0):
                await self.out(interaction).send(
                    "📍 I don't have your phone's GPS fix yet! Use `/tracker` on your phone or `/checkin <place>` first."
                )
                return
            text = await self.agent.generate_proactive_neighborhood_briefing(uid)
            await self.storage.mark_proactive_notified(
                uid, state.latitude, state.longitude, state.neighborhood, state.city
            )
            header = f"🛰️ **Neighborhood Report — {state.neighborhood}, {state.city}**\n"
            for chunk in split_discord_message(header + text):
                await self.out(interaction).send(chunk)

        @self.tree.command(
            name="memory",
            description="What NineS remembers of your conversation (it survives restarts)",
        )
        async def cmd_memory(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            info = await self.agent.memory.describe(interaction.user.id)
            summary = info["summary"] or "*(nothing summarized yet; the recent turns are sent verbatim)*"
            await self.out(interaction).send(
                f"🧠 **Conversation memory**\n- Recent turns sent verbatim: `{info['recent_turns']}`\n"
                f"- Older chat, as a summary ({info['summary_chars']} chars):\n{summary[:1500]}\n"
                "`/reset` forgets everything."
            )

        @self.tree.command(
            name="rules",
            description="The rules NineS added to its own instructions (self-tuning): view, remove, reset",
        )
        @app_commands.describe(
            action="'view' the rules, 'remove' one by id (NineS won't relearn it), or 'reset' them all",
            rule_id="For remove: the id shown by view, e.g. r3",
        )
        async def cmd_rules(
            interaction: discord.Interaction,
            action: Literal["view", "remove", "reset"] = "view",
            rule_id: Optional[str] = None,
        ) -> None:
            from services import live_config

            await interaction.response.defer(thinking=True)
            if action == "remove":
                if not rule_id:
                    await self.out(interaction).send("Tell me which one: `/rules remove rule_id:r3`.")
                    return
                gone = live_config.remove_rule(rule_id)
                if gone is None:
                    await self.out(interaction).send(f"No rule `{rule_id}`. `/rules` lists them.")
                    return
                await self.out(interaction).send(
                    f"🗑️ Removed `{gone['id']}`: {gone['text']}\nI won't learn that one again."
                )
                return
            if action == "reset":
                live_config.reset_rules()
                await self.out(interaction).send(
                    "🧹 All self-tuned rules removed. (Rules you removed one by one stay blocked.)"
                )
                return
            data = live_config.load_rules()
            on = live_config.get_setting("self_tuning", True)
            if not data["rules"]:
                body = "*(none yet; I add one when a reflection finds a clear pattern in your reactions and corrections)*"
            else:
                body = "\n".join(
                    f"- `{r['id']}` {r['text']}" + (f"\n  ↳ *{r['reason']}*" if r.get("reason") else "")
                    for r in data["rules"]
                )
            await self.out(interaction).send(
                f"🛠️ **Rules I taught myself** (self-tuning is {'on' if on else 'off'})\n{body}\n"
                f"Blocked (removed by you): {len(data['rejected'])}. "
                "`/rules remove rule_id:<id>` · `/settings set self_tuning off`"
            )

        @self.tree.command(
            name="digest",
            description="Write a journal digest now: the last N days, or your last visit to a place you name",
        )
        @app_commands.describe(
            days="How many days back to cover (1-14; default 1, or your last visit when you name a place)",
            place="Only what happened at this place, e.g. Munich (optional)",
        )
        @guarded("digest")
        async def cmd_digest(
            interaction: discord.Interaction,
            days: Optional[app_commands.Range[int, 1, 14]] = None,
            place: Optional[str] = None,
        ) -> None:
            await interaction.response.defer(thinking=True)
            if self.updates is None:
                await self.out(interaction).send("Digests aren't running (no AI model configured).")
                return
            if place and place.strip():
                # 1.6.0: the digest of a visit to a place the phone is not at now.
                focus = await find_place(interaction, place)
                if focus is None:
                    return
                for chunk in split_discord_message(await self.updates.place_digest(interaction.user.id, focus, days=days)):
                    await self.out(interaction).send(chunk)
                return
            days = days or 1
            now = time.time()
            kind = "day" if days == 1 else "trip"
            text = await self.updates.build_digest(interaction.user.id, now - days * 86400, now, kind=kind)
            if not text:
                await self.out(interaction).send(
                    f"📓 Nothing to digest for the last {days} day(s): no GPS stops, notes or movement logged."
                )
                return
            for chunk in split_discord_message(
                f"📓 **Journal digest — last {days} day(s)**\n{text}\n\n*(Saved to your Travel Journal.)*"
            ):
                await self.out(interaction).send(chunk)

        @self.tree.command(
            name="propose",
            description="Have NineS read its own logs and draft a code-change proposal for you to review",
        )
        @app_commands.describe(focus="Optional: what to look at (e.g. 'web search failures', 'slow replies')")
        async def cmd_propose(interaction: discord.Interaction, focus: str = "") -> None:
            await interaction.response.defer(thinking=True)
            if self.proposals is None:
                await self.out(interaction).send("Proposals aren't available (no AI model configured).")
                return
            result = await self.proposals.write(focus=focus[:200])
            if not result:
                await self.out(interaction).send("⚠️ I couldn't draft a proposal just now; check the log.")
                return
            path, summary = result
            await self.out(interaction).send(
                f"🧾 **Code-change proposal drafted:** `proposals/{path.name}`\n{summary}\n\n"
                "I don't change my own code. Review it with Claude Code; the file has the evidence, "
                "a suggested diff, risks and how to test."
            )

        @self.tree.command(
            name="proactive",
            description="Toggle automatic Discord briefings when your phone enters a new neighborhood",
        )
        @app_commands.describe(enabled="True to enable automatic briefings, False to pause")
        async def cmd_proactive(interaction: discord.Interaction, enabled: bool) -> None:
            await interaction.response.defer(thinking=True)
            await self.storage.set_proactive_enabled(interaction.user.id, enabled)
            state_str = "enabled 🟢" if enabled else "paused ⚪"
            await self.out(interaction).send(
                f"🛰️ Proactive neighborhood briefings are now **{state_str}**."
            )

        self._register_admin_commands()

    # ------------------------------------------------------------------------
    # Live customization: /keyword, /settings, /restart, /help
    # ------------------------------------------------------------------------
    def _register_admin_commands(self) -> None:
        guarded = self._guarded

        from services import live_config
        from services.categories import CATEGORIES, match_category, resolve_key

        async def category_autocomplete(
            interaction: discord.Interaction, current: str
        ) -> list[app_commands.Choice[str]]:
            cur = current.lower()
            opts = [
                app_commands.Choice(name=f"{c.label} ({c.key})", value=c.key)
                for c in CATEGORIES
                if cur in c.key or cur in c.label.lower()
            ]
            return opts[:25]

        keyword = app_commands.Group(
            name="keyword", description="Teach NineS your own words for kinds of places (live, no restart)"
        )

        @keyword.command(name="add", description="Make a word trigger a place search")
        @app_commands.describe(
            word="The word or phrase you'll use, e.g. boba, karaoke, dim sum",
            category="Existing kind of place to search (leave blank to search for the word itself)",
        )
        @app_commands.autocomplete(category=category_autocomplete)
        async def kw_add(
            interaction: discord.Interaction, word: str, category: Optional[str] = None
        ) -> None:
            await interaction.response.defer(thinking=True)
            w = " ".join(word.lower().split())
            if not w or len(w) > 40:
                await self.out(interaction).send("❌ Use a word or short phrase (up to 40 characters).")
                return
            if category:
                cat = resolve_key(category.strip().lower())
                if cat is None:
                    await self.out(interaction).send(
                        f"❌ `{category}` isn't a kind of place I know. Start typing to pick one from the list."
                    )
                    return
                target, desc = cat.key, f"**{cat.label}**"
            else:
                target, desc = f"custom:{w}", f"places matching **\"{w}\"** (its own new category)"
            data = live_config.load_keywords()
            data["added"][w] = target
            if w in data["removed"]:
                data["removed"].remove(w)
            live_config.save_keywords(data)
            await self.out(interaction).send(
                f"✅ Got it. When you mention **{w}**, I'll search for {desc}. Works right away."
            )

        @keyword.command(name="remove", description="Stop a word from triggering a place search")
        @app_commands.describe(word="Your custom word, or a built-in one (e.g. house) to switch off")
        async def kw_remove(interaction: discord.Interaction, word: str) -> None:
            await interaction.response.defer(thinking=True)
            w = " ".join(word.lower().split())
            data = live_config.load_keywords()
            if w in data["added"]:
                del data["added"][w]
                if w in data["learned"]:
                    data["learned"].remove(w)
                    data["blocked"].append(w)
                    msg = f"🗑️ Removed **{w}** (a word I'd learned). I won't learn it again."
                else:
                    msg = f"🗑️ Removed your custom word **{w}**."
            elif any(w in c.words for c in CATEGORIES):
                if w not in data["removed"]:
                    data["removed"].append(w)
                owner = next(c for c in CATEGORIES if w in c.words)
                msg = (
                    f"🔇 **{w}** no longer triggers a {owner.label} search. "
                    f"Undo with `/keyword add {w} {owner.key}`."
                )
            else:
                await self.out(interaction).send(f"🤷 **{w}** isn't one of my keywords.")
                return
            live_config.save_keywords(data)
            await self.out(interaction).send(msg)

        @keyword.command(name="list", description="Show your custom and switched-off keywords")
        async def kw_list(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            data = live_config.load_keywords()
            lines = ["🔤 **Your keywords**"]
            if data["added"]:
                for w, key in sorted(data["added"].items()):
                    cat = resolve_key(key)
                    tag = " *(learned by NineS)*" if w in data["learned"] else ""
                    lines.append(f"- **{w}** → {cat.label if cat else key}{tag}")
            else:
                lines.append("- *(none yet; add one with `/keyword add`)*")
            if data["removed"]:
                lines.append("\n🔇 **Switched off:** " + ", ".join(sorted(data["removed"])))
            if data["blocked"]:
                lines.append("🚫 **NineS won't relearn:** " + ", ".join(sorted(data["blocked"])))
            lines.append(
                f"\nI also know {len(CATEGORIES)} built-in kinds of places. See `/help` for the list."
            )
            for chunk in split_discord_message("\n".join(lines)):
                await self.out(interaction).send(chunk)

        @keyword.command(name="test", description="See which search a sentence would trigger")
        @app_commands.describe(sentence="e.g. 'any boba near me?'")
        async def kw_test(interaction: discord.Interaction, sentence: str) -> None:
            await interaction.response.defer(thinking=True)
            from services.categories import parse_filters

            cat = match_category(sentence)
            f = parse_filters(sentence)
            if cat is None:
                msg = f"🔍 \"{sentence}\" → no place search (I'd just answer from what I know)."
            else:
                msg = f"🔍 \"{sentence}\" → **{cat.label}** search (Google: \"{cat.google}\")"
                if f.any():
                    msg += f", filters: {f.describe()}"
            await self.out(interaction).send(msg)

        @keyword.command(name="reset", description="Delete all custom keywords and turn built-in ones back on")
        async def kw_reset(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            live_config.save_keywords({"added": {}, "removed": [], "learned": [], "blocked": []})
            await self.out(interaction).send("♻️ Keywords reset to the built-in list.")

        self.tree.add_command(keyword)

        setting_choices = [
            app_commands.Choice(name=s.label, value=s.key) for s in live_config.SETTINGS.values()
        ]
        settings = app_commands.Group(
            name="settings", description="View or change NineS's settings (live, no restart)"
        )

        def _defaults() -> dict[str, object]:
            client = self.agent._client
            common: dict[str, object] = {
                "trip_reminders": True, "place_lookup": True, "proactive_updates": True, "auto_proposals": True,
                "briefing_repeat_hours": 20, "phone_quiet_hours": live_config.PHONE_QUIET_HOURS_DEFAULT,
            }
            return {
                "search_radius_miles": 0.75,
                "result_count": 6,
                "briefing_distance_miles": round(self.cfg.proactive_distance_meters / 1609.34, 2),
                "briefing_dwell_minutes": self.cfg.dwell_minutes,
                "briefing_cooldown_minutes": self.cfg.proactive_cooldown_minutes,
                "chat_model": self.cfg.claude_model,
                "long_model": self.cfg.claude_long_model,
                "event_web_search": True,
                **common,
            } if client is None or client.name == "Claude" else common

        @settings.command(name="view", description="Show all settings and their current values")
        async def st_view(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            saved = live_config.all_settings()
            defaults = _defaults()
            await self.out(interaction).send(embed=settings_embed(saved, defaults))

        @settings.command(name="set", description="Change a setting")
        @app_commands.describe(setting="What to change", value="New value, e.g. 1.5, 8, 30, sonnet, on/off")
        @app_commands.choices(setting=setting_choices)
        async def st_set(
            interaction: discord.Interaction, setting: app_commands.Choice[str], value: str
        ) -> None:
            await interaction.response.defer(thinking=True)
            try:
                parsed = live_config.parse_value(setting.value, value)
            except ValueError as exc:
                await self.out(interaction).send(f"❌ {exc}")
                return
            live_config.set_setting(setting.value, parsed)
            await self.out(interaction).send(
                f"✅ **{setting.name}** is now **{live_config.describe(setting.value, parsed)}**. "
                "Already in effect."
            )

        @settings.command(name="reset", description="Put one setting (or all) back to the default")
        @app_commands.describe(setting="Setting to reset (leave blank to reset everything)")
        @app_commands.choices(setting=setting_choices)
        async def st_reset(
            interaction: discord.Interaction, setting: Optional[app_commands.Choice[str]] = None
        ) -> None:
            await interaction.response.defer(thinking=True)
            live_config.reset_setting(setting.value if setting else None)
            what = f"**{setting.name}** is" if setting else "All settings are"
            await self.out(interaction).send(f"♻️ {what} back to default.")

        self.tree.add_command(settings)

        itinerary = app_commands.Group(
            name="itinerary", description="Plan a trip: day-by-day itinerary with real places and events"
        )

        @itinerary.command(name="plan", description="Build a day-by-day itinerary for an upcoming trip")
        @app_commands.describe(
            destination="City (and country), e.g. Berlin, Germany",
            start="First day, e.g. 11/13 or 2026-11-13",
            end="Last day, e.g. 11/19",
            interests="What you're into, e.g. WWII & Cold War history, techno clubs, food",
        )
        @guarded("itinerary plan")
        async def it_plan(
            interaction: discord.Interaction, destination: str, start: str, end: str,
            interests: Optional[str] = None,
        ) -> None:
            await interaction.response.defer(thinking=True)
            s_date, e_date = trips.parse_date(start), trips.parse_date(end)
            if s_date is None or e_date is None:
                await self.out(interaction).send(
                    "❌ I couldn't read those dates. Use something like `11/13` and `11/19`, or `2026-11-13`."
                )
                return
            if e_date < s_date and e_date.replace(year=e_date.year + 1) >= s_date:
                e_date = e_date.replace(year=e_date.year + 1)
            if e_date < s_date or (e_date - s_date).days >= trips.MAX_TRIP_DAYS:
                await self.out(interaction).send(
                    f"❌ The trip needs to end after it starts and last at most {trips.MAX_TRIP_DAYS} days."
                )
                return
            await self.out(interaction).send(
                f"🗺️ Planning **{destination}**, {s_date:%b} {s_date.day}–{e_date:%b} {e_date.day}: "
                "searching places and events there. This takes about a minute..."
            )
            text = await self.agent.trips.plan(
                interaction.user.id, destination, s_date, e_date, interests,
                f"Plan my trip to {destination}" + (f", focused on {interests}" if interests else "") + ".",
            )
            for chunk in split_discord_message(text):
                await self.out(interaction).send(chunk)

        @itinerary.command(name="show", description="Show your saved itinerary")
        @guarded("itinerary show")
        async def it_show(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            saved = trips.get_trip(interaction.user.id)
            if not saved:
                await self.out(interaction).send(
                    "🗺️ No saved trip yet. Use `/itinerary plan`, or just tell me where and when you're going."
                )
                return
            # 1.6.0: a trip saved without a day-by-day plan shows its card, which says how to get one.
            text = saved.itinerary or await self.agent.trips.card(interaction.user.id, saved)
            for chunk in split_discord_message(text):
                await self.out(interaction).send(chunk)

        @itinerary.command(name="clear", description="Forget your saved trip")
        @guarded("itinerary clear")
        async def it_clear(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            focus = trips.get_trip(interaction.user.id)
            existed = trips.clear_trip(interaction.user.id)
            await self.out(interaction).send(
                f"🗑️ Saved trip cleared: **{focus.title()}**. Changed your mind? `/trip restore` brings it back."
                if existed and focus else "🗺️ There was no saved trip."
            )

        @itinerary.command(name="save", description="Save the current itinerary into its own thread in #nines")
        @app_commands.describe(name="Thread name (default: city and dates, e.g. 'Berlin · Nov 13–19')")
        async def it_save(interaction: discord.Interaction, name: Optional[str] = None) -> None:
            await interaction.response.defer(thinking=True)
            saved = trips.get_trip(interaction.user.id)
            if not saved or not saved.itinerary:
                await self.out(interaction).send(
                    "🗺️ There's no itinerary to save yet. Plan one with `/itinerary plan` first."
                )
                return
            channel = self.home_channel or interaction.channel
            if not isinstance(channel, discord.TextChannel):
                await self.out(interaction).send("❌ I can only create threads in a normal text channel.")
                return
            try:
                title, url = await self.save_plan_thread(interaction.user.id, saved, name, channel)
            except discord.Forbidden:
                await self.out(interaction).send(
                    "❌ I'm not allowed to create threads here. In Discord: Server Settings → Roles → my role "
                    "(or #nines → Edit Channel → Permissions), turn on **Create Public Threads** and "
                    "**Send Messages in Threads**, then try again."
                )
                return
            await self.out(interaction).send(f"📌 Saved **{title}** to its own thread: {url}")

        @itinerary.command(name="saved", description="List itineraries you've saved to threads")
        async def it_saved(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            items = trips.list_saved_threads(interaction.user.id)
            if not items:
                await self.out(interaction).send(
                    "📌 No saved itineraries yet. Use `/itinerary save` after planning a trip."
                )
                return
            lines = ["📌 **Saved itineraries**"] + [
                f"- [{i['name']}](<{i['url']}>) · saved {time.strftime('%b %d', time.localtime(i['saved_at']))}"
                for i in reversed(items[-25:])
            ]
            for chunk in split_discord_message("\n".join(lines)):
                await self.out(interaction).send(chunk)

        self.tree.add_command(itinerary)

        # --- 1.6.0: /trip, as many saved trips as you like -------------------------------------------
        trip_group = app_commands.Group(
            name="trip", description="Your trips: save upcoming trips, plan them, keep notes"
        )
        TRIP_HINT = "Which trip (pick from the list); left empty: the one I assume you mean"

        async def trip_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
            try:
                typed = " ".join((current or "").lower().split())
                found: list[app_commands.Choice[str]] = []
                for t in trips.list_trips(interaction.user.id):
                    name = f"{t.title()} · {trips._short_dates(t)}"
                    if typed and typed not in name.lower() and typed not in t.id:
                        continue
                    found.append(app_commands.Choice(name=name[:100], value=t.id[:100]))
                    if len(found) >= 25:
                        break
                return found
            except Exception:
                logger.debug("Trip autocomplete failed", exc_info=True)
                return []

        async def pick_trip(interaction: discord.Interaction, ref: Optional[str]):  # type: ignore[no-untyped-def]
            """The trip a command is about: the one named, else the focus trip. None after telling the user."""
            ref = " ".join((ref or "").split())
            if ref:
                found = trips.find_trip(interaction.user.id, ref)
                if found is None:
                    await self.out(interaction).send(
                        f"❌ I don't have exactly one saved trip called **{ref[:60]}**. `/trip list` shows your "
                        "trips; pick one from the list that pops up while you type."
                    )
                return found
            found = trips.get_trip(interaction.user.id)
            if found is None:
                await self.out(interaction).send(
                    "🧳 No trips saved yet. Use `/trip add`, or just tell me where and when you're going."
                )
            return found

        async def read_dates(  # type: ignore[no-untyped-def]
            interaction: discord.Interaction, start: Optional[str], end: Optional[str],
            old_start: Optional[date] = None, old_end: Optional[date] = None,
        ):
            """(ok, first day, last day): what was typed, the old value for what was not. When something
            is wrong the user has been told and ok is False."""
            s, e = old_start, old_end
            if start and start.strip():
                s = trips.parse_date(start)
                if s is None:
                    await self.out(interaction).send(BAD_DATES)
                    return False, None, None
            if end and end.strip():
                e = trips.parse_date(end)
                if e is None:
                    await self.out(interaction).send(BAD_DATES)
                    return False, None, None
                if s is not None and e < s:
                    try:                                    # "3/10" for a trip that starts in a later year
                        later = e.replace(year=e.year + 1)
                    except ValueError:
                        later = e
                    if later >= s:
                        e = later
            if e is not None and s is None:
                await self.out(interaction).send("❌ A trip with a last day needs a first day too (`start:`).")
                return False, None, None
            if s is not None and e is not None and (e < s or (e - s).days >= trips.MAX_TRIP_DAYS):
                await self.out(interaction).send(
                    f"❌ The trip needs to end after it starts and last at most {trips.MAX_TRIP_DAYS} days."
                )
                return False, None, None
            return True, s, e

        async def send_all(interaction: discord.Interaction, text: str) -> None:
            for chunk in split_discord_message(text):
                await self.out(interaction).send(chunk)

        @trip_group.command(
            name="add", description="Save a trip for later (dates optional): I count down to it and plan it when you ask"
        )
        @app_commands.describe(
            destination="City (and country), e.g. Tokyo, Japan",
            start="First day, e.g. 3/3 or 2027-03-03 (optional)",
            end="Last day, e.g. 3/10 (optional)",
            interests="What you're into, e.g. food, temples, hiking",
            note="A note or to-do for this trip, e.g. book the teamLab tickets",
        )
        @guarded("trip add")
        async def trip_add(
            interaction: discord.Interaction, destination: str, start: Optional[str] = None,
            end: Optional[str] = None, interests: Optional[str] = None, note: Optional[str] = None,
        ) -> None:
            await interaction.response.defer(thinking=True)
            uid = interaction.user.id
            ok, s, e = await read_dates(interaction, start, end)
            if not ok:
                return
            planner = self.agent.trips
            planner.last_saved.pop(uid, None)
            where = " ".join(destination.split())[:120]
            text = await planner.plan(uid, where, s, e, interests, f"Save a trip to {where}.", build=False)
            saved_id = planner.last_saved.get(uid)
            if saved_id and note and note.strip():
                noted = trips.add_note(uid, saved_id, note)
                if noted is not None:
                    text = await planner.card(uid, noted, saved=True)
            await send_all(interaction, text)

        @trip_group.command(name="list", description="All your saved trips: happening now, coming up, no dates yet, past")
        @guarded("trip list")
        async def trip_list(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            await send_all(interaction, trips.trips_overview(interaction.user.id))

        @trip_group.command(name="show", description="A trip's card (dates, countdown, weather, notes) and its day-by-day plan")
        @app_commands.describe(trip=TRIP_HINT)
        @app_commands.autocomplete(trip=trip_autocomplete)
        @guarded("trip show")
        async def trip_show(interaction: discord.Interaction, trip: Optional[str] = None) -> None:
            await interaction.response.defer(thinking=True)
            t = await pick_trip(interaction, trip)
            if t is None:
                return
            trips.select_trip(interaction.user.id, t.id)
            await send_all(interaction, await self.agent.trips.card(interaction.user.id, t))
            if t.itinerary:
                await send_all(interaction, t.itinerary)

        @trip_group.command(name="plan", description="Build a trip's day-by-day plan, or change it by saying what you want different")
        @app_commands.describe(
            trip=TRIP_HINT,
            request="What to change or focus on, e.g. swap Thursday for something indoors (optional)",
        )
        @app_commands.autocomplete(trip=trip_autocomplete)
        @guarded("trip plan")
        async def trip_plan(
            interaction: discord.Interaction, trip: Optional[str] = None, request: Optional[str] = None
        ) -> None:
            await interaction.response.defer(thinking=True)
            t = await pick_trip(interaction, trip)
            if t is None:
                return
            ask = " ".join((request or "").split())[:500]
            revising = bool(ask and t.itinerary)
            await self.out(interaction).send(
                f"🗺️ {'Reworking the plan for' if revising else 'Planning'} **{t.title()}** "
                f"({trips._short_dates(t)}): "
                + ("" if revising else "searching places and events there. ") + "This takes about a minute..."
            )
            text = await self.agent.trips.plan(
                interaction.user.id, None, None, None, None, ask or f"Plan my trip to {t.destination}.",
                revise=revising, trip_id=t.id,
            )
            await send_all(interaction, text)

        @trip_group.command(name="note", description="Add a note or to-do to a trip (it shows on the card and in the heads-ups)")
        @app_commands.describe(text="The note, e.g. book the teamLab tickets", trip=TRIP_HINT)
        @app_commands.autocomplete(trip=trip_autocomplete)
        @guarded("trip note")
        async def trip_note(interaction: discord.Interaction, text: str, trip: Optional[str] = None) -> None:
            await interaction.response.defer(thinking=True)
            t = await pick_trip(interaction, trip)
            if t is None:
                return
            saved = trips.add_note(interaction.user.id, t.id, text)
            if saved is None:
                await self.out(interaction).send("❌ That note is empty, so nothing was saved.")
                return
            count = len(saved.notes)
            await self.out(interaction).send(
                f"📝 Noted for **{saved.title()}**: {saved.notes[-1]}\n"
                f"*({count} note{'s' if count != 1 else ''} on this trip; `/trip show` lists them.)*"
            )

        @trip_group.command(name="ready", description="What is left to do before a trip: a list to tick off")
        @app_commands.describe(trip=TRIP_HINT, add="Something of your own for the list, e.g. feed the cat")
        @app_commands.autocomplete(trip=trip_autocomplete)
        @guarded("trip ready")
        async def trip_ready(interaction: discord.Interaction, trip: Optional[str] = None, add: Optional[str] = None) -> None:
            await interaction.response.defer(thinking=True)
            t = await pick_trip(interaction, trip)
            if t is None:
                return
            uid, items = interaction.user.id, t.todo or checklist.starter(t.country_code)
            if add and add.strip():
                items = checklist.change(items, "add", add) or items        # already there, or full: the card shows it
            if items != t.todo:
                trips.update_trip(uid, t.id, todo=items)
            view = ReadyView(self, uid, t.id)
            view.message = await self.out(interaction).send(embed=view.embed(), view=view)

        @trip_group.command(name="edit", description="Change a trip's place, dates or interests (start: none removes the dates)")
        @app_commands.describe(
            trip=TRIP_HINT,
            destination="New city (and country), e.g. Osaka, Japan",
            start="New first day, e.g. 3/3 or 2027-03-03 (none removes the dates)",
            end="New last day, e.g. 3/10",
            interests="What you're into now (replaces the old list)",
        )
        @app_commands.autocomplete(trip=trip_autocomplete)
        @guarded("trip edit")
        async def trip_edit(
            interaction: discord.Interaction, trip: Optional[str] = None, destination: Optional[str] = None,
            start: Optional[str] = None, end: Optional[str] = None, interests: Optional[str] = None,
        ) -> None:
            await interaction.response.defer(thinking=True)
            uid = interaction.user.id
            t = await pick_trip(interaction, trip)
            if t is None:
                return
            changes: dict[str, Any] = {}
            moved = False
            where = " ".join((destination or "").split())[:120]
            if where and where.lower() not in (t.destination.lower(), t.city.lower(), t.title().lower()):
                geo = await self.location_service.geocode(where)
                if geo is None:
                    await self.out(interaction).send(
                        f"❌ I couldn't find **{where[:80]}** on the map. Try *City, Country*. Nothing was changed."
                    )
                    return
                # Another place: the places found for the old one no longer belong to this trip.
                changes.update(destination=where, city=geo.city, country=geo.country,
                               country_code=geo.country_code, lat=geo.latitude, lon=geo.longitude,
                               searched=[], places=[])
                moved = True
            if (start or "").strip().lower() in ("none", "clear", "no dates", "remove"):
                if t.start or t.end:
                    changes.update(start=None, end=None)
                    moved = True
            elif (start and start.strip()) or (end and end.strip()):
                ok, s, e = await read_dates(interaction, start, end, t.start_date, t.end_date)
                if not ok:
                    return
                new = (s.isoformat() if s else None, e.isoformat() if e else None)
                if new != (t.start, t.end):
                    changes.update(start=new[0], end=new[1])
                    moved = True
            if interests and interests.strip() and interests.strip() != t.interests:
                changes["interests"] = " ".join(interests.split())[:300]
            if not changes:
                await self.out(interaction).send(
                    "Nothing to change: give a new `destination`, `start`, `end` or `interests` "
                    "(`start: none` removes the dates)."
                )
                return
            updated = trips.update_trip(uid, t.id, select=True, **changes)
            if updated is None:
                await self.out(interaction).send("❌ I couldn't save that change. Try again in a moment.")
                return
            text = await self.agent.trips.card(uid, updated, saved=True)
            if moved and updated.itinerary:
                text += ("\n⚠️ The day-by-day plan was written before this change and may not fit any more. "
                         "`/trip plan` rebuilds it.")
            await send_all(interaction, text)

        @trip_group.command(name="use", description="Pick the trip I assume you mean when you just say \"my trip\"")
        @app_commands.describe(trip="Which trip (pick from the list)")
        @app_commands.autocomplete(trip=trip_autocomplete)
        @guarded("trip use")
        async def trip_use(interaction: discord.Interaction, trip: str) -> None:
            await interaction.response.defer(thinking=True)
            t = await pick_trip(interaction, trip)
            if t is None:
                return
            trips.select_trip(interaction.user.id, t.id)
            await self.out(interaction).send(
                f"⭐ **{t.title()}** ({trips._short_dates(t)}) is now the trip I assume you mean. "
                "`/trip show` · `/trip plan` · `/trip note`"
            )

        @trip_group.command(name="remove", description="Remove a saved trip (/trip restore brings the last removed one back)")
        @app_commands.describe(trip="Which trip (pick from the list)")
        @app_commands.autocomplete(trip=trip_autocomplete)
        @guarded("trip remove")
        async def trip_remove(interaction: discord.Interaction, trip: str) -> None:
            await interaction.response.defer(thinking=True)
            t = await pick_trip(interaction, trip)
            if t is None:
                return
            if trips.remove_trip(interaction.user.id, t.id) is None:
                await self.out(interaction).send("🗺️ That trip was already gone.")
                return
            await self.out(interaction).send(
                f"🗑️ Removed **{t.title()}** ({trips._short_dates(t)}). Changed your mind? "
                "`/trip restore` brings it back."
            )

        @trip_group.command(name="restore", description="Bring back the trip you removed last")
        @guarded("trip restore")
        async def trip_restore(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            back = trips.restore_trip(interaction.user.id)
            if back is None:
                await self.out(interaction).send(
                    "🗑️ Nothing to restore: no removed trip is waiting (or your list of trips is full)."
                )
                return
            await send_all(interaction, "♻️ Back again:\n" + await self.agent.trips.card(interaction.user.id, back))

        self.tree.add_command(trip_group)

        @self.tree.command(name="restart", description="Restart NineS to load new code (background service only)")
        async def cmd_restart(interaction: discord.Interaction) -> None:
            import os
            import sys

            if os.environ.get("NINES_SERVICE") != "1":
                install = (
                    "Double-click `install_service_windows.bat` once" if sys.platform == "win32"
                    else "Run `./install_service.sh` once"
                )
                await interaction.response.send_message(
                    "⚠️ NineS is running in a Terminal window, so restarting from here would just stop it. "
                    f"{install}; after that `/restart` brings NineS back automatically.",
                    ephemeral=True,
                )
                return
            await interaction.response.send_message(
                "🔄 Restarting NineS to load the latest code. Back in about 30–60 seconds.",
            )
            logger.warning("Restart requested from Discord by %s", interaction.user.id)
            # Closing the bot ends NineS cleanly; the background service (launchd on macOS, the scheduled
            # task's restart loop on Windows) starts it again.
            self.loop.call_later(1.0, lambda: self.loop.create_task(self.close()))

        @self.tree.command(name="meeting", description="The agents' meeting room: who is there, their plans, NineS's notes")
        @app_commands.describe(show="What to show (default: who is there and what was said last)")
        @app_commands.choices(show=[
            app_commands.Choice(name="status", value="status"),
            app_commands.Choice(name="plans", value="plans"),
            app_commands.Choice(name="what NineS keeps in mind", value="memory"),
        ])
        async def cmd_meeting(interaction: discord.Interaction, show: Optional[str] = None) -> None:
            folder = getattr(self.meeting, "folder", None)
            text = await asyncio.to_thread(meeting_room.overview, folder, show or "status")
            await interaction.response.send_message(text[:1990])

        @self.tree.command(name="help", description="What NineS can do. Add a word to find a command, e.g. trip")
        @app_commands.describe(find="A word to look for in the commands, such as trip, journal or weather")
        @guarded("help")
        async def cmd_help(interaction: discord.Interaction, find: Optional[str] = None) -> None:
            await interaction.response.defer(thinking=True)
            if find and find.strip():
                await self.out(interaction).send(embed=self.help_search_embed(find))
                return
            # 2.8.0: one short card with buttons for the rest, instead of three long cards at once.
            view = HelpView(self)
            view.message = await self.out(interaction).send(embed=view.pages[0], view=view)

    # ------------------------------------------------------------ the meeting room (1.5.0)
    def _start_meeting_room(self) -> None:
        """Take NineS's seat in the meeting room (services/meeting.py). Never stops the bot."""
        try:
            self.meeting = meeting_room.build(
                self.loop, lambda: self.agent._client, self.announce, self._meeting_room_post,
                base_dir=Path(__file__).resolve().parent, budget=self.agent.chat_budget)
        except Exception:
            logger.exception("The meeting room could not be set up (NineS keeps working)")
            self.meeting = None
        if self.meeting is None:
            logger.info("Meeting room: NineS stays out of it in this run.")
            return
        self._meeting_task = self.loop.create_task(
            meeting_room.run_forever(self.meeting, self.is_closed), name="meeting-room")
        logger.info("Meeting room: NineS has its seat (talk goes to #meeting_room).")

    async def _meeting_channel(self) -> Optional[discord.abc.Messageable]:
        """#meeting_room: the channel the room's settings name, else the first text channel called
        meeting_room (or meeting-room) in NineS's servers."""
        folder = getattr(self.meeting, "folder", None)
        wanted = partners.room_channel(folder) if folder is not None else ""
        for cid in (int(wanted) if str(wanted).isdigit() else 0, self._meeting_channel_id):
            if cid:
                ch = self.get_channel(cid)
                if isinstance(ch, discord.TextChannel):
                    return ch
        for g in self.guilds:
            for ch in g.text_channels:
                if ch.name.lower() in partners.ROOM_NAMES:
                    self._meeting_channel_id = ch.id
                    return ch
        return None

    async def _meeting_room_post(self, text: str) -> bool:
        """One line of the room's talk to #meeting_room. False = no such channel, or the post failed
        (partners.py then posts the line in #nines)."""
        ch = await self._meeting_channel()
        if ch is None:
            return False
        try:
            for chunk in split_discord_message(text):
                await ch.send(chunk, allowed_mentions=discord.AllowedMentions.none())
            return True
        except discord.HTTPException as exc:
            logger.warning("Meeting room: the post to #%s failed (%s). Allow NineS to post there.",
                           getattr(ch, "name", "meeting_room"), exc.status)
            return False

    async def announce(self, text: str, files: Optional[list] = None) -> None:
        """Post a message from NineS itself (not a reply) in #nines, or DM the owner.
        2.11.0: `files` = [(name, bytes)] pictures sent with the last part of the message."""
        notices.add(text)
        target: Optional[discord.abc.Messageable] = self.home_channel
        if target is None and self.cfg.discord_default_user_id:
            target = self.get_user(self.cfg.discord_default_user_id) or await self.fetch_user(
                self.cfg.discord_default_user_id
            )
        if target is not None:
            chunks = split_discord_message(text)
            for i, chunk in enumerate(chunks):
                if files and i == len(chunks) - 1:
                    await target.send(chunk, files=[discord.File(io.BytesIO(data), filename=name)
                                                    for name, data in files[:10]])
                else:
                    await target.send(chunk)

    def help_start_embed(self) -> discord.Embed:
        """2.8.0: the first thing /help shows: the handful of things worth knowing, nothing else."""
        embed = discord.Embed(
            title="🧭 NineS: start here", color=discord.Color.blurple(),
            description="I'm your travel companion. **Just type to me here**, no command needed. The five things people use most:")
        for name, value in HELP_START:
            embed.add_field(name=name, value=value, inline=False)
        embed.set_footer(text=f"NineS {NINES_VERSION} · buttons below open the full guide · /help find:<word> finds a command")
        return embed

    def command_index(self) -> list[tuple[str, str]]:
        """Every slash command as ('/trip add', 'what it does'), sub-commands included."""
        rows = []
        for cmd in self.tree.walk_commands():
            if isinstance(cmd, app_commands.Group):
                continue
            rows.append((f"/{cmd.qualified_name}", cmd.description or ""))
        return sorted(rows)

    def help_search_embed(self, word: str) -> discord.Embed:
        """2.8.0: `/help find:trip`: the commands whose name or description has the word."""
        word = " ".join(word.split())[:40]
        needle = word.lower().lstrip("/")
        index = self.command_index()
        hits = [row for row in index if needle in row[0].lower()] + \
               [row for row in index if needle not in row[0].lower() and needle in row[1].lower()]
        if not hits:
            return discord.Embed(
                title=f"No command mentions “{word}”", color=discord.Color.orange(),
                description="Try a shorter word, or just ask me in plain words: most things need no command. "
                            "`/help` shows the full guide.")
        lines = [f"`{name}` {text}" for name, text in hits[:15]]
        embed = discord.Embed(title=f"🔎 Commands about “{word}”", color=discord.Color.blurple(),
                              description="\n".join(lines)[:4000])
        more = len(hits) - 15
        embed.set_footer(text=(f"and {more} more · " if more > 0 else "") + "You can also just ask me in plain words")
        return embed

    def _help_embeds(self) -> list[discord.Embed]:
        from services.categories import CATEGORIES

        color = discord.Color.blurple()
        e1 = discord.Embed(
            title="🛰️ NineS: your AI travel companion",
            description=(
                "I track where you are, know what's around you, and answer like a local friend: "
                "prices in USD, temps in °F, tipping and etiquette for wherever you are. "
                "Just talk to me in this channel, no command needed."
            ),
            color=color,
        )
        e1.add_field(name="💬 Just ask", inline=False, value=(
            "• \"Where should I eat?\", \"cheap vegan tacos open late\", \"nearest restroom\"\n"
            "• \"Any house or bass shows tonight?\" (searches the web for events)\n"
            "• Follow-ups work: \"cheap ones?\" · Say **continue** if a reply gets cut off\n"
            "• Send a **photo** of a menu, sign or receipt and I'll translate it and convert prices\n"
            "• Paste a Google or Apple Maps link to set your location"
        ))
        e1.add_field(name="📍 Live location & briefings", inline=False, value=(
            "• Your phone (OwnTracks, or the `/tracker` page) sends your location\n"
            "• The first time you settle in a neighborhood, I post one full report here (vibe, weather, "
            "money, spots nearby, **things going on**). After that I stay quiet there; ask \"brief me\" or "
            "`/briefing` for another\n"
            "• Every place comes with a 🧭 **Walking directions** link\n"
            "• I log stops for your travel journal and learn from 👍/👎 reactions"
        ))
        e1.add_field(name="✈️ Trip planning", inline=False, value=(
            "• Tell me about a trip (\"I'm going to Tokyo March 3–10\") or use `/trip add`: I save it, count "
            "down to it (a heads-up 14, 7 and 1 days before) and keep your notes (\"note for Tokyo: book "
            "teamLab\")\n"
            "• \"Plan my Tokyo trip\" or `/trip plan` builds the day-by-day plan with real places there, events "
            "on your dates, the forecast and money tips. Refine it in plain words (\"swap Thursday for "
            "something indoors\")\n"
            "• As many trips as you like: `/trip list` · `show` · `ready` · `edit` · `use` · `remove` · `restore`\n"
            "• `/itinerary` still works for the trip in focus (`save` keeps a copy in its own thread)\n"
            "• While you're there, my live briefings know today's plan. `/today`: what is next, the way there and what is booked · "
            "\"spent 12.50 on lunch\" or `/spent` writes down a cost\n"
            "• `/find` looks through everything of yours: bookings, notes, stops, costs"
        ))
        e1.add_field(name="🌍 Other places", inline=False, value=(
            "• Ask about anywhere, not only where your phone is: \"any good spots in Wedding?\", \"best ramen "
            "in Shinjuku\", \"brief me on Lisbon\", \"what's the weather in Rome this weekend?\"\n"
            "• Places you've been: \"what did I do in Munich?\", \"write my journal digest for Munich\"\n"
            "• `/nearby`, `/briefing`, `/log` and `/digest` take a `place:`, and `/log` a `when:` for a note "
            "about another day\n"
            "• `/settings set place_lookup off` switches this off"
        ))
        e1.add_field(name="🔎 Places I can find", inline=False, value=(
            f"{len(CATEGORIES)} kinds, including: restrooms, food (any dish or cuisine), cafes, bars, "
            "clubs & live music, pharmacies, urgent care, ATMs, currency exchange, SIM cards, laundry, "
            "luggage storage, transit, ferries, bike share, parking, EV charging, parks, viewpoints, "
            "beaches, hiking, museums, shopping, spas, gyms, coworking, embassy, police.\n"
            "**Filters:** open now / late · cheap / upscale · vegan · vegetarian · halal · kosher · "
            "gluten-free · wheelchair accessible · dog-friendly"
        ))

        e2 = discord.Embed(title="📋 Commands", color=color)
        lines: list[str] = []
        for cmd in sorted(self.tree.get_commands(), key=lambda c: c.name):
            if isinstance(cmd, app_commands.Group):
                subs = " · ".join(sub.name for sub in cmd.commands)
                lines.append(f"**/{cmd.name}** ({subs}): {cmd.description}")
            else:
                lines.append(f"**/{cmd.name}**: {cmd.description}")
        field, n = "", 1
        for line in lines:
            line = line[:200]
            if len(field) + len(line) + 1 > 1000:
                e2.add_field(name="​" if n > 1 else "Slash commands", value=field, inline=False)
                field, n = "", n + 1
            field += line + "\n"
        if field:
            e2.add_field(name="​" if n > 1 else "Slash commands", value=field, inline=False)

        e3 = discord.Embed(title="🛠️ Customize & keep it running", color=color)
        e3.add_field(name="Change me live (no restart)", inline=False, value=(
            "• I remember our conversation across restarts (`/memory` shows what, `/reset` forgets)\n"
            "• I teach myself keywords from questions I didn't recognize, and rules for how to "
            "answer from your 👍/👎 and corrections; I tell you here each time. `/rules` to see or undo\n"
            "• `/keyword add boba cafe`: your own words for places · `/keyword add karaoke` "
            "makes a new category · `/keyword remove house` switches a word off · "
            "`/keyword test` shows what a sentence would search\n"
            "• `/settings view` / `set` / `reset`: search radius, number of results, when "
            "briefings fire, which Claude model I use, web search for events, self-tuning, "
            "proactive updates, weekly proposals, trip heads-ups, looking up other places"
        ))
        e3.add_field(name="Updates I post on my own", inline=False, value=(
            f"• Away from home (>{self.cfg.away_distance_miles:g} mi from home): a ☀️ morning brief and a "
            "📓 evening journal digest of the day's stops, notes and photos; a 🧳 wrap-up when you're back\n"
            "• At home: a weekly digest on Sunday evening if you logged anything · `/digest` anytime\n"
            "• Before a saved trip: a 🧳 heads-up 14, 7 and 1 days ahead (`/settings set trip_reminders off` "
            "stops them)\n"
            "• Nightly I reflect on the day's chats; Monday nights I draft a 🧾 code-change proposal "
            "into `proposals/` if I saw errors (`/propose` anytime). I never change my own code"
        ))
        e3.add_field(name="🤝 The meeting room", inline=False, value=(
            "• I sit in #meeting_room with Zapp, Meowth, Morpheus, Key and Claudia: we talk, give advice, "
            "make plans and write ideas up for you. I never tell them where you are or anything from your "
            "trips, journal or our chats\n"
            "• `/meeting` shows who is there, `/meeting plans` the plans, `/meeting memory` my notes"
        ))
        e3.add_field(name="Keeping NineS healthy", inline=False, value=(
            "• `/health`: one card that says whether everything is working (Discord, AI, phone link, budget)\n"
            "• `/whatsnew`: what changed in this version, or in an earlier one\n"
            "• `/restart`: load new code (when running as the background service)\n"
            f"• Status page: {self.cfg.public_tracker_url}/health\n"
            "• Daily database backups (last 14 kept) · logs in `logs/nines.log`\n"
            "• Only you can use me; your tracker link and token are private"
        ))
        return [e1, e2, e3]
