from __future__ import annotations

import asyncio
import html
import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING, Any

from services.location import build_google_maps_url, haversine_meters, meters_to_miles
from services.storage import CompanionStorage, JournalEntry
from services.weather_currency import WeatherAndCurrencyService

if TYPE_CHECKING:
    from services.agent import TravelCompanionAgent


logger = logging.getLogger(__name__)


class TravelJournalService:
    """Dedicated service for NineS's Travel Log & Journal (logging, timeline views, AI travelogues, and HTML/MD exports)."""

    def __init__(
        self,
        storage: CompanionStorage,
        weather_currency: WeatherAndCurrencyService,
    ) -> None:
        self.storage = storage
        self.weather_currency = weather_currency
        self._late: set[asyncio.Task[None]] = set()        # weather still on its way to a note

    async def log_moment(
        self,
        user_id: int,
        note: str,
        rating: int | None = None,
        media_url: str | None = None,
        entry_type: str = "note",
        place: Any = None,
        when: float | None = None,
        wait: bool = True,
    ) -> JournalEntry:
        """Stamp a personal travel note, rating, or photo with live phone GPS coordinates and °F weather.

        1.6.0: `place` (a services.places.PlaceFocus) files the note at that place instead of where the
        phone is now, and `when` (a timestamp) back-dates it: "that bar in Cologne last week". A note
        filed somewhere else, or for another day, carries no weather: the weather NineS can look up is
        only the weather here and now.

        5.1.0: the note is written first and the weather is added to it afterwards, so a slow or broken
        weather service can neither delay nor lose it. `wait=False` returns as soon as the note is safe."""
        if place is not None:
            lat, lon = float(place.lat), float(place.lon)
            neighborhood = getattr(place, "neighborhood", "") or ""
            city = getattr(place, "city", "") or ""
            country = getattr(place, "country", "") or ""
            cc = getattr(place, "country_code", "") or ""
        else:
            state = await self.storage.get_user_state(user_id)
            lat = state.latitude if state else 0.0
            lon = state.longitude if state else 0.0
            neighborhood = state.neighborhood if state else ""
            city = state.city if state else ""
            country = state.country if state else ""
            cc = state.country_code if state else ""

        title = f"{neighborhood or city or 'Travel Moment'}"
        if city and neighborhood and neighborhood != city:
            title = f"{neighborhood}, {city}"
        if place is not None and getattr(place, "label", ""):
            title = str(place.label)

        entry = await self.storage.add_journal_entry(
            user_id=user_id,
            entry_type=entry_type,
            title=title,
            body=note,
            latitude=lat,
            longitude=lon,
            neighborhood=neighborhood,
            city=city,
            country=country,
            country_code=cc,
            media_url=media_url,
            rating=rating,
            created_at=when,
        )
        if place is None and when is None and (lat != 0.0 or lon != 0.0):
            job = asyncio.create_task(self._add_weather(entry))
            self._late.add(job)                            # a task nobody holds may vanish before it is done
            job.add_done_callback(self._late.discard)
            if wait:
                await job
        return entry

    async def _add_weather(self, entry: JournalEntry) -> None:
        try:
            w = await self.weather_currency.get_local_weather(entry.latitude, entry.longitude)
            if w:
                entry.weather_summary = f"{w.temp_f}°F ({w.temp_c}°C), {w.condition}"
                await self.storage.set_journal_weather(entry.user_id, entry.id, entry.weather_summary)
        except Exception as exc:                           # the note itself is safe
            logger.warning("A journal note has no weather (%s)", type(exc).__name__)

    async def format_timeline_view(self, user_id: int, days: int = 7) -> str:
        """Render a chronological view of personal journal entries and confirmed 15+ min GPS stops."""
        since_ts = time.time() - max(1, days) * 86400
        entries = await self.storage.get_journal_entries(user_id, since_ts=since_ts, limit=40)
        stops = await self.storage.get_stops_since(user_id, since_ts=since_ts)

        if not entries and not stops:
            return (
                f"📓 **Your Travel Journal has no entries in the last {days} day(s) yet.**\n"
                "- Use `/log note:<your memory or food review> rating:5` to log a moment right where you stand.\n"
                "- React with `📓` to any message or photo in Discord to bookmark it.\n"
                "- Keep `/tracker` or OwnTracks running and NineS will automatically log every `15+ minute` stop!"
            )

        lines = [f"📓 **NineS Travel Log & Journal — Last {days} Day(s)**"]
        if entries:
            lines.append(f"\n**✍️ Personal Moments & Bookmarks ({len(entries)}):**")
            for e in entries[-15:]:
                ts = datetime.fromtimestamp(e.created_at).strftime("%b %d, %I:%M %p")
                stars = f" {'⭐' * e.rating}" if e.rating else ""
                loc_str = f" — *{e.title}*" if e.title else ""
                w_str = f" (`{e.weather_summary}`)" if e.weather_summary else ""
                photo_str = f" [📷 Photo]({e.media_url})" if e.media_url else ""
                map_str = ""
                if e.latitude != 0.0 or e.longitude != 0.0:
                    m_url = build_google_maps_url(e.title or "Spot", e.latitude, e.longitude)
                    map_str = f" · [Map]({m_url})"
                lines.append(
                    f"- **{ts}**{loc_str}{stars}{w_str}: {e.body[:220]}{photo_str}{map_str}"
                )

        if stops:
            lines.append(f"\n**📍 Confirmed 15+ Min GPS Stops ({len(stops)}):**")
            for s in stops[-12:]:
                arr = datetime.fromtimestamp(s.arrived_at).strftime("%b %d, %I:%M %p")
                m_url = build_google_maps_url(s.neighborhood or s.city, s.latitude, s.longitude)
                lines.append(
                    f"- **{arr}** — **[{s.neighborhood}, {s.city}]({m_url})** "
                    f"({int(round(s.duration_minutes))} min stay)"
                )

        lines.append(
            "\n💡 *Tip: Run `/journal action:story` to weave these into a polished travelogue, or `/journal action:export` to download your illustrated HTML/Markdown keepsake journal!*"
        )
        return "\n".join(lines)

    async def generate_story(
        self, agent: "TravelCompanionAgent", user_id: int, days: int = 3
    ) -> str:
        """Synthesize personal journal notes, ratings, photos, and confirmed stops into a narrative chapter."""
        since_ts = time.time() - max(1, days) * 86400
        entries = await self.storage.get_journal_entries(user_id, since_ts=since_ts, limit=50)
        stops = await self.storage.get_stops_since(user_id, since_ts=since_ts)
        history = await self.storage.get_history_since(user_id, since_ts=since_ts)

        if not entries and not stops and not history:
            return "📓 No journal entries or GPS stops found for that window yet. Log a moment with `/log` first!"

        total_meters = 0.0
        for i in range(1, len(history)):
            step = haversine_meters(
                history[i - 1]["latitude"],
                history[i - 1]["longitude"],
                history[i]["latitude"],
                history[i]["longitude"],
            )
            if step < 50000:
                total_meters += step
        total_miles = meters_to_miles(total_meters)

        raw_log_lines = [f"Total Distance Covered: {total_miles:.2f} miles"]
        for e in entries:
            ts = datetime.fromtimestamp(e.created_at).strftime("%Y-%m-%d %I:%M %p")
            raw_log_lines.append(
                f"[ENTRY {ts}] Place: {e.title} ({e.country}) | Weather: {e.weather_summary} | "
                f"Rating: {e.rating or 'N/A'}/5 | Photo: {e.media_url or 'None'} | Note: {e.body}"
            )
        for s in stops:
            arr = datetime.fromtimestamp(s.arrived_at).strftime("%Y-%m-%d %I:%M %p")
            dep = datetime.fromtimestamp(s.last_seen_at).strftime("%I:%M %p")
            m_url = build_google_maps_url(s.neighborhood or s.city, s.latitude, s.longitude)
            raw_log_lines.append(
                f"[GPS STOP {arr} - {dep}] {s.neighborhood}, {s.city}, {s.country} "
                f"({int(round(s.duration_minutes))} min) | Address: {s.formatted_address} | Map: {m_url}"
            )

        prompt = (
            f"Write a vivid, personal **Travel Journal Narrative** covering the user's last {days} day(s) abroad "
            "using ONLY the real logged entries, ratings, weather stamps, and confirmed GPS stops below:\n\n"
            + "\n".join(raw_log_lines)
            + "\n\nGuidelines:\n"
            "- Weave their personal notes, ratings, weather, and confirmed stops into an engaging chronological travelogue.\n"
            "- Preserve exact place names, times (12-hour AM/PM), temperatures in °F, and include clickable Google Maps links.\n"
            "- Never invent places or events that aren't in the log."
        )
        return await agent.ask(user_id, prompt, remember=False, long_form=True)

    async def export_files(self, user_id: int, days: int = 30) -> tuple[str, str, str]:
        """Return (markdown_content, html_content, filename_stem) for downloading the full Travel Journal."""
        since_ts = time.time() - max(1, days) * 86400
        entries = await self.storage.get_journal_entries(user_id, since_ts=since_ts, limit=200)
        stops = await self.storage.get_stops_since(user_id, since_ts=since_ts)
        history = await self.storage.get_history_since(user_id, since_ts=since_ts)

        total_meters = 0.0
        for i in range(1, len(history)):
            step = haversine_meters(
                history[i - 1]["latitude"],
                history[i - 1]["longitude"],
                history[i]["latitude"],
                history[i]["longitude"],
            )
            if step < 50000:
                total_meters += step
        total_miles = meters_to_miles(total_meters)

        date_str = datetime.now().strftime("%Y-%m-%d")
        stem = f"NineS_Travel_Journal_{date_str}"

        md_lines = [
            f"# 🛰️ NineS Travel Log & Journal ({date_str})",
            "",
            f"- **Window:** Last {days} days",
            f"- **Total Distance Tracked:** {total_miles:.2f} miles ({total_meters:,.0f} m)",
            f"- **Personal Entries:** {len(entries)}",
            f"- **Confirmed 15+ Min Stops:** {len(stops)}",
            "",
            "## ✍️ Logged Moments & Reviews",
        ]
        html_cards: list[str] = []

        if not entries:
            md_lines.append("_No personal entries logged yet._")
        for e in entries:
            ts = datetime.fromtimestamp(e.created_at).strftime("%b %d, %Y · %I:%M %p")
            stars = "⭐" * (e.rating or 0)
            m_url = (
                build_google_maps_url(e.title or "Location", e.latitude, e.longitude)
                if (e.latitude != 0.0 or e.longitude != 0.0)
                else ""
            )
            md_lines.append(f"### {ts} — {e.title or 'Travel Note'} {stars}")
            if e.weather_summary:
                md_lines.append(f"- **Weather:** {e.weather_summary}")
            if m_url:
                md_lines.append(
                    f"- **Location:** [{e.title}]({m_url}) (`{e.latitude:.4f}, {e.longitude:.4f}`)"
                )
            if e.media_url:
                md_lines.append(f"- **Photo:** [View Image]({e.media_url})")
            md_lines.append(f"\n{e.body}\n")

            img_tag = (
                f'<div style="margin-top:10px;"><a href="{html.escape(e.media_url)}" target="_blank">'
                f'<img src="{html.escape(e.media_url)}" style="max-width:100%;border-radius:8px;" /></a></div>'
                if e.media_url
                else ""
            )
            map_link_html = (
                f' · <a href="{html.escape(m_url)}" target="_blank" style="color:#58a6ff;">Google Maps ↗</a>'
                if m_url
                else ""
            )
            html_cards.append(
                f"""
                <div class="card">
                  <div class="meta">{html.escape(ts)} · {html.escape(e.weather_summary or '')}{map_link_html}</div>
                  <h3>{html.escape(e.title or 'Travel Moment')} {html.escape(stars)}</h3>
                  <p>{html.escape(e.body)}</p>
                  {img_tag}
                </div>
                """
            )

        md_lines.append("\n## 📍 Confirmed 15+ Minute Stops")
        stop_rows_html: list[str] = []
        if not stops:
            md_lines.append("_No 15+ minute stops logged yet._")
        for s in stops:
            arr = datetime.fromtimestamp(s.arrived_at).strftime("%b %d, %I:%M %p")
            dep = datetime.fromtimestamp(s.last_seen_at).strftime("%I:%M %p")
            m_url = build_google_maps_url(s.neighborhood or s.city, s.latitude, s.longitude)
            md_lines.append(
                f"- **{arr} – {dep}** ({int(round(s.duration_minutes))} min): "
                f"[{s.neighborhood}, {s.city} ({s.country})]({m_url}) — `{s.formatted_address}`"
            )
            stop_rows_html.append(
                f"<tr><td>{html.escape(arr)} – {html.escape(dep)}</td>"
                f"<td><strong>{html.escape(s.neighborhood)}, {html.escape(s.city)}</strong></td>"
                f"<td>{int(round(s.duration_minutes))} min</td>"
                f'<td><a href="{html.escape(m_url)}" target="_blank" style="color:#58a6ff;">Map ↗</a></td></tr>'
            )

        html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>NineS Travel Journal — {html.escape(date_str)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background:#0d1117; color:#e6edf3; max-width:760px; margin:0 auto; padding:24px; line-height:1.55; }}
    h1, h2 {{ border-bottom:1px solid #30363d; padding-bottom:8px; margin-top:24px; }}
    .stats {{ display:grid; grid-template-columns:repeat(3, 1fr); gap:12px; margin:16px 0; }}
    .stat {{ background:#161b22; border:1px solid #30363d; border-radius:10px; padding:14px; text-align:center; }}
    .stat .val {{ font-size:1.4rem; font-weight:700; color:#58a6ff; }}
    .card {{ background:#161b22; border:1px solid #30363d; border-radius:12px; padding:16px; margin-bottom:14px; }}
    .card h3 {{ margin:4px 0 8px 0; }}
    .meta {{ font-size:0.82rem; color:#8b949e; }}
    table {{ width:100%; border-collapse:collapse; margin-top:12px; background:#161b22; border-radius:10px; overflow:hidden; }}
    th, td {{ padding:10px 12px; border-bottom:1px solid #30363d; text-align:left; font-size:0.9rem; }}
    th {{ color:#8b949e; font-size:0.8rem; text-transform:uppercase; }}
  </style>
</head>
<body>
  <h1>🛰️ NineS Travel Log &amp; Journal</h1>
  <div class="stats">
    <div class="stat"><div class="val">{total_miles:.2f} mi</div><div class="meta">Distance Tracked</div></div>
    <div class="stat"><div class="val">{len(entries)}</div><div class="meta">Journal Moments</div></div>
    <div class="stat"><div class="val">{len(stops)}</div><div class="meta">15+ Min Stops</div></div>
  </div>
  <h2>✍️ Logged Moments &amp; Reviews</h2>
  {''.join(html_cards) if html_cards else '<p style="color:#8b949e;">No personal entries logged yet.</p>'}
  <h2>📍 Confirmed 15+ Minute Stops</h2>
  <table>
    <thead><tr><th>Time</th><th>Place</th><th>Stay</th><th>Map</th></tr></thead>
    <tbody>{''.join(stop_rows_html) if stop_rows_html else '<tr><td colspan="4">No stops recorded yet.</td></tr>'}</tbody>
  </table>
</body>
</html>"""
        return "\n".join(md_lines), html_doc, stem
