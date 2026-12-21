"""2.11.0: a small, key-free web lookup for models that have no web search of their own (Oracle).

It reads DuckDuckGo's plain HTML results page and returns the top hits as
{"title", "url", "snippet"}. A failure returns nothing and never stops an answer.
"""
from __future__ import annotations

import html
import re
from urllib.parse import parse_qs, unquote, urlparse

import httpx

SEARCH_URL = "https://html.duckduckgo.com/html/"
_RESULT = re.compile(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)', re.S)
_SNIPPET = re.compile(r'class="result__snippet"[^>]*>(.*?)</a>', re.S)
_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub("", fragment)).split())


def _real_url(href: str) -> str:
    """DuckDuckGo wraps links as //duckduckgo.com/l/?uddg=<the real address>."""
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        return unquote(target) or href
    return href


def parse_results(page: str, limit: int = 5) -> list[dict]:
    out: list[dict] = []
    for href, title, rest in _RESULT.findall(page):
        url = _real_url(html.unescape(href))
        if not url.startswith("http") or "duckduckgo.com/y.js" in url:
            continue                                   # ads
        snip = _SNIPPET.search(rest)
        out.append({"title": _text(title)[:120], "url": url, "snippet": _text(snip.group(1))[:300] if snip else ""})
        if len(out) >= limit:
            break
    return out


async def search(query: str, limit: int = 5) -> list[dict]:
    query = " ".join((query or "").split())[:200]
    if not query:
        return []
    async with httpx.AsyncClient(timeout=15, follow_redirects=True,
                                 headers={"User-Agent": "Mozilla/5.0 (NineS travel companion)"}) as http:
        resp = await http.post(SEARCH_URL, data={"q": query})
        resp.raise_for_status()
    return parse_results(resp.text, limit)
