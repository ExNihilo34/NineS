"""Code-change proposals: NineS reads its own logs and drafts a fix for Owner to review.

NineS never edits its own code. It writes a Markdown proposal into proposals/ (what went
wrong, the evidence, a suggested diff, how to test) and says so in #nines. Owner reviews it,
typically by handing it to Claude Code. Secrets are scrubbed from everything the model sees.
"""
from __future__ import annotations

import logging
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from services.agent import TravelCompanionAgent

logger = logging.getLogger("nines.proposals")

LOG_TAIL_LINES = 600
MAX_TRACEBACKS = 6
MAX_EXCERPTS = 6
EXCERPT_RADIUS = 25
# Files the model must never see (keys live there) and files it may quote from.
NEVER_SHOW = {".env", ".env.example", "config.py"}
CODE_DIRS = ("services", "web", ".")

_SECRET_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]+"),                      # Anthropic keys
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),                      # Google keys
    re.compile(r"[A-Za-z0-9_\-]{23,28}\.[A-Za-z0-9_\-]{6,7}\.[A-Za-z0-9_\-]{25,}"),  # Discord tokens
    re.compile(r"(token|key|secret|password|authorization)(=|: ?)[^\s&\"']+", re.I),
    re.compile(r"(?<![0-9a-f])[0-9a-f]{32,}(?![0-9a-f])", re.I),  # long hex blobs
    re.compile(r"-?\d{1,3}\.\d{4,},\s*-?\d{1,3}\.\d{4,}"),          # precise coordinates
]


def redact(text: str) -> str:
    """Blank out anything that looks like a key, token or exact coordinate."""
    for pat in _SECRET_PATTERNS:
        text = pat.sub(lambda m: (m.group(1) + m.group(2) if m.lastindex and m.lastindex >= 2 else "") + "<redacted>", text)
    return text


class ProposalWriter:
    def __init__(self, agent: "TravelCompanionAgent", base_dir: Path) -> None:
        self.agent = agent
        self.base_dir = base_dir
        self.log_dir = base_dir / "logs"
        self.out_dir = base_dir / "proposals"

    # --- evidence ------------------------------------------------------------
    def _tail(self, name: str, lines: int) -> list[str]:
        path = self.log_dir / name
        try:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                return fh.readlines()[-lines:]
        except FileNotFoundError:
            return []
        except Exception:
            logger.debug("Couldn't read %s", path, exc_info=True)
            return []

    def collect_evidence(self) -> dict[str, Any]:
        """Warnings, errors and tracebacks from the recent log, plus what failed most often."""
        lines = self._tail("nines.log", LOG_TAIL_LINES)
        problems: list[str] = []
        tracebacks: list[str] = []
        current: list[str] | None = None
        for line in lines:
            is_log_line = re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", line) is not None
            if current is not None:
                if is_log_line:
                    tracebacks.append("".join(current))
                    current = None
                else:
                    current.append(line)
                    continue
            if line.startswith("Traceback (most recent call last)"):
                current = [line]
            elif is_log_line and ("[ERROR]" in line or "[WARNING]" in line):
                problems.append(line.rstrip())
        if current:
            tracebacks.append("".join(current))
        kinds = Counter(
            m.group(1) for tb in tracebacks
            for m in [re.search(r"^(\w+(?:\.\w+)*(?:Error|Exception|Timeout)\w*)", tb.strip().splitlines()[-1])]
            if m
        )
        service_err = self._tail("service.err.log", 60)
        return {
            "problems": [redact(p) for p in problems[-60:]],
            "tracebacks": [redact(tb) for tb in tracebacks[-MAX_TRACEBACKS:]],
            "exception_counts": dict(kinds.most_common(8)),
            "service_restarts": [redact(l.rstrip()) for l in service_err if l.strip()][-20:],
            "ai_last_error": self.agent.ai_last_error,
        }

    def has_recent_errors(self, hours: int = 7 * 24) -> bool:
        cutoff = time.time() - hours * 3600
        for line in self._tail("nines.log", LOG_TAIL_LINES):
            if "[ERROR]" not in line:
                continue
            try:
                ts = datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S").timestamp()
            except ValueError:
                continue
            if ts >= cutoff:
                return True
        return False

    def _code_excerpts(self, tracebacks: list[str]) -> list[str]:
        """The lines around each place our own code appears in a traceback."""
        seen: set[tuple[str, int]] = set()
        out: list[str] = []
        for tb in tracebacks:
            for m in re.finditer(r'File "([^"]+)", line (\d+)', tb):
                raw, lineno = m.group(1), int(m.group(2))
                try:
                    path = Path(raw).resolve()
                    rel = path.relative_to(self.base_dir)
                except (ValueError, OSError):
                    continue  # library code, not ours
                if rel.name in NEVER_SHOW or ".venv" in rel.parts or (rel.name, lineno) in seen:
                    continue
                seen.add((rel.name, lineno))
                try:
                    src = path.read_text(encoding="utf-8").splitlines()
                except Exception:
                    continue
                lo, hi = max(0, lineno - EXCERPT_RADIUS), min(len(src), lineno + EXCERPT_RADIUS)
                body = "\n".join(f"{n + 1:5d}  {src[n]}" for n in range(lo, hi))
                out.append(f"### {rel.as_posix()} around line {lineno}\n```python\n{body}\n```")
                if len(out) >= MAX_EXCERPTS:
                    return out
        return out

    def _file_map(self) -> str:
        rows: list[str] = []
        for d in CODE_DIRS:
            folder = self.base_dir / d
            for p in sorted(folder.glob("*.py")):
                if p.name in NEVER_SHOW:
                    continue
                try:
                    n = sum(1 for _ in p.open("r", encoding="utf-8", errors="replace"))
                except Exception:
                    continue
                rows.append(f"{p.relative_to(self.base_dir).as_posix()} ({n} lines)")
        return ", ".join(rows)

    # --- the proposal --------------------------------------------------------
    async def write(self, focus: str = "") -> tuple[Path, str] | None:
        """Draft one proposal file. Returns (path, one-paragraph summary) or None if the AI is off."""
        client = self.agent._client
        if client is None:
            return None
        ev = self.collect_evidence()
        excerpts = self._code_excerpts(ev["tracebacks"])
        feedback: list[str] = []
        try:
            uid = next(iter(self.agent.turns_since_reflection), None)
            if uid is not None:
                tele = await self.agent.storage.get_strategy_telemetry(uid)
                feedback = [
                    redact(str(f.get("message_excerpt", "")))[:200]
                    for f in tele["feedback"][-20:] if f.get("sentiment") == "negative"
                ]
        except Exception:
            logger.debug("Feedback for proposal skipped", exc_info=True)

        prompt = (
            "You are the maintenance engineer for NineS, a Python 3.12 Discord travel-companion bot "
            "(discord.py, FastAPI, aiosqlite, the Anthropic SDK) that runs as a Windows background "
            "service and restarts itself after crashes. Write a **code-change proposal** for its "
            "owner to review. You cannot run or edit code; propose, don't apply.\n\n"
            f"Focus requested: {focus or 'whatever the evidence says matters most'}\n\n"
            f"Project files: {self._file_map()}\n\n"
            "Recent warnings/errors (newest last):\n" + ("\n".join(ev['problems']) or "none") + "\n\n"
            "Tracebacks:\n" + ("\n---\n".join(ev['tracebacks']) or "none") + "\n\n"
            f"Exception counts: {ev['exception_counts']}\n"
            f"Service restarts log: " + ("\n".join(ev['service_restarts']) or "none") + "\n"
            f"Last AI error type: {ev['ai_last_error'] or 'none'}\n"
            f"Recent 👎 reactions (what the user disliked): {feedback or 'none'}\n\n"
            + ("Code around the failures:\n" + "\n\n".join(excerpts) + "\n\n" if excerpts else "")
            + "Write Markdown with exactly these sections: `## Summary` (2-3 sentences, plain English, "
            "what's wrong and what you propose), `## Evidence` (quote the specific log lines), "
            "`## Proposed change` (per file: a unified-diff style block of the smallest safe change, "
            "or precise prose if the fix is unclear), `## Risk` (what could break, how to roll back: "
            "the owner keeps backups in _backup_before_claude/), `## How to test` (concrete steps; "
            "the project's checks are `python -m pyflakes <files>` and `python debug_session.py`). "
            "If the evidence shows no real problem, say so in Summary and propose nothing. Never "
            "mention or request secrets, tokens or .env contents."
        )
        text = (await client.generate(prompt, long_form=True, effort="high")).strip()
        if not text:
            return None
        self.out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
        slug = re.sub(r"[^a-z0-9]+", "-", (focus or "auto").lower()).strip("-")[:40] or "auto"
        path = self.out_dir / f"{stamp}-{slug}.md"
        path.write_text(
            f"# NineS code-change proposal — {datetime.now():%Y-%m-%d %H:%M}\n\n"
            f"_Drafted by NineS ({client.long_model}) from its own logs. Not applied. Review before use._\n\n"
            + redact(text) + "\n",
            encoding="utf-8",
        )
        summary = self._summary_of(text)
        logger.info("Wrote code-change proposal %s", path.name)
        return path, summary

    @staticmethod
    def _summary_of(markdown: str) -> str:
        m = re.search(r"##\s*Summary\s*\n(.+?)(?=\n##|\Z)", markdown, re.S | re.I)
        summary = (m.group(1) if m else markdown).strip()
        return summary[:700] + ("…" if len(summary) > 700 else "")
