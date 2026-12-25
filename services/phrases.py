"""The phrasebook (4.4.0): sentences NineS put into another language, kept with their sound in `data/phrases.json` and
`data/phrases/<id>.mp3`, so the second time needs no internet and no waiting. On this PC only.

Off until `enable(folder)` is called (run.py does that), so tests and dry runs never write a file."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("nines.phrases")

MOST = 400
TRASH = 20
# Countries where the traveler's own language does.
ENGLISH = {"US", "GB", "IE", "CA", "AU", "NZ", "JM", "BS", "BB", "SG", "BZ", "TT", "PR", "GU", "VI"}
ESSENTIALS = ("Hello", "Please", "Thank you", "Excuse me", "Do you speak English?", "How much is this?", "The check, please",
              "Can I pay by card?", "Where is the restroom?", "Please take me to this address", "I need a doctor", "Please help me")

_lock = threading.Lock()
_folder: Optional[Path] = None


class PhraseError(RuntimeError):
    """Said to the traveler as it is."""


def enable(folder: Path | str) -> None:
    global _folder
    _folder = Path(folder)


def disable() -> None:
    global _folder
    _folder = None


def key(said: str, code: str) -> str:
    """The same sentence for the same country has the same key, however it is spaced or capitalized."""
    return hashlib.sha1(f"{re.sub(r'[^a-z0-9]+', ' ', said.lower()).strip() or said}|{code.upper()}".encode()).hexdigest()[:12]


def _load(folder: Optional[Path] = None) -> dict[str, list[dict]]:
    folder = folder or _folder
    if folder is None or not (folder / "phrases.json").exists():
        return {"phrases": [], "trash": []}
    data = json.loads((folder / "phrases.json").read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not a phrasebook")
    return {part: [p for p in data.get(part) or [] if isinstance(p, dict) and p.get("id") and p.get("local")] for part in ("phrases", "trash")}


def _open() -> dict[str, list[dict]]:
    """For a change: a file that cannot be read is never written over."""
    if _folder is None:
        raise PhraseError("Phrases can't be kept right now.")
    try:
        return _load()
    except (OSError, ValueError) as exc:
        logger.warning("The phrasebook could not be read (%s)", type(exc).__name__)
        raise PhraseError("The phrasebook file can't be read, so nothing was changed.") from None


def _save(data: dict[str, list[dict]]) -> None:
    try:
        tmp = _folder / "phrases.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_folder / "phrases.json")
    except OSError as exc:
        logger.warning("The phrasebook could not be saved (%s)", type(exc).__name__)
        raise PhraseError("That couldn't be saved. Try again in a moment.") from None


def _sound(which: str, folder: Optional[Path] = None) -> Optional[Path]:
    folder = folder or _folder
    return folder / "phrases" / f"{which}.mp3" if folder is not None and re.fullmatch(r"[0-9a-f]{12}", which) else None


def book(folder: Optional[Path] = None) -> list[dict]:
    """All phrases, the newest first, each with "heard" (its sound is here); [] when there is nothing to read."""
    try:
        rows = _load(folder)["phrases"][::-1]
    except (OSError, ValueError) as exc:
        logger.warning("The phrasebook could not be read (%s)", type(exc).__name__)
        return []
    return [{**p, "heard": bool((f := _sound(p["id"], folder)) and f.is_file())} for p in rows]


def known(said: str, code: str) -> Optional[dict]:
    return next((p for p in book() if p["id"] == key(said, code)), None)


def add(rows: list[dict[str, Any]], country: str, code: str, language: str, lang: str, now: Optional[float] = None) -> list[dict]:
    """Keep phrases that were just written. One asked for again is replaced and moves to the top."""
    fresh = [{"id": key(r["said"], code), **{part: r[part] for part in ("said", "local", "sound", "tip")}, "country": country, "code": code.upper(),
              "language": language, "lang": lang, "at": now or time.time()} for r in rows]
    if not fresh:
        return []
    with _lock:
        data = _open()
        ids = {r["id"] for r in fresh}
        words = {p["id"]: p["local"] for p in data["phrases"]}
        kept = [p for p in data["phrases"] if p["id"] not in ids]
        if len(kept) + len(fresh) > MOST:
            raise PhraseError(f"The phrasebook is full ({MOST}). Take some phrases out first.")
        data["phrases"] = kept + fresh[::-1]
        data["trash"] = [p for p in data["trash"] if p["id"] not in ids]
        _save(data)
    for r in fresh:                                       # other words need another sound
        file = _sound(r["id"])
        if file and words.get(r["id"], r["local"]) != r["local"]:
            file.unlink(missing_ok=True)
    return fresh


def drop(which: str) -> dict:
    with _lock:
        data = _open()
        row = next((p for p in data["phrases"] if p["id"] == which), None)
        if row is None:
            raise PhraseError("That phrase isn't in the book any more.")
        data["phrases"].remove(row)
        data["trash"] = (data["trash"] + [row])[-TRASH:]
        _save(data)
    return row


def restore() -> dict:
    """Bring back the phrase taken out last."""
    with _lock:
        data = _open()
        if not data["trash"]:
            raise PhraseError("There is nothing to bring back.")
        row = data["trash"].pop()
        data["phrases"].append(row)
        _save(data)
    return row


def sound(which: str, folder: Optional[Path] = None) -> Optional[bytes]:
    file = _sound(which, folder)
    try:
        return file.read_bytes() if file and file.is_file() else None
    except OSError:
        return None


def keep_sound(which: str, mp3: bytes) -> None:
    file = _sound(which)
    if file is None or not mp3:
        return
    try:
        file.parent.mkdir(exist_ok=True)
        tmp = file.with_suffix(".tmp")
        tmp.write_bytes(mp3)
        tmp.replace(file)
    except OSError as exc:
        logger.warning("The sound of a phrase could not be kept (%s)", type(exc).__name__)


# - writing them -
def order(sentences: list[str], country: str) -> str:
    """What the model is asked. It answers in JSON, so the window can set each part by itself."""
    listed = "\n".join(f"{n}. {s}" for n, s in enumerate(sentences, 1))
    return (f"An American traveler needs to say these things to people in {country}. Put each one into the language most people speak "
            "there, the polite way one says it to a stranger, short and natural. Where a request is a situation, write what one would say.\n"
            f"{listed}\n"
            "Answer with JSON only: {\"language\": \"name of the language in English\", \"phrases\": [{\"n\": 1, \"local\": \"in the local "
            "script, nothing else\", \"sound\": \"how an American would read it aloud, syllables with hyphens, the stressed one in capitals\", "
            "\"tip\": \"one short sentence only if manners or an answer to expect matter, else empty\"}]}")


def read(raw: str, sentences: list[str]) -> tuple[str, list[dict]]:
    """The answer as rows; anything incomplete is left out."""
    try:
        data = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip()))
    except ValueError:
        return "", []
    if not isinstance(data, dict):
        return "", []
    rows = data.get("phrases")
    out = {}
    for row in rows if isinstance(rows, list) else []:
        try:
            n = int(row["n"]) - 1
            local = " ".join(str(row["local"]).split())[:300]
        except (KeyError, TypeError, ValueError):
            continue
        if local and 0 <= n < len(sentences):
            out.setdefault(n, {"said": sentences[n], "local": local, "sound": " ".join(str(row.get("sound") or "").split())[:300],
                               "tip": " ".join(str(row.get("tip") or "").split())[:240]})
    return " ".join(str(data.get("language") or "").split())[:40], [out[n] for n in sorted(out)]
