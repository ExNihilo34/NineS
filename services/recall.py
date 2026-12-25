"""One search over everything the traveler has (5.0.0): kept places, journal, stops, trips with their bookings and costs, phrases and past
answers. Works on what the window is shown anyway, with and without a running engine. No index, no model: a few thousand short texts are read
in milliseconds. Standard library only."""
from __future__ import annotations

import re
import unicodedata
from typing import Any

MOST = 24
EACH = 5                          # of one kind, so that a hundred stops do not hide the one trip
_WORD = re.compile(r"\w+")


def fold(text: Any) -> str:
    """Lower case, without accents: "sao miguel" finds "São Miguel"."""
    return "".join(c for c in unicodedata.normalize("NFKD", str(text or "").casefold()) if not unicodedata.combining(c))


def _score(words: list[str], title: str, detail: str) -> int:
    """0 = not all words are there. The title counts more than the rest, a word's beginning more than its middle."""
    head, rest = fold(title), fold(detail)
    starts, inside = _WORD.findall(head), _WORD.findall(rest)
    total = 0
    for w in words:
        if any(s.startswith(w) for s in starts):
            total += 8
        elif w in head:
            total += 4
        elif any(s.startswith(w) for s in inside):
            total += 2
        elif len(w) > 2 and w in rest:
            total += 1
        else:
            return 0
    return total + (4 if head.startswith(" ".join(words)) else 0)


def _around(words: list[str], text: str, size: int = 110) -> str:
    """The part of a long text where the first found word stands."""
    text = " ".join(re.sub(r"[*_#`]|\]\(<?[^)]*>?\)|\[", "", text or "").split())
    if len(text) <= size:
        return text
    low = text.casefold()
    at = min((i for i in (low.find(w) for w in words) if i >= 0), default=0)
    start = max(0, at - 35)
    start = text.rfind(" ", 0, start) + 1 if start else 0
    piece = text[start:start + size].rsplit(" ", 1)[0]
    return ("…" if start else "") + piece + ("…" if start + size < len(text) else "")


def _rows(data: dict) -> list[dict]:
    """Everything as {kind, title, detail, at, zone, go}: `go` says which page to open and with what."""
    out: list[dict] = []

    def add(kind: str, title: str, detail: str, go: list, at: float = 0, day: str = "", zone: str = "", more: str = "") -> None:
        out.append({"kind": kind, "title": title or detail[:60], "detail": detail, "at": at, "day": day, "zone": zone, "more": more, "go": go})

    for p in data.get("kept") or []:
        add("kept", p["name"], " · ".join(x for x in (p.get("note"), p.get("category"), p.get("address")) if x), ["here", {"kept": True, "id": p["id"]}], p.get("at") or 0)
    for t in data.get("trips") or []:
        words = [t.get("interests") or "", *[n for n in t.get("notes") or [] if isinstance(n, str)]]
        add("trip", t["title"], " · ".join(w for w in words if w), ["trips", {"id": t["id"]}], day=t.get("start") or "")
        for b in t.get("bookings") or []:
            add("booking", b["title"], " · ".join(x for x in (b.get("place"), b.get("code"), b.get("note"), t["title"]) if x),
                ["trips", {"id": t["id"], "part": "days", "day": b.get("date") or ""}], day=b.get("date") or "")
        for c in t.get("costs") or []:
            add("cost", c["what"] or "A cost", t["title"], ["trips", {"id": t["id"], "part": "money"}], day=c["date"], more=f"{c['amount']:,.2f} {c['currency']}")
        for d in t.get("days") or []:
            add("plan", d.get("title") or d.get("label") or "", " ".join(f"{p.get('when') or ''} {p['text']}".strip() for p in d["parts"]) if d.get("parts") else d.get("text") or "", ["trips", {"id": t["id"], "part": "days", "day": d.get("date") or ""}], day=d.get("date") or "")
    for e in data.get("entries") or []:
        add("journal", e["title"], " · ".join(x for x in (e["body"], e["place"]) if x), ["journal", {"at": e["at"], "zone": e.get("zone") or ""}], e["at"], zone=e.get("zone") or "")
    stops: dict[tuple, dict] = {}
    for s in data.get("stops") or []:
        seen = stops.setdefault((s["place"], s["address"]), {**s, "times": 0})
        seen["times"] += 1
        if s["arrived"] > seen["arrived"]:
            seen.update({k: s[k] for k in s})
    for s in stops.values():
        add("stop", s["place"], s["address"], ["journal", {"at": s["arrived"], "zone": s.get("zone") or ""}], s["arrived"], zone=s.get("zone") or "",
            more=f"{s['times']} times" if s["times"] > 1 else "")
    for p in data.get("phrases") or []:
        add("phrase", p["said"], " · ".join(x for x in (p["local"], p["sound"], p["country"]) if x), ["toolkit", "phrase"], p.get("at") or 0)
    turns = data.get("turns") or []
    for asked, answer in zip(turns, turns[1:]):
        if asked["role"] == "user" and answer["role"] != "user":
            add("chat", asked["text"], answer["text"], ["here", {"talk": True}], answer.get("at") or 0)
    return out


def search(asked: str, data: dict) -> list[dict]:
    words = _WORD.findall(fold(asked))[:8]
    if not words or len("".join(words)) < 2:
        return []
    hits = [(_score(words, r["title"], r["detail"]), r) for r in _rows(data)]
    # Newest first, then best first: Python's sort keeps the earlier order among equals.
    hits = sorted((h for h in hits if h[0]), key=lambda h: h[1]["day"] or "", reverse=True)
    hits = sorted(sorted(hits, key=lambda h: h[1]["at"], reverse=True), key=lambda h: h[0], reverse=True)
    out, count = [], {}
    for _, r in hits:
        count[r["kind"]] = count.get(r["kind"], 0) + 1
        if count[r["kind"]] <= EACH and len(out) < MOST:
            out.append({**r, "title": _around(words, r["title"], 90), "detail": _around(words, r["detail"])})
    return out
