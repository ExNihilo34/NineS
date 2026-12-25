"""What a trip costs (4.9.0). One line, "12.50 lunch", is enough: amount, currency, kind and day are read from it on this PC, without a language
model. The dollars are fixed with the rate of the day it was written down, so an old trip never changes its price. Lives in the trip
(`spent`, `budget`). Standard library only: the window reads it while NineS is off."""
from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import date, timedelta
from typing import Any, Optional

KINDS = {"food": "Food and drink", "stay": "Stay", "moving": "Getting around", "fun": "Sights and fun", "shop": "Shopping", "other": "Other"}
WORDS = {
    "food": "lunch dinner breakfast brunch coffee cafe café espresso beer wine bar snack ramen pizza tapas restaurant groceries supermarket water bakery pastry "
            "pastel pasteis ice gelato drink drinks tea food meal sushi burger kebab market tip",
    "stay": "hotel hostel airbnb room stay night nights apartment ryokan guesthouse camping bnb",
    "moving": "taxi uber bolt lyft cab metro subway bus tram train ferry flight plane fuel gas petrol parking toll rental car bike scooter ticket transit funicular tuk",
    "fun": "museum tour concert show entry entrance castle temple park cinema club theater theatre spa massage class zoo aquarium gallery fado",
    "shop": "souvenir souvenirs gift gifts shirt shoes book clothes shopping pharmacy sim postcard postcards sunscreen",
}
_KIND = {word: kind for kind, words in WORDS.items() for word in words.split()}
SIGNS = {"€": "EUR", "£": "GBP", "¥": "JPY", "₩": "KRW", "₹": "INR", "₫": "VND", "฿": "THB", "₺": "TRY", "₪": "ILS", "₱": "PHP", "zł": "PLN", "Kč": "CZK", "R$": "BRL"}
DOLLARS = {"USD", "CAD", "AUD", "NZD", "SGD", "HKD", "TWD", "MXN", "ARS", "CLP", "COP", "BBD", "BSD", "BZD", "BMD", "FJD", "JMD", "NAD", "TTD", "XCD"}
CODES = DOLLARS | set(SIGNS.values()) | set("CNY CHF SEK NOK DKK ISK HUF RON BGN RSD ALL MKD BAM GEL AMD AZN KZT UZS AED SAR QAR OMR BHD KWD JOD EGP MAD TND DZD ZAR KES TZS UGX RWF "
                                            "ETB GHS NGN XOF XAF MUR SCR MGA BWP MZN ZMW LKR NPR PKR BDT MMK LAK KHR MYR IDR BND MOP MNT PEN BOB UYU PYG CRC GTQ HNL NIO PAB DOP CUP XPF UAH MDL".split())
# Money by its name, right after the amount: the first code is meant, unless the traveler is where one of the others is the money.
NAMES = {"euro": "EUR", "yen": "JPY", "dollar": "USD " + " ".join(sorted(DOLLARS - {"USD"})), "buck": "USD CAD AUD NZD", "pound": "GBP EGP", "quid": "GBP", "won": "KRW", "baht": "THB", "dong": "VND",
         "lira": "TRY", "zloty": "PLN", "peso": "MXN PHP ARS CLP COP UYU DOP CUP", "rupee": "INR LKR NPR PKR", "franc": "CHF XOF XAF XPF", "dirham": "AED MAD", "real": "BRL", "reais": "BRL",
         "yuan": "CNY", "rand": "ZAR", "ringgit": "MYR", "shekel": "ILS", "forint": "HUF"}
MOST = 1000
LARGEST = 1e10
_AMOUNT = re.compile(r"(?<![\w.,])\d[\d.,' \u00a0\u202f]*(?<=\d)")


class SpendError(RuntimeError):
    """Said to the traveler as it is."""


def number(text: Any) -> Optional[float]:
    """"1,200", "1.200,50", "12,5" and "1 200" as people write them. Three digits after a single mark are thousands."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return float(text) if 0 < text < LARGEST else None
    raw = re.sub(r"[ '\u00a0\u202f]", "", str(text or ""))
    if not re.fullmatch(r"\d[\d.,]*", raw):
        return None
    marks = [c for c in raw if c in ".,"]
    if len(set(marks)) == 2:
        last = marks[-1]
        raw = raw.replace("," if last == "." else ".", "").replace(last, ".") if marks.count(last) == 1 else ""
    elif len(marks) > 1:
        raw = re.sub("[.,]", "", raw)
    elif marks:
        head, tail = re.split("[.,]", raw)
        raw = head + tail if len(tail) == 3 and head != "0" else f"{head}.{tail}"
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if 0 < value < LARGEST else None


def read(text: str, local: str = "USD") -> dict:
    """{"amount", "currency", "what", "kind"} from one line. `local`: the currency there, meant when none is written."""
    line = " ".join(str(text or "").split())[:200]
    hits = list(_AMOUNT.finditer(line))
    hit = next((h for h in hits if _sign(line, h, local)), hits[0] if hits else None)
    amount = number(hit.group()) if hit else None
    if amount is None:
        raise SpendError("Write what it cost, like: 12.50 lunch")
    code, start, end = _sign(line, hit, local) or (local, hit.start(), hit.end())
    what = " ".join((line[:start] + " " + line[end:]).split()).strip(" ,;:-")
    return {"amount": amount, "currency": code, "what": what[:1].upper() + what[1:120], "kind": guess(what)}


def _sign(line: str, hit: re.Match, local: str) -> Optional[tuple[str, int, int]]:
    """The currency written right before or after an amount, and where the two begin and end."""
    before, after = line[:hit.start()], line[hit.end():]
    for sign in sorted([*SIGNS, "$"], key=len, reverse=True):
        code = SIGNS.get(sign) or (local if local in DOLLARS else "USD")
        if sign == "¥" and local == "CNY":
            code = "CNY"
        if before.rstrip().endswith(sign):
            return code, len(before.rstrip()) - len(sign), hit.end()
        if after.lstrip().startswith(sign):
            return code, hit.start(), len(line) - len(after.lstrip()) + len(sign)
    left, right = re.search(r"(?:^|\s)([A-Za-z]{3})\s?$", before), re.match(r"\s?([A-Za-z]{3})(?!\w)", after)
    if right and _code(right[1], local):
        return right[1].upper(), hit.start(), hit.end() + right.end()
    name = re.match(r"\s?([A-Za-z]{3,8}?)s?(?!\w)(?!\s+of\b)", after)       # "2 pounds of cherries" is a weight
    if name and name[1].lower() in NAMES:
        codes = NAMES[name[1].lower()].split()
        return local if local in codes else codes[0], hit.start(), hit.end() + name.end()
    if left and _code(left[1], local):
        return left[1].upper(), left.start(1), hit.end()
    return None


def _code(word: str, local: str) -> bool:
    return word in CODES or word.upper() in (local, "USD", "EUR", "GBP")      # "all 12" is not Albanian money


def guess(what: str) -> str:
    return next((_KIND[w] for w in re.findall(r"\w+", (what or "").lower()) if w in _KIND), "other")


def clean(rows: Any) -> list[dict]:
    """What is kept on disk, whatever was in the file."""
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or number(r.get("amount")) is None or not r.get("id"):
            continue
        usd = r.get("usd")
        out.append({"id": str(r["id"])[:12], "date": _day(r.get("date")), "amount": float(r["amount"]), "currency": str(r.get("currency") or "USD")[:3].upper(),
                    "usd": round(float(usd), 2) if isinstance(usd, (int, float)) and not isinstance(usd, bool) and 0 <= usd < LARGEST else None,
                    "what": str(r.get("what") or "")[:120], "kind": r.get("kind") if r.get("kind") in KINDS else "other"})
    return sorted(out, key=lambda r: r["date"])[-MOST:]


def _day(text: Any) -> str:
    try:
        return date.fromisoformat(str(text or "")[:10]).isoformat()
    except ValueError:
        return ""


def save(rows: list[dict], raw: dict, rate: Optional[float], today: str) -> tuple[list[dict], dict]:
    """Add one, or change the one with the same id. `rate`: units of its currency for a dollar, None when nobody knows."""
    amount = number(raw.get("amount"))
    if amount is None:
        raise SpendError("That is not an amount I can read.")
    code = str(raw.get("currency") or "").upper()
    if not re.fullmatch("[A-Z]{3}", code):
        raise SpendError("The currency is three letters, like EUR.")
    old = next((r for r in rows if r["id"] == raw.get("id")), None)
    if old is None and len(rows) >= MOST:
        raise SpendError(f"A trip keeps up to {MOST} costs.")
    if old and (old["amount"], old["currency"]) == (amount, code) and old["usd"] is not None:
        usd = old["usd"]                                   # only the words changed: the price stays what it was
    elif old is None and raw.get("back") and isinstance(raw.get("usd"), (int, float)):
        usd = round(float(raw["usd"]), 2)                  # taken out by mistake: back at its old price
    else:
        usd = round(amount / rate, 2) if rate else None
    row = {"id": old["id"] if old else uuid.uuid4().hex[:8], "date": _day(raw.get("date")) or today, "amount": amount, "currency": code, "usd": usd,
           "what": " ".join(str(raw.get("what") or "").split())[:120], "kind": raw.get("kind") if raw.get("kind") in KINDS else guess(str(raw.get("what") or ""))}
    return clean([r for r in rows if r is not old] + [row]), row


def drop(rows: list[dict], key: str) -> list[dict]:
    rest = [r for r in rows if r["id"] != key]
    if len(rest) == len(rows):
        raise SpendError("That one is not on the list any more.")
    return rest


def limit(value: Any) -> float:
    """A budget in dollars; 0 is none."""
    if value in (None, "", 0, "0"):
        return 0.0
    found = number(str(value).replace("$", "").strip())
    if found is None:
        raise SpendError("Write the budget as a number of dollars, like 900.")
    return round(found, 2)


def summary(rows: list[dict], budget: float, first: Optional[date], last: Optional[date], today: date) -> dict:
    """The whole trip in a few numbers. Days are the trip's own; what was paid before it counts in the total, not in the days."""
    known = [r for r in rows if r["usd"] is not None]
    total = round(sum(r["usd"] for r in known), 2)
    kinds = [{"kind": k, "name": n, "usd": round(sum(r["usd"] for r in known if r["kind"] == k), 2)} for k, n in KINDS.items()]
    out = {"total": total, "budget": budget, "left": round(budget - total, 2) if budget else None, "unknown": len(rows) - len(known), "daily": None, "each": None,
           "days_left": None, "today": round(sum(r["usd"] for r in known if r["date"] == today.isoformat()), 2),
           "kinds": sorted((k for k in kinds if k["usd"] > 0), key=lambda k: -k["usd"])}
    if first and today >= first:
        end = min(today, last or today)
        inside = sum(r["usd"] for r in known if first.isoformat() <= r["date"] <= end.isoformat())
        out["daily"] = round(inside / ((end - first).days + 1), 2)
    if budget and first and last and today <= last:
        start = max(today, first)
        ahead = (last - start).days + 1
        # What today already cost does not shrink today's share: the days left share what was left this morning.
        out["days_left"], out["each"] = ahead, round((budget - total + (out["today"] if start == today else 0)) / ahead, 2)
    return out


def shown(rows: list[dict], budget: float, first: Optional[date], last: Optional[date], today: date) -> dict:
    return {"rows": rows[::-1], "kinds_all": KINDS, **summary(rows, budget, first, last, today)}


def for_prompt(rows: list[dict], budget: float) -> str:
    """One line for the chat: the sums, not the list."""
    if not rows and not budget:
        return ""
    s = summary(rows, budget, None, None, date.today() + timedelta(days=1))
    parts = ", ".join(f"{k['name'].lower()} ${k['usd']:,.0f}" for k in s["kinds"])
    return f"Spent on this trip so far: ${s['total']:,.0f}" + (f" of a budget of ${budget:,.0f}" if budget else "") + (f" ({parts})" if parts else "")


def table(rows: list[dict]) -> str:
    """The list for a spreadsheet. A text that a spreadsheet would run as a formula gets a quote in front."""
    out = io.StringIO()
    sheet = csv.writer(out, lineterminator="\n")
    sheet.writerow(["Date", "What", "Kind", "Amount", "Currency", "US dollars"])
    for r in rows:
        what = "'" + r["what"] if r["what"][:1] in ("=", "+", "-", "@", "\t") else r["what"]
        sheet.writerow([r["date"], what, KINDS[r["kind"]], f"{r['amount']:.2f}", r["currency"], "" if r["usd"] is None else f"{r['usd']:.2f}"])
    return out.getvalue()
