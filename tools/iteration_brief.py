"""NineS 2.5.0: the numbers to read before planning the next version.

    python tools/iteration_brief.py <home folder> [--days 7] [--json]

Reads only: `data/metrics.json` (NineS's own counters) and `logs/nines.log*` (warnings and errors, grouped
by where they came from). It prints no message text, no place and no position, and it changes nothing.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services import metrics  # noqa: E402

LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ \[(WARNING|ERROR|CRITICAL)\] ([\w.]+): (.*)$")
_NUMBERS = re.compile(r"\d+")


def shape(message: str) -> str:
    """A log message with its numbers blanked and cut short, so repeats group together."""
    return _NUMBERS.sub("#", message)[:70].strip()


def log_problems(log_dir: Path, days: int) -> dict:
    since = datetime.now() - timedelta(days=days)
    by_kind: Counter = Counter()
    levels: Counter = Counter()
    for path in sorted(log_dir.glob("nines.log*")):
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    m = LINE.match(line)
                    if not m:
                        continue
                    try:
                        when = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                    except ValueError:
                        continue
                    if when < since:
                        continue
                    levels[m.group(2)] += 1
                    by_kind[(m.group(2), m.group(3), shape(m.group(4)))] += 1
        except OSError:
            continue
    return {"levels": dict(levels),
            "top": [{"level": k[0], "where": k[1], "what": k[2], "count": n} for k, n in by_kind.most_common(12)]}


def build(home: Path, days: int) -> dict:
    current = ""
    try:
        current = (home / "CURRENT").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    numbers = metrics.summary(days, source=metrics.read_file(home / "data" / "metrics.json"))
    return {"made": metrics.stamp(), "days": days, "running": current, "numbers": numbers,
            "log": log_problems(home / "logs", days)}


def render(brief: dict) -> str:
    out = [f"NineS iteration brief, last {brief['days']} days (made {brief['made']})",
           f"Running: {brief['running'] or 'unknown'}", "", "What happened"]
    out += ["  " + line.replace("**", "").replace("`", "") for line in metrics.lines(brief["numbers"])]
    log = brief["log"]
    out += ["", "Warnings and errors in the log: " + (", ".join(f"{n} {k.lower()}" for k, n in sorted(log["levels"].items())) or "none")]
    for row in log["top"]:
        out.append(f"  {row['count']:>4} x [{row['level']}] {row['where']}: {row['what']}")
    out += ["", "Ideas this points to"]
    n = brief["numbers"]
    ideas = []
    if n["failed_total"]:
        ideas.append("Commands failed: " + ", ".join(f"/{k} ({v})" for k, v in n["failed"].items()) + ". Fix these first.")
    if n.get("chat_typical_s") and n["chat_typical_s"] > 8:
        ideas.append(f"Answers typically take {n['chat_typical_s']} s. Look for a slow step before the model call.")
    if n["weather_failures"] > 10:
        ideas.append(f"{n['weather_failures']} weather lookups failed. Consider a second weather source.")
    if n["restarts"] > 7:
        ideas.append(f"{n['restarts']} starts in {brief['days']} days. Read logs/service.err.log for why it exits.")
    if n["days_with_numbers"] and not n["pings_total"]:
        ideas.append("No location points arrived. Check the phone app and the public link.")
    unused = n["days_with_numbers"] >= 5 and not n["commands_total"] and not n["chats"]
    if unused:
        ideas.append("Nobody used NineS this week. Favour upgrades that make it worth opening over new commands.")
    out += ["  - " + i for i in ideas] or ["  - Nothing stands out. Pick the next upgrade from ITERATION_LOG.md."]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The numbers to read before planning the next NineS version.")
    parser.add_argument("home", type=Path)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.home.is_dir():
        print(f"Not a folder: {args.home}")
        return 2
    brief = build(args.home, max(1, min(35, args.days)))
    text = json.dumps(brief, indent=1) if args.json else render(brief)
    sys.stdout.buffer.write((text + "\n").encode("utf-8", "replace"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
