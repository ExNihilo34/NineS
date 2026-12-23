"""2.11.0: Oracle, the owner's own AI app on another computer at home, as the model NineS writes with.

Oracle runs a llama.cpp model server on that computer. It listens only on that computer itself
(127.0.0.1), so NineS reaches it through an SSH tunnel it opens and watches by itself:

    this PC 127.0.0.1:<ORACLE_LOCAL_PORT>  --ssh-->  Oracle computer 127.0.0.1:<ORACLE_REMOTE_PORT>

The server's own key is read over the same SSH link when NineS starts and is kept in memory only.
Settings (all in .env; Oracle is off while ORACLE_SSH is blank):

    LLM_PROVIDER=oracle
    ORACLE_SSH=user@192.168.1.20         the SSH login of the computer running Oracle (key login, no password)
    ORACLE_MODEL=                         a model to ask for when none is loaded (blank: the first Gemma)
    ORACLE_FALLBACK=claude                answer with Claude/Gemini while Oracle can't be reached (or "off")

Rules NineS keeps with Oracle:
- It writes with the model Oracle already has loaded, so it never throws out the model the owner is
  using in Oracle's own chat. Only when nothing is loaded does it ask for ORACLE_MODEL.
- Oracle's models have a 16K-token window; the oldest conversation turns are left out to fit.
- Oracle has no web search of its own here, so NineS looks the question up (services/websearch.py)
  and hands the results to Oracle with the question.
- Oracle costs nothing per word: its calls are counted at $0 in the fleet chat budget ("oracle/" prefix).
"""
from __future__ import annotations

import asyncio
import json
import base64
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Optional

import httpx

from services.llm import LIVE_TEXT, LLMBackend, Message, _note_usage

logger = logging.getLogger("nines.oracle")

PRICE_PREFIX = "oracle/"          # usage is noted as "oracle/<model id>"; fleet_gate prices it at $0
DEFAULT_REMOTE_PORT = 18080
DEFAULT_LOCAL_PORT = 18090
KEY_PATH = "$HOME/Library/Application Support/Oracle/internal.key"
DEFAULT_CONTEXT = 16384
CHARS_PER_TOKEN = 3.3             # a cautious guess (real text runs ~4); too low only drops a turn early
RETRY_AFTER_FAIL_S = 60           # after a failed connect, go straight to the fallback for a minute


class OracleUnavailable(RuntimeError):
    """Oracle could not be reached or did not answer. The message is plain words for logs and /health."""


def _ssh_exe() -> str:
    """Windows' own OpenSSH first (it shares ~/.ssh with every other ssh on the PC), then PATH."""
    if sys.platform == "win32":
        native = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "OpenSSH", "ssh.exe")
        if os.path.exists(native):
            return native
    return shutil.which("ssh") or "ssh"


def _no_window() -> dict[str, Any]:
    # NineS runs hidden; a console flashing up for every SSH call would be a visible glitch.
    if sys.platform == "win32":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


class OracleLink:
    """The SSH link to the Oracle computer: commands, the tunnel to its model server, and its key."""

    def __init__(self, ssh_target: str, remote_port: int = DEFAULT_REMOTE_PORT,
                 local_port: int = DEFAULT_LOCAL_PORT, connect_timeout: int = 8) -> None:
        self.target = ssh_target.strip()
        self.remote_port = int(remote_port or DEFAULT_REMOTE_PORT)
        self.local_port = int(local_port or DEFAULT_LOCAL_PORT)
        self.connect_timeout = int(connect_timeout)
        self._tunnel: Optional[subprocess.Popen] = None
        self._borrowed = False            # a tunnel left open by an earlier NineS run is still forwarding
        self._key: str = ""
        self._lock = asyncio.Lock()
        self._failed_at = 0.0
        self.last_error = ""

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.local_port}"

    def _ssh(self, *extra: str) -> list[str]:
        return [_ssh_exe(), "-o", "BatchMode=yes", "-o", f"ConnectTimeout={self.connect_timeout}",
                "-o", "ServerAliveInterval=20", "-o", "ServerAliveCountMax=3", *extra, self.target]

    async def run(self, remote_command: str, timeout: float = 30.0) -> bytes:
        """Run one command on the Oracle computer and return what it printed (stdout)."""
        proc = await asyncio.create_subprocess_exec(
            *self._ssh(), remote_command, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, **_no_window())
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            raise OracleUnavailable("the Oracle computer took too long to answer over SSH")
        if proc.returncode != 0:
            why = (err or b"").decode("utf-8", "replace").strip().splitlines()
            raise OracleUnavailable(f"SSH to the Oracle computer failed ({why[-1][:160] if why else proc.returncode})")
        return out or b""

    def _tunnel_alive(self) -> bool:
        return self._borrowed or (self._tunnel is not None and self._tunnel.poll() is None)

    async def _port_answers(self) -> bool:
        try:
            _r, w = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", self.local_port), 1.0)
            w.close()
            return True
        except (OSError, asyncio.TimeoutError):
            return False

    async def _open_tunnel(self) -> None:
        if self._tunnel_alive():
            return
        if await self._port_answers():
            # NineS restarted and its old ssh is still forwarding: use it (a wrong listener fails the call).
            self._borrowed = True
            return
        cmd = self._ssh("-N", "-o", "ExitOnForwardFailure=yes",
                        "-L", f"127.0.0.1:{self.local_port}:127.0.0.1:{self.remote_port}")
        self._tunnel = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, **_no_window())
        # Wait until the forwarded port answers (or ssh gives up).
        deadline = time.monotonic() + self.connect_timeout + 4
        while time.monotonic() < deadline:
            if self._tunnel.poll() is not None:
                raise OracleUnavailable("the SSH tunnel to Oracle closed right away (is the Oracle computer on?)")
            if await self._port_answers():
                return
            await asyncio.sleep(0.3)
        raise OracleUnavailable("the SSH tunnel to Oracle did not open in time")

    async def ensure(self) -> None:
        """Tunnel up and key known. Raises OracleUnavailable (fast, for a minute after a failure)."""
        if self._tunnel_alive() and self._key:
            return
        if time.monotonic() - self._failed_at < RETRY_AFTER_FAIL_S:
            raise OracleUnavailable(self.last_error or "Oracle was unreachable a moment ago")
        async with self._lock:
            if self._tunnel_alive() and self._key:
                return
            try:
                if not self._key:
                    self._key = (await self.run(f'cat "{KEY_PATH}"', timeout=self.connect_timeout + 10)
                                 ).decode("utf-8", "replace").strip()
                    if not self._key:
                        raise OracleUnavailable("Oracle's server key is empty (is Oracle installed there?)")
                await self._open_tunnel()
            except OracleUnavailable as exc:
                self._failed_at = time.monotonic()
                self.last_error = str(exc)
                raise

    async def api(self, method: str, path: str, payload: Optional[dict] = None, timeout: float = 120.0) -> dict:
        """One call to Oracle's model server through the tunnel; reopens a dropped tunnel once."""
        for attempt in (1, 2):
            await self.ensure()
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=6.0)) as http:
                    resp = await http.request(method, self.base_url + path, json=payload,
                                              headers={"Authorization": f"Bearer {self._key}"})
            except (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError) as exc:
                self.close()
                if attempt == 2:
                    self._failed_at = time.monotonic()
                    self.last_error = f"Oracle's model server did not answer ({type(exc).__name__})"
                    raise OracleUnavailable(self.last_error)
                continue
            except httpx.TimeoutException:
                raise OracleUnavailable("Oracle took too long to write an answer")
            if resp.status_code == 401:
                self._key = ""          # Oracle made a new key (reinstalled?): read it again next time
                raise OracleUnavailable("Oracle refused NineS's key (it will read the new one next time)")
            if resp.status_code >= 400:
                raise OracleUnavailable(f"Oracle answered HTTP {resp.status_code}: {resp.text[:200]}")
            self.last_error = ""
            return resp.json()
        raise OracleUnavailable("unreachable")  # pragma: no cover

    async def stream(self, path: str, payload: dict, timeout: float) -> Any:
        """A call whose answer comes in pieces (server-sent events). A drop before the first piece is tried once more."""
        for attempt in (1, 2):
            await self.ensure()
            begun = False
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=6.0)) as http:
                    async with http.stream("POST", self.base_url + path, json=payload,
                                           headers={"Authorization": f"Bearer {self._key}"}) as resp:
                        if resp.status_code == 401:
                            self._key = ""
                            raise OracleUnavailable("Oracle refused NineS's key (it will read the new one next time)")
                        if resp.status_code >= 400:
                            body = (await resp.aread()).decode("utf-8", "replace")
                            raise OracleUnavailable(f"Oracle answered HTTP {resp.status_code}: {body[:200]}")
                        async for line in resp.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                break
                            begun = True
                            try:
                                yield json.loads(data)
                            except ValueError:
                                continue
                self.last_error = ""
                return
            except (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError) as exc:
                self.close()
                if attempt == 2 or begun:
                    self._failed_at = time.monotonic()
                    self.last_error = f"Oracle's model server did not answer ({type(exc).__name__})"
                    raise OracleUnavailable(self.last_error)
            except httpx.TimeoutException:
                raise OracleUnavailable("Oracle took too long to write an answer")

    def close(self) -> None:
        if self._tunnel is not None and self._tunnel.poll() is None:
            self._tunnel.terminate()
        self._tunnel = None
        self._borrowed = False


# --- turning NineS's conversation into Oracle's (OpenAI-style) messages ------------------------------

def _estimate_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 4


def _block_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content if b.get("type") == "text")


def to_openai_messages(messages: list[Message], system: Optional[str], can_see: bool) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}] if system else []
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            out.append({"role": m["role"], "content": content})
            continue
        parts: list[dict] = []
        unseen = 0
        for b in content:
            if b.get("type") == "text":
                parts.append({"type": "text", "text": b["text"]})
            elif b.get("type") == "image":
                if can_see:
                    src = b["source"]
                    parts.append({"type": "image_url",
                                  "image_url": {"url": f"data:{src['media_type']};base64,{src['data']}"}})
                else:
                    unseen += 1
        if unseen:
            parts.append({"type": "text", "text": f"\n\n(Note: {unseen} photo(s) came with this, but the model "
                                                   "Oracle has loaded right now can't look at photos. Say so.)"})
        if all(p["type"] == "text" for p in parts):
            out.append({"role": m["role"], "content": "".join(p["text"] for p in parts)})
        else:
            out.append({"role": m["role"], "content": parts})
    return out


def fit_to_window(msgs: list[dict], budget_tokens: int) -> list[dict]:
    """Drop the oldest conversation turns (never the system prompt or the newest turn) until the
    request fits; if the newest turn alone is too long, cut the middle of its text."""
    def size(m: dict) -> int:
        c = m["content"]
        if isinstance(c, str):
            return _estimate_tokens(c)
        return sum(_estimate_tokens(p.get("text", "")) if p["type"] == "text" else 800 for p in c)

    head = [m for m in msgs[:1] if m["role"] == "system"]
    body = msgs[len(head):]
    while len(body) > 1 and sum(map(size, head + body)) > budget_tokens:
        body = body[2:] if len(body) > 2 and body[0]["role"] == "user" else body[1:]
        while len(body) > 1 and body[0]["role"] != "user":
            body = body[1:]
    msgs = head + body
    over = sum(map(size, msgs)) - budget_tokens
    if over > 0 and isinstance(msgs[-1]["content"], str):
        text = msgs[-1]["content"]
        keep = max(400, len(text) - int(over * CHARS_PER_TOKEN) - 200)
        msgs[-1] = {**msgs[-1], "content": text[: keep // 2] + "\n…(shortened to fit)…\n" + text[-keep // 2:]}
    return msgs


_THINK = re.compile(r"<think>.*?</think>\s*", re.S)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def clean_answer(text: str, json_mode: bool) -> str:
    text = _THINK.sub("", text or "").strip()
    if json_mode:
        text = _FENCE.sub("", text).strip()
    return text


class OracleBackend(LLMBackend):
    name = "Oracle"

    def __init__(self, link: OracleLink, preferred_model: str = "", fallback: Optional[LLMBackend] = None,
                 searcher: Any = None) -> None:
        self.link = link
        self.preferred_model = preferred_model.strip()
        self.fallback = fallback
        self.model = self.long_model = PRICE_PREFIX + (self.preferred_model or "auto")
        self._searcher = searcher
        self.usage: dict[str, int] = {"requests": 0, "input_tokens": 0, "output_tokens": 0,
                                      "cache_read_tokens": 0, "cache_write_tokens": 0}
        self.answered = 0
        self.fallbacks = 0
        self.last_ok_at = 0.0
        self.last_model = ""
        self.last_error = ""
        self._models_cache: tuple[float, list[dict]] = (0.0, [])

    # --- what /health and the status page say -------------------------------------------------
    def status_line(self) -> str:
        if self.last_ok_at and (not self.last_error or self.answered):
            ago = int((time.time() - self.last_ok_at) / 60)
            when = "just now" if ago < 1 else (f"{ago} min ago" if ago < 120 else f"{ago // 60} h ago")
            line = f"🔮 Oracle: writing with **{self.last_model.split('/')[-1]}** (last answer {when})"
        elif self.last_error:
            line = f"🔮 Oracle: not reachable ({self.last_error})"
        else:
            line = "🔮 Oracle: set up, no answer written yet"
        if self.fallbacks:
            fb = self.fallback.name if self.fallback else "nothing"
            line += f" · {self.fallbacks} answer(s) came from {fb} while Oracle was away"
        return line

    async def models(self) -> list[dict]:
        at, cached = self._models_cache
        if cached and time.monotonic() - at < 30:
            return cached
        data = (await self.link.api("GET", "/v1/models", timeout=20)).get("data", [])
        self._models_cache = (time.monotonic(), data)
        return data

    async def pick_model(self) -> tuple[str, list[str], int]:
        """(model id, input kinds, context tokens): the loaded model, else ORACLE_MODEL, else a Gemma."""
        data = await self.models()
        if not data:
            raise OracleUnavailable("Oracle offers no models")

        def info(m: dict) -> tuple[str, list[str], int]:
            arch = m.get("architecture") or {}
            return m["id"], list(arch.get("input_modalities") or ["text"]), int(m.get("context_length") or DEFAULT_CONTEXT)

        loaded = [m for m in data if (m.get("status") or {}).get("value") == "loaded"]
        if loaded:
            return info(loaded[0])
        for want in (self.preferred_model, "gemma"):
            for m in data:
                if want and want.lower() in m["id"].lower():
                    return info(m)
        return info(data[0])

    async def chat(self, messages: list[Message], *, system: Optional[str] = None, web_search: bool = False,
                   json_mode: bool = False, max_tokens: int = 2048, long_form: bool = False,
                   search_location: Optional[dict[str, str]] = None, max_searches: int = 3,
                   effort: Optional[str] = None) -> str:
        try:
            text = await self._oracle_chat(messages, system, web_search, json_mode, max_tokens, long_form,
                                           search_location)
            self.last_error = ""
            return text
        except OracleUnavailable as exc:
            self.last_error = str(exc)
            if self.fallback is None:
                raise
            self.fallbacks += 1
            logger.warning("Oracle unavailable (%s); this answer comes from %s instead", exc, self.fallback.name)
            return await self.fallback.chat(
                messages, system=system, web_search=web_search, json_mode=json_mode, max_tokens=max_tokens,
                long_form=long_form, search_location=search_location, max_searches=max_searches, effort=effort)

    async def _oracle_chat(self, messages: list[Message], system: Optional[str], web_search: bool,
                           json_mode: bool, max_tokens: int, long_form: bool,
                           search_location: Optional[dict[str, str]]) -> str:
        model, kinds, ctx = await self.pick_model()
        sources: list[dict] = []
        if web_search and messages:
            sources = await self._search(_block_text(messages[-1]["content"]), search_location)
        msgs = to_openai_messages(messages, system, can_see="image" in kinds)
        if sources:
            found = "\n".join(f"[{i}] {s['title']} ({s['url']}): {s['snippet']}" for i, s in enumerate(sources, 1))
            note = ("\n\n=== WEB RESULTS (looked up just now; use them for anything current, never invent "
                    "beyond them) ===\n" + found)
            last = msgs[-1]
            if isinstance(last["content"], str):
                msgs[-1] = {**last, "content": last["content"] + note}
            else:
                msgs[-1] = {**last, "content": last["content"] + [{"type": "text", "text": note}]}
        if json_mode:
            tail = "\n\nRespond with the JSON object only: no prose, no code fences."
            last = msgs[-1]
            msgs[-1] = {**last, "content": (last["content"] + tail) if isinstance(last["content"], str)
                        else last["content"] + [{"type": "text", "text": tail}]}
        out_tokens = min(max(int(max_tokens or 0), 1500), 4096 if long_form else 2500, ctx // 3)
        msgs = fit_to_window(msgs, ctx - out_tokens - 256)
        payload: dict[str, Any] = {
            "model": model, "messages": msgs, "max_tokens": out_tokens, "temperature": 0.2 if json_mode else 0.6,
            # Gemma and Qwen think out loud by default and can spend the whole answer on it.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        wait = 300 if long_form else 180
        sink = None if json_mode else LIVE_TEXT.get()
        if sink is not None and hasattr(self.link, "stream"):
            resp = await self._streamed(payload, wait, sink)
        else:
            resp = await self.link.api("POST", "/v1/chat/completions", payload, timeout=wait)
        choice = (resp.get("choices") or [{}])[0]
        text = clean_answer((choice.get("message") or {}).get("content") or "", json_mode)
        u = resp.get("usage") or {}
        self.usage["requests"] += 1
        self.usage["input_tokens"] += int(u.get("prompt_tokens") or 0)
        self.usage["output_tokens"] += int(u.get("completion_tokens") or 0)
        _note_usage(PRICE_PREFIX + model, u.get("prompt_tokens"), u.get("completion_tokens"))
        if not text:
            raise OracleUnavailable(f"Oracle ({model.split('/')[-1]}) came back empty")
        self.answered += 1
        self.last_ok_at = time.time()
        self.last_model = model
        self.model = self.long_model = PRICE_PREFIX + model
        if choice.get("finish_reason") == "length" and not json_mode:
            text += "\n\n*(I ran out of room there. Say \"continue\" for the rest.)*"
        if sources and not json_mode:
            text += "\n\n**Looked up:**\n" + "\n".join(f"- [{s['title'][:80]}](<{s['url']}>)" for s in sources[:4])
        return text

    async def _streamed(self, payload: dict, wait: float, sink: Any) -> dict:
        """The same call, shown while it is written. Returns what the plain call would have returned."""
        text, usage, reason = "", {}, None
        sink("")
        try:
            async for piece in self.link.stream("/v1/chat/completions", {**payload, "stream": True, "stream_options": {"include_usage": True}}, wait):
                usage = piece.get("usage") or usage
                for choice in piece.get("choices") or []:
                    reason = choice.get("finish_reason") or reason
                    more = (choice.get("delta") or {}).get("content")
                    if more:
                        text += more
                        sink("" if text.lstrip().startswith("<think>") and "</think>" not in text else clean_answer(text, False))
        except OracleUnavailable:
            sink("")                                    # the other model starts over
            raise
        return {"choices": [{"message": {"content": text}, "finish_reason": reason}], "usage": usage}

    async def _search(self, prompt: str, loc: Optional[dict[str, str]]) -> list[dict]:
        from services import websearch

        city = (loc or {}).get("city")
        queries = [q if not city or city.lower() in q.lower() else f"{q} {city}" for q in websearch.queries_in(prompt)]
        find = self._searcher or websearch.search
        found = await asyncio.gather(*(find(q, 5) for q in queries), return_exceptions=True)
        out: dict[str, dict] = {}
        for depth in range(5):                          # the best hit of every search first
            for hits in found:
                if isinstance(hits, list) and depth < len(hits):
                    out.setdefault(hits[depth]["url"], hits[depth])
        for problem in found:
            if isinstance(problem, BaseException):      # a failed lookup must never cost the answer
                logger.warning("Web lookup for Oracle failed (%s); answering without it", problem)
        return list(out.values())[:8]

    async def describe_image(self, jpeg: bytes, instruction: str) -> str:
        """One short description of a photo by Oracle's loaded model ('' if that model can't see)."""
        model, kinds, _ctx = await self.pick_model()
        if "image" not in kinds:
            return ""
        payload = {
            "model": model, "max_tokens": 120, "temperature": 0.3,
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}},
                {"type": "text", "text": instruction}]}],
        }
        resp = await self.link.api("POST", "/v1/chat/completions", payload, timeout=120)
        u = resp.get("usage") or {}
        _note_usage(PRICE_PREFIX + model, u.get("prompt_tokens"), u.get("completion_tokens"))
        return clean_answer(((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or "", False)
