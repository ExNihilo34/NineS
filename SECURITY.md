# Security and privacy

NineS handles your live location, so treat its settings like passwords.

## Your keys and data
- Discord token, API keys and the tracker secret live only in `.env` on your own computer. This repo ships only `.env.example`, with empty values.
- Your GPS history, journal and chats are stored in `data/` on your computer. `data/` and `logs/` are never uploaded (see `.gitignore`).
- Generate a long random `TRACKER_SECRET_TOKEN` (`python -c "import secrets; print(secrets.token_urlsafe(32))"`). Anyone with it can post locations as you.
- Expose the tracker only through an HTTPS tunnel (Tailscale Funnel, Cloudflare Tunnel or ngrok), never by opening a router port.
- Set your own `HOME_LAT` / `HOME_LON` in `.env`; there is no built-in home.

## Reporting a problem
Please report security issues privately through this repository's **Security** tab ("Report a vulnerability") rather than in a public issue.
