"""One interface over the AI model NineS talks to: Claude (Anthropic) or Gemini (Google).

The rest of NineS calls `LLMBackend.chat(...)` with a real conversation (user/assistant turns)
or `LLMBackend.generate(...)` for a one-off prompt, and never needs to know which model is active.

Cost notes (Claude): everyday chat runs on Haiku 5.5 ($0.10 in / $0.50 out per million tokens)
at low effort; long write-ups, reflections and code proposals use Sonnet 5.5. The system prompt
and the conversation history are cached, so a follow-up question costs a fraction of a fresh one.
"""
from __future__ import annotations

import base64
import contextlib
import contextvars
import copy
import logging
from typing import Any, Iterator, Optional

logger = logging.getLogger("nines.llm")

# 1.4.0: the usage of the model calls made inside a `usage_scope()` block, for the fleet chat budget
# (services/fleet_gate.py). A context variable, so two conversations answered at the same time never
# see each other's calls, and background work (briefs, reflections) outside a scope is not collected.
_USAGE_SCOPE: contextvars.ContextVar[Optional[list]] = contextvars.ContextVar("nines_usage_scope", default=None)


@contextlib.contextmanager
def usage_scope() -> Iterator[list[dict[str, Any]]]:
    """Collect one entry per model request made inside this block (this asyncio task only):
    {"model", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "web_searches"}."""
    calls: list[dict[str, Any]] = []
    token = _USAGE_SCOPE.set(calls)
    try:
        yield calls
    finally:
        _USAGE_SCOPE.reset(token)


# 3.4.0: whoever asks for an answer may watch it being written. The desktop sets this around one request; a backend
# that can stream calls it with the text so far. Not set (Discord, the phone, background work) = nothing changes.
LIVE_TEXT: contextvars.ContextVar[Optional[Any]] = contextvars.ContextVar("nines_live_text", default=None)


@contextlib.contextmanager
def live_text(sink: Optional[Any]) -> Iterator[None]:
    """Show the answers written inside this block to `sink(text so far)`; None hides them (NineS's own notes)."""
    token = LIVE_TEXT.set(sink)
    try:
        yield
    finally:
        LIVE_TEXT.reset(token)


def _note_usage(model: str, input_tokens: Any = 0, output_tokens: Any = 0, cache_read: Any = 0,
                cache_write: Any = 0, web_searches: Any = 0) -> None:
    calls = _USAGE_SCOPE.get()
    if calls is None:
        return

    def _n(value: Any) -> int:
        try:
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return 0

    calls.append({"model": str(model or ""), "input_tokens": _n(input_tokens), "output_tokens": _n(output_tokens),
                  "cache_read_tokens": _n(cache_read), "cache_write_tokens": _n(cache_write),
                  "web_searches": _n(web_searches)})

# Image types Claude accepts; others (e.g. iPhone HEIC) are skipped with a note.
CLAUDE_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}

# A conversation is a list of these: {"role": "user"|"assistant", "content": str | [blocks]}.
Message = dict[str, Any]


def user_message(text: str, images: Optional[list[tuple[bytes, str]]] = None) -> Message:
    """Build one user turn: optional photos first, then the text (the shape Claude expects)."""
    content: list[dict[str, Any]] = []
    skipped = 0
    for img_bytes, mime in images or []:
        mime = (mime or "").lower()
        if mime == "image/jpg":
            mime = "image/jpeg"
        if mime not in CLAUDE_IMAGE_TYPES:
            skipped += 1
            continue
        content.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": mime,
                    "data": base64.b64encode(img_bytes).decode("ascii"),
                },
            }
        )
    if skipped:
        text += (
            f"\n\n(Note: {skipped} attached photo(s) were in an unsupported format such as HEIC "
            "and couldn't be viewed. Ask the user to resend as JPEG or PNG.)"
        )
    content.append({"type": "text", "text": text})
    return {"role": "user", "content": content}


def assistant_message(text: str) -> Message:
    return {"role": "assistant", "content": text}


class LLMBackend:
    name = "llm"
    model = ""
    long_model = ""

    async def generate(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        images: Optional[list[tuple[bytes, str]]] = None,
        web_search: bool = False,
        temperature: float = 0.4,
        json_mode: bool = False,
        max_tokens: int = 2048,
        long_form: bool = False,
        search_location: Optional[dict[str, str]] = None,
        max_searches: int = 3,
        effort: Optional[str] = None,
    ) -> str:
        """One prompt, one answer, no history (reflections, digests, routing, summaries)."""
        return await self.chat(
            [user_message(prompt, images)],
            system=system,
            web_search=web_search,
            json_mode=json_mode,
            max_tokens=max_tokens,
            long_form=long_form,
            search_location=search_location,
            max_searches=max_searches,
            effort=effort,
        )

    async def chat(
        self,
        messages: list[Message],
        *,
        system: Optional[str] = None,
        web_search: bool = False,
        json_mode: bool = False,
        max_tokens: int = 2048,
        long_form: bool = False,
        search_location: Optional[dict[str, str]] = None,
        max_searches: int = 3,
        effort: Optional[str] = None,
    ) -> str:
        """A real conversation: alternating user/assistant turns, the newest user turn last."""
        raise NotImplementedError


class ClaudeBackend(LLMBackend):
    name = "Claude"

    def __init__(self, api_key: str, model: str, long_model: str = "") -> None:
        import anthropic

        self.model = model or "claude-haiku-5-5"
        # Bigger model for long write-ups (trip prep, recaps, journal stories, strategy, proposals).
        self.long_model = long_model or self.model
        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        # Running token totals since start, shown by /health so the bill is never a surprise.
        self.usage: dict[str, int] = {
            "requests": 0, "input_tokens": 0, "output_tokens": 0,
            "cache_read_tokens": 0, "cache_write_tokens": 0,
        }

    # 1.6.0: countries the web-search tool refused as a search location (the API answers 400
    # "Country code IS is not supported" for Iceland, for one). Learned from that answer and skipped
    # for the rest of the run, so an unsupported country fails no reply and is asked about only once.
    search_location_unsupported: set[str] = set()

    @staticmethod
    def _web_search_tool(model: str, max_uses: int, loc: dict[str, str]) -> dict[str, Any]:
        # The newer search tool (dynamic result filtering) is for Sonnet/Opus 4.6+; Haiku keeps
        # the basic one. A 400 for either falls back to the basic variant (see chat()).
        kind = "web_search_20250305" if "haiku" in model else "web_search_20260209"
        tool: dict[str, Any] = {"type": kind, "name": "web_search", "max_uses": max_uses}
        country = str(loc.get("country") or "")
        if len(country) == 2 and country.upper() not in ClaudeBackend.search_location_unsupported:
            # Local results: "tonight in this city", not tonight anywhere.
            tool["user_location"] = {"type": "approximate", **loc}
        return tool

    @staticmethod
    def _as_blocks(content: Any) -> list[dict[str, Any]]:
        if isinstance(content, str):
            return [{"type": "text", "text": content}]
        return copy.deepcopy(list(content))

    def _prepare_messages(self, messages: list[Message], json_mode: bool) -> list[Message]:
        """Copy the turns into Claude's block format and place the cache breakpoints:
        the last assistant turn marks the end of the stable prefix, so on the next question
        everything up to there (system prompt + history) is read from cache at ~10% cost.
        The newest user turn carries the volatile live context and is never cached."""
        out: list[Message] = []
        for m in messages:
            blocks = self._as_blocks(m["content"])
            if not blocks:
                continue
            out.append({"role": m["role"], "content": blocks})
        if not out or out[-1]["role"] != "user":
            raise ValueError("The conversation must end with a user turn.")
        if json_mode:
            for b in reversed(out[-1]["content"]):
                if b.get("type") == "text":
                    b["text"] += "\n\nRespond with the JSON object only: no prose, no code fences."
                    break
        for m in reversed(out[:-1]):
            if m["role"] == "assistant":
                for b in reversed(m["content"]):
                    if b.get("type") == "text":
                        b["cache_control"] = {"type": "ephemeral"}
                        break
                break
        return out

    async def chat(
        self,
        messages: list[Message],
        *,
        system: Optional[str] = None,
        web_search: bool = False,
        json_mode: bool = False,
        max_tokens: int = 2048,
        long_form: bool = False,
        search_location: Optional[dict[str, str]] = None,
        max_searches: int = 3,
        effort: Optional[str] = None,
        _is_retry: bool = False,
    ) -> str:
        import anthropic

        model = self.long_model if long_form else self.model
        turns = self._prepare_messages(messages, json_mode)
        # Room to answer: replies full of map links, and web searches (Claude writes while
        # it searches), use far more of the output budget than plain chat.
        max_tokens = max(max_tokens, 6000)
        if web_search:
            max_tokens = max(max_tokens, 8000)
        if long_form:
            max_tokens = max(max_tokens, 12000)
        kwargs: dict[str, Any] = {"model": model, "max_tokens": max_tokens, "messages": turns}
        if system:
            # Prompt caching: the same long NineS system prompt goes with every request,
            # so let Anthropic cache it (cache reads cost ~10% of normal input tokens).
            # Prompts below the model's minimum cacheable length are simply not cached.
            kwargs["system"] = [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ]
        if effort:
            # How hard the model thinks: "low" for chat keeps Haiku fast and cheap.
            kwargs["output_config"] = {"effort": effort}
        if web_search:
            loc = {k: v for k, v in (search_location or {}).items() if v}
            kwargs["tools"] = [self._web_search_tool(model, max_searches, loc)]

        parts: list[str] = []
        sources: dict[str, str] = {}  # url -> title, in the order Claude cited them
        resp: Any = None
        # Web search can pause a long turn; resend the partial answer to let Claude continue.
        for _ in range(6):
            try:
                resp = await self._client.messages.create(**kwargs)
            except anthropic.BadRequestError as exc:
                msg = str(exc)
                # Feature not available on this model/SDK: drop it and try once more.
                if "output_config" in kwargs and ("output_config" in msg or "effort" in msg):
                    logger.warning("%s doesn't take output_config.effort; retrying without it", model)
                    kwargs.pop("output_config")
                    continue
                tool0 = kwargs["tools"][0] if kwargs.get("tools") else None
                if tool0 and "user_location" in tool0 and (
                    "country code" in msg.lower() or "user_location" in msg
                ):
                    # 1.6.0: web search has no local results for this country (Iceland, for one). Search
                    # without a location rather than lose the whole reply; the prompt still says where.
                    country = str(tool0["user_location"].get("country") or "").upper()
                    logger.warning("Web search takes no location in %s; searching without one",
                                   country or "this country")
                    if country:
                        ClaudeBackend.search_location_unsupported.add(country)
                    tool0.pop("user_location")
                    continue
                if kwargs.get("tools") and "web_search" in msg and \
                        kwargs["tools"][0]["type"] != "web_search_20250305":
                    logger.warning("%s rejected the new web_search tool; using the basic one", model)
                    kwargs["tools"][0]["type"] = "web_search_20250305"
                    continue
                raise
            self._log_usage(resp)
            for b in resp.content:
                if getattr(b, "type", "") != "text":
                    continue
                parts.append(b.text)
                for c in getattr(b, "citations", None) or []:
                    url = getattr(c, "url", None)
                    if url and url not in sources:
                        sources[url] = (getattr(c, "title", None) or url).strip()
            if resp.stop_reason != "pause_turn":
                break
            kwargs["messages"] = kwargs["messages"] + [{"role": "assistant", "content": resp.content}]
        text = "".join(parts).strip()
        stop = getattr(resp, "stop_reason", None)
        if stop == "refusal":
            details = getattr(resp, "stop_details", None)
            logger.warning("Claude declined to answer (%s)", getattr(details, "category", None))
            return text or "I can't help with that one."
        if not text or stop not in ("end_turn", "stop_sequence", None):
            logger.warning(
                "Claude reply %s: stop_reason=%s, blocks=%s, output_tokens=%s, max_tokens=%s",
                "was EMPTY" if not text else "ended early",
                stop,
                [getattr(b, "type", "?") for b in getattr(resp, "content", [])],
                getattr(getattr(resp, "usage", None), "output_tokens", None),
                kwargs["max_tokens"],
            )
        if not text and not _is_retry:
            # One retry with double the room; if it was the budget, this fixes it.
            return await self.chat(
                messages, system=system, web_search=web_search, json_mode=json_mode,
                max_tokens=kwargs["max_tokens"] * 2, long_form=long_form,
                search_location=search_location, max_searches=max_searches, effort=effort,
                _is_retry=True,
            )
        if text and stop == "max_tokens" and not json_mode:
            text += "\n\n*(I ran out of room there. Say \"continue\" for the rest.)*"
        if sources and not json_mode:
            # <url> stops Discord from expanding every link into a big preview card.
            lines = [f"- [{title[:80]}](<{url}>)" for url, title in list(sources.items())[:6]]
            text += "\n\n**Sources:**\n" + "\n".join(lines)
        return text

    def _log_usage(self, resp: Any) -> None:
        u = getattr(resp, "usage", None)
        if u is None:
            return
        self.usage["requests"] += 1
        for key, attr in (
            ("input_tokens", "input_tokens"),
            ("output_tokens", "output_tokens"),
            ("cache_read_tokens", "cache_read_input_tokens"),
            ("cache_write_tokens", "cache_creation_input_tokens"),
        ):
            self.usage[key] += int(getattr(u, attr, None) or 0)
        _note_usage(
            getattr(resp, "model", None) or self.model,
            getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0),
            getattr(u, "cache_read_input_tokens", 0), getattr(u, "cache_creation_input_tokens", 0),
            getattr(getattr(u, "server_tool_use", None), "web_search_requests", 0),
        )
        logger.debug(
            "Claude usage: in=%s out=%s cache_read=%s cache_write=%s",
            getattr(u, "input_tokens", None),
            getattr(u, "output_tokens", None),
            getattr(u, "cache_read_input_tokens", None),
            getattr(u, "cache_creation_input_tokens", None),
        )


class GeminiBackend(LLMBackend):
    name = "Gemini"

    def __init__(self, api_key: str, model: str) -> None:
        from google import genai

        self.model = model or "gemini-2.5-flash"
        self.long_model = self.model
        self._client = genai.Client(api_key=api_key)

    async def chat(
        self,
        messages: list[Message],
        *,
        system: Optional[str] = None,
        web_search: bool = False,
        json_mode: bool = False,
        max_tokens: int = 2048,
        long_form: bool = False,
        search_location: Optional[dict[str, str]] = None,
        max_searches: int = 3,
        effort: Optional[str] = None,
    ) -> str:
        from google.genai import types

        contents: list[Any] = []
        for m in messages:
            parts: list[Any] = []
            blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
            for b in blocks:
                if b.get("type") == "image":
                    src = b["source"]
                    parts.append(types.Part.from_bytes(
                        data=base64.b64decode(src["data"]), mime_type=src["media_type"]
                    ))
                elif b.get("type") == "text":
                    parts.append(types.Part.from_text(text=b["text"]))
            contents.append(types.Content(role="model" if m["role"] == "assistant" else "user", parts=parts))
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(google_search=types.GoogleSearch())] if web_search else None,
            response_mime_type="application/json" if json_mode else None,
        )
        resp = await self._client.aio.models.generate_content(
            model=self.model, contents=contents, config=config
        )
        meta = getattr(resp, "usage_metadata", None)
        _note_usage(self.model, getattr(meta, "prompt_token_count", 0),
                    getattr(meta, "candidates_token_count", 0), web_searches=1 if web_search else 0)
        return (resp.text or "").strip()


def make_backend(
    provider: str,
    anthropic_api_key: str,
    claude_model: str,
    gemini_api_key: str,
    gemini_model: str,
    claude_long_model: str = "",
    oracle_ssh: str = "",
    oracle_model: str = "",
    oracle_fallback: str = "claude",
    oracle_local_port: int = 0,
) -> Optional[LLMBackend]:
    """Pick the model: LLM_PROVIDER=claude|gemini|oracle, or 'auto' (Claude if its key is set).
    2.11.0: 'oracle' writes with Oracle on another computer (services/oracle.py); ORACLE_FALLBACK
    (claude, gemini, auto or off) answers while that computer can't be reached."""
    provider = (provider or "auto").lower()
    if provider == "oracle":
        if not oracle_ssh:
            logger.error("LLM_PROVIDER=oracle but ORACLE_SSH isn't set in .env; using the usual model.")
            provider = "auto"
        else:
            from services.oracle import DEFAULT_LOCAL_PORT, OracleBackend, OracleLink

            fallback = None
            if (oracle_fallback or "").lower() not in ("off", "none", "no", "0"):
                fallback = make_backend(oracle_fallback or "auto", anthropic_api_key, claude_model,
                                        gemini_api_key, gemini_model, claude_long_model)
            link = OracleLink(oracle_ssh, local_port=oracle_local_port or DEFAULT_LOCAL_PORT)
            return OracleBackend(link, oracle_model, fallback)
    if provider == "auto":
        provider = "claude" if anthropic_api_key else ("gemini" if gemini_api_key else "")
    try:
        if provider == "claude" and anthropic_api_key:
            return ClaudeBackend(anthropic_api_key, claude_model, claude_long_model)
        if provider == "gemini" and gemini_api_key:
            return GeminiBackend(gemini_api_key, gemini_model)
    except ImportError as exc:
        logger.error("The %s library isn't installed (%s). Run: pip install -r requirements.txt", provider, exc)
        return None
    if provider:
        logger.error("LLM_PROVIDER=%s but its API key isn't set in .env.", provider)
    return None
