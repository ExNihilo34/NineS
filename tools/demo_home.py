"""NineS with an invented traveler, for pictures and for trying the desktop program without anybody's own data.

    .venv\\Scripts\\python.exe tools\\demo_home.py <empty folder>        makes the data and runs NineS on it (Ctrl+C ends it)
    .venv-desk\\Scripts\\python.exe -m desktop --home <that folder>      opens the window on it

No Discord, no keys and no AI: maps, weather and money are real, the person, the walks and the notes are not."""
from __future__ import annotations

import asyncio
import json
import math
import os
import random
import sqlite3
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER = 1
DAY = 86400.0
PLACES = [("Alfama", 38.7115, -9.1300), ("Baixa", 38.7110, -9.1370), ("Chiado", 38.7107, -9.1420), ("Príncipe Real", 38.7165, -9.1487),
          ("Belém", 38.6968, -9.2060), ("Campo de Ourique", 38.7170, -9.1665), ("Estrela", 38.7142, -9.1600), ("Graça", 38.7178, -9.1310)]
NOTES = [("Tram 28 before breakfast", "Got a window seat at 7:40, no line at all. Hop off at Graça for the view.", 5),
         ("Custard tarts, still warm", "Two with cinnamon at the counter. Nobody sits, everybody smiles.", 5),
         ("Rain over the river", "Sat it out under the arcade with a coffee. The light afterwards was worth it.", 4),
         ("The tile museum", "Two hours went by like nothing. The long city view from 1700 is at the very end.", 5)]
CHAT = [("Where do people here actually eat lunch?", "Walk uphill, away from the square. In **Alfama** the small places write a *prato do dia* on a paper "
         "tablecloth by the door: soup, a main and coffee for about €10.\n\n- Go before 12:45, tables fill up fast\n- Bread and olives on the table cost "
         "extra; say **não, obrigado** if you don't want them\n- Many close on Sunday evening"),
        ("Is it a good evening for a viewpoint?", "Yes. It stays dry, and the sun goes down behind the bridge.\n\n**Miradouro da Graça** is a 12 minute climb from "
         "where you are. Take a jacket, the wind picks up after dark.")]
SIGHTS = {"Jerónimos Monastery": (38.6979, -9.2068), "Belém Tower": (38.6916, -9.2160), "Campo de Ourique Market": (38.7175, -9.1655),
          "Miradouro da Graça": (38.7166, -9.1310), "National Tile Museum": (38.7247, -9.1137), "Fado Museum": (38.7112, -9.1274),
          "Rossio Station": (38.7143, -9.1408), "Pena Palace": (38.7876, -9.3906), "Quinta da Regaleira": (38.7963, -9.3960),
          "Miradouro de São Pedro de Alcântara": (38.7152, -9.1443)}
PLAN = """**{0} — Belém and the river**
**Morning:** {{Jerónimos Monastery}} before the tour buses. Buy the ticket online, the line at the door is the slow one.
**Afternoon:** Along the water to {{Belém Tower}}, then tram 15 back.
**Evening:** Dinner standing up in {{Campo de Ourique Market}}.

**{1} — Hills and tiles**
**Morning:** Tram 28 up to {{Miradouro da Graça}}, early enough for a seat.
**Afternoon:** {{National Tile Museum}}. Keep the long city view for last.
**Evening:** {{Fado Museum}}, then a small house in Alfama.

**{2} — A day in Sintra**
**Morning:** Train from {{Rossio Station}} (40 minutes), {{Pena Palace}} first.
**Afternoon:** {{Quinta da Regaleira}} and its well.
**Evening:** Back for the sunset at {{Miradouro de São Pedro de Alcântara}}.

**Before you go**
- Book the palace and the monastery with a time
- Bring shoes for cobblestones"""


def plan(days: list) -> str:
    """The invented plan with map links, written the way NineS writes them."""
    text = PLAN.format(*[f"{d:%a %b} {d.day}" for d in days[:3]])
    for name, (lat, lon) in SIGHTS.items():
        text = text.replace("{" + name + "}", f"**[{name}](<https://www.google.com/maps/search/?api=1&query={lat}%2C{lon}>)**")
    return text


def fill(data: Path) -> None:
    """An invented week in Lisbon."""
    from services.storage import CompanionStorage
    db_path = data / "nines_companion.db"
    store = CompanionStorage(db_path)
    asyncio.run(store.init_db())
    rng, now = random.Random(7), time.time()
    db = sqlite3.connect(db_path)
    where = PLACES[0]
    address = "Largo das Portas do Sol, 1100-411 Lisboa, Portugal"
    db.execute("INSERT INTO user_state (user_id, latitude, longitude, neighborhood, city, country, country_code, formatted_address, accuracy_m, "
               "updated_at, dwell_started_at, dwell_anchor_lat, dwell_anchor_lon) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (USER, where[1], where[2], where[0], "Lisbon", "Portugal", "PT", address, 12, now - 240, now - 2700, where[1], where[2]))
    for back in range(6, -1, -1):
        day = now - back * DAY
        route = [PLACES[0], *rng.sample(PLACES[1:], 3), PLACES[0]] if back else [PLACES[2], PLACES[1], PLACES[0]]
        step_hours = 9.0 / len(route) if back else 0.9
        hour = -9.0 if back else -3.4
        for here, there in zip(route, route[1:]):
            for i in range(14):
                f, wave = i / 14, math.sin(i / 14 * math.pi)
                db.execute("INSERT INTO location_history (user_id, latitude, longitude, neighborhood, city, country, recorded_at) VALUES (?,?,?,?,?,?,?)",
                           (USER, here[1] + (there[1] - here[1]) * f + wave * rng.uniform(-.0012, .0012), here[2] + (there[2] - here[2]) * f + wave * rng.uniform(-.0012, .0012),
                            here[0], "Lisbon", "Portugal", day + (hour + step_hours * 0.5 * f) * 3600))
            stay = step_hours * 0.5 * 3600
            begin = day + (hour + step_hours * 0.5) * 3600
            db.execute("INSERT INTO trip_stops (user_id, latitude, longitude, neighborhood, city, country, country_code, arrived_at, last_seen_at, duration_minutes) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?)", (USER, there[1], there[2], there[0], "Lisbon", "Portugal", "PT", begin, begin + stay, stay / 60))
            hour += step_hours
    for n, (title, body, stars) in enumerate(NOTES):
        place = PLACES[n % len(PLACES)]
        db.execute("INSERT INTO travel_journal (user_id, entry_type, title, body, latitude, longitude, neighborhood, city, country, country_code, weather_summary, rating, created_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (USER, "note", title, body, place[1], place[2], place[0], "Lisbon", "Portugal", "PT", "61°F (16°C), Partly cloudy", stars, now - n * 2.3 * DAY - 7200))
    db.commit()
    db.close()

    async def talk() -> None:
        for question, answer in CHAT:
            await store.add_conversation_turns(USER, question, answer)
    asyncio.run(talk())

    from services import bookings, checklist, spending, today, trip as trips
    first = today.local_date("Europe/Lisbon") - timedelta(days=1)               # the invented traveler is on the second day of the trip
    days = [first + timedelta(days=n) for n in range(4)]
    todo = checklist.starter("PT")
    for item in todo[:5]:
        item["done"] = True
    lisbon = trips.save_trip(USER, trips.Trip.from_dict({
        "destination": "Lisbon", "city": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 38.7115, "lon": -9.137, "start": days[0].isoformat(),
        "end": days[3].isoformat(), "itinerary": plan(days),
        "places": [{"name": n, "lat": a, "lon": o} for n, (a, o) in SIGHTS.items()]}))
    booked: list = []
    for row in ({"kind": "flight", "title": "Flight to Lisbon", "date": days[0].isoformat(), "time": "7:05", "end_time": "10:40", "place": "Terminal 1", "code": "QX7RTL", "note": "Seat 14A"},
                {"kind": "stay", "title": "Casa do Largo", "date": days[0].isoformat(), "time": "15:00", "end_date": days[3].isoformat(), "end_time": "11:00",
                 "place": "Largo das Portas do Sol", "code": "4417-209"},
                {"kind": "table", "title": "Dinner with fado", "date": days[1].isoformat(), "time": "20:30", "place": "Rua dos Remédios", "note": "Two people"}):
        booked, _ = bookings.save(booked, row)
    spent: list = []
    for back, text, usd in ((20, "$212 flight to Lisbon", 1), (1, "14.50 taxi from the airport", 0.86), (1, "38 dinner at the tasca", 0.86), (1, "7.80 pasteis and coffee", 0.86),
                            (0, "6.40 breakfast", 0.86), (0, "8 National Tile Museum entry", 0.86), (0, "19 postcards and a tin of sardines", 0.86)):
        line = spending.read(text, "EUR")
        spent, _ = spending.save(spent, {**line, "date": (days[1] - timedelta(days=back)).isoformat()}, usd, days[1].isoformat())
    trips.update_trip(USER, lisbon.id, todo=todo, bookings=booked, spent=spent, budget=900.0)
    trips.save_trip(USER, trips.Trip.from_dict({"destination": "Kyoto", "city": "Kyoto", "country": "Japan", "country_code": "JP", "lat": 35.0116, "lon": 135.7681,
                                                "start": (first + timedelta(days=80)).isoformat(), "end": (first + timedelta(days=87)).isoformat()}))
    trips.select_trip(USER, lisbon.id)
    from services import keeps, phrases
    phrases.add([{"said": a, "local": b, "sound": c, "tip": d} for a, b, c, d in (
        ("The check, please", "A conta, por favor", "uh KOHN-tuh, poor fuh-VOR", "It only comes when you ask."),
        ("Do you speak English?", "Fala inglês?", "FAH-luh een-GLESH", ""),
        ("Where is the restroom?", "Onde é a casa de banho?", "OHN-deh eh uh KAH-zuh deh BAHN-yoo", ""),
        ("Thank you", "Obrigado", "oh-bree-GAH-doo", "A woman says obrigada."))], "Portugal", "PT", "Portuguese", "pt")
    for name, kind, lat, lon, note in (("Museu Nacional do Azulejo", "Museum", 38.7249, -9.1139, "Tiles from five centuries. Closed on Mondays."),
                                       ("Miradouro da Senhora do Monte", "Viewpoint", 38.7191, -9.1327, ""),
                                       ("LX Factory", "Market", 38.7036, -9.1788, "The bookshop with the printing press"),
                                       ("Nishiki Market", "Market", 35.0050, 135.7649, "Go hungry, before noon")):
        row = keeps.keep({"name": name, "category": kind, "lat": lat, "lon": lon})
        if note:
            keeps.change(row["id"], note=note)
    notes = [(now - 9 * 3600, "☀️ **Morning Brief — Alfama, Lisbon**\nDry until the evening. Good day for the Tile Museum, it opens at 10 AM."),
             (now - 1800, "🧳 **Kyoto, Japan in 79 days**\nNo day-by-day plan yet.")]
    (data / "notices.json").write_text(json.dumps({"seen": now - 3600, "notices": [{"at": a, "text": t} for a, t in notes]}, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    home = Path(sys.argv[1]).resolve()
    data = home / "data"
    fresh = not data.exists()
    if fresh and home.exists() and any(home.iterdir()):
        print("That folder is not empty. Give a new one.")
        return 2
    for name in list(os.environ):
        if any(x in name.upper() for x in ("KEY", "TOKEN", "SECRET", "DISCORD", "ORACLE")):
            os.environ.pop(name)
    for name in ("DISCORD_BOT_TOKEN", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_MAPS_API_KEY", "ORACLE_SSH", "PHOTOS_LIBRARY", "PUBLIC_TRACKER_URL"):
        os.environ[name] = ""                          # an empty value wins over the .env file
    os.environ.update(DISCORD_DEFAULT_USER_ID=str(USER), TRACKER_SECRET_TOKEN="demo" * 10, TRACKER_PORT="8785", DESK_PORT="8787",
                      HOME_LAT="0", HOME_LON="0", DRY_RUN="1", NINES_MEETING_ROOM="0")
    data.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    os.chdir(home)
    import config
    config.BASE_DIR = home
    from services import finds, keeps, mentions, live_config, notices, phrases, trip
    for name in dir(live_config):
        value = getattr(live_config, name)
        if isinstance(value, Path):
            setattr(live_config, name, data / value.name if value.suffix else data)
    trip.TRIPS_FILE = data / "trips.json"
    keeps.enable(data / "keeps.json")
    mentions.enable(data / "mentions.json")
    finds.enable(data / "finds.json")
    phrases.enable(data)
    if fresh:
        fill(data)
    notices.enable(data / "notices.json")
    import run
    asyncio.run(run.main())
    return 0


if __name__ == "__main__":
    sys.exit(main())
