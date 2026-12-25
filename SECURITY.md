# Security and privacy

NineS handles your live location, so treat its settings like passwords.

## Your keys and data
- Discord token, API keys and the tracker secret live only in `.env` on your own computer. This repo ships only `.env.example`, with empty values.
- Your GPS history, journal and chats are stored in `data/` on your computer. `data/` and `logs/` are never uploaded (see `.gitignore`).
- Generate a long random `TRACKER_SECRET_TOKEN` (`python -c "import secrets; print(secrets.token_urlsafe(32))"`). Anyone with it can post locations as you.
- Expose the tracker only through an HTTPS tunnel (Tailscale Funnel, Cloudflare Tunnel or ngrok), never by opening a router port.
- Set your own `HOME_LAT` / `HOME_LON` in `.env`; there is no built-in home.
- Set `DISCORD_DEFAULT_USER_ID` to your own Discord user ID: NineS answers only the users listed there and in `ALLOWED_DISCORD_USER_IDS`, and refuses to start when both are blank. In the Discord Developer Portal, turn off **Public Bot** for NineS's bot.
- Keep NineS's channel (`DISCORD_ALERT_CHANNEL_ID`) private to you and the bot. NineS posts its answers there, including answers to your DMs, and also location alerts and `/status`, which shows where you are.

## What leaves your computer
NineS stores its data locally, but it needs online services to work. This is what each one receives:

- **The AI provider** (Anthropic's Claude, or Google Gemini if you use it): every chat message and photo you send, the recent conversation and its summary, and with each question your exact coordinates, address, neighborhood, saved hotel, local weather, nearby places, your saved trips and the rules NineS has learned. Journal stories and digests also send the GPS stops, trail and notes they are written from. When NineS searches the web, your city and country go with the search as an approximate location.
- **Map and place services:** your coordinates, and the places you ask about, go to OpenStreetMap's Nominatim (addresses) and to public Overpass servers (nearby places). NineS tries the Overpass servers listed in `OVERPASS_URLS` in `services/location.py` in turn: overpass-api.de, overpass.private.coffee, maps.mail.ru and overpass.kumi.systems. Remove any you don't want from that list. With a `GOOGLE_MAPS_API_KEY`, Google's Geocoding and Places APIs get these requests first.
- **Weather and money:** your coordinates go to Open-Meteo (weather and time zone); currency and country codes (no position) go to open.er-api.com, frankfurter.dev and restcountries.com.
- **Phrase audio:** the text of a `/phrase` clip, and of each phrase in the phrasebook the first time it is spoken, goes to Google Translate's speech service.
- **Unfinished notes:** a journal note that was started and not saved stays in `data/` on your computer until you save it or empty it.
- **Costs:** what you write down for a trip stays in `data/trips.json` on your computer. Only the sums per kind go into a chat prompt, never the list; the exchange rate is asked for all currencies at once, without your amounts.
- **Places in answers:** the places the last 80 answers name stay in `data/mentions.json` on your computer. "Start fresh" empties the file.
- **Place searches:** the last 60 searches that found something, with the spot they were made from, stay in `data/finds.json` on your computer for 30 days. "Forget these" in the window empties the file.
- **Bookings:** a confirmation you paste is read by the same language model as the chat. Numbers that look like payment cards are blanked first. The booking codes stay in `data/trips.json` on your computer and are never put into a later prompt.
- **Discord:** everything NineS posts goes through Discord.
- **Your tunnel** (Tailscale Funnel, Cloudflare Tunnel or ngrok) carries the GPS points from your phone to NineS.

## Reporting a problem
Please report security issues privately through this repository's **Security** tab ("Report a vulnerability") rather than in a public issue. If that button is not shown, open a GitHub issue that only asks for a private way to contact the maintainer, without any details of the problem.
