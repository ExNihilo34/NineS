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


# 3.3.0: NineS's longer jobs (a trip plan, a report) are pages of instructions, and searching the web for a piece
# of them found style guides about "formatting". Such a prompt now says in plain words what to look up.
LOOK_UP = "=== LOOK UP ==="
MAX_QUERIES = 3


def look_up(*queries: str) -> str:
    """The block a long prompt ends with: one web search per line."""
    lines = [" ".join(q.split())[:150] for q in queries if q and q.strip()]
    return f"\n\n{LOOK_UP}\n" + "\n".join(lines[:MAX_QUERIES]) if lines else ""


def queries_in(prompt: str) -> list[str]:
    """What to search for: the LOOK UP lines, else the traveler's own words, else nothing at all."""
    if LOOK_UP in prompt:
        block = prompt.rsplit(LOOK_UP, 1)[1].strip().split("\n\n", 1)[0]
        return [" ".join(q.split())[:200] for q in block.splitlines() if q.strip()][:MAX_QUERIES]
    marker = "=== USER REQUEST ==="
    if marker in prompt:
        prompt = prompt.rsplit(marker, 1)[1]
    elif len(prompt) > 400:
        return []                                      # instructions, not a question
    words = " ".join(prompt.split())[:200]
    return [words] if words else []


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
