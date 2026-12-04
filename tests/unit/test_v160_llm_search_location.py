"""NineS 1.6.0: a country the web-search tool does not take as a location must not cost the reply.

The live log (Iceland layover, 2026-11): `anthropic.BadRequestError ... 'tools.0.web_search_20250305: Country code IS
is not supported.'` and NineS answered "Claude request failed". Now the location is dropped and the request retried,
and that country is remembered so the next request does not even try."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from services import llm as llm_module
from services.llm import ClaudeBackend, user_message


def bad_request(message: str) -> anthropic.BadRequestError:
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.BadRequestError(message, response=httpx.Response(400, request=request), body=None)


def answer(text: str = "Here is what is on tonight."):
    usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                            cache_creation_input_tokens=0, server_tool_use=None)
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text, citations=None)],
                           stop_reason="end_turn", usage=usage, model="claude-haiku-5-5")


class FakeMessages:
    """Stands in for client.messages: refuses a search location in a country it does not know."""

    def __init__(self, refuse=("IS",), also_refuse_effort=False):
        self.refuse = set(refuse)
        self.also_refuse_effort = also_refuse_effort
        self.requests: list[dict] = []

    async def create(self, **kwargs):
        # Keep a copy: chat() changes the same dicts between tries.
        self.requests.append({**kwargs, "tools": [dict(t) for t in kwargs.get("tools", [])]})
        if self.also_refuse_effort and "output_config" in kwargs:
            raise bad_request("output_config.effort: Extra inputs are not permitted")
        for tool in kwargs.get("tools", []):
            country = (tool.get("user_location") or {}).get("country")
            if country in self.refuse:
                raise bad_request(f"tools.0.{tool['type']}: Country code {country} is not supported.")
        return answer()


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(ClaudeBackend, "search_location_unsupported", set())
    made = ClaudeBackend("test-key-not-real", "claude-haiku-5-5", "claude-sonnet-5-5")
    made._client = SimpleNamespace(messages=FakeMessages())
    return made


def ask(backend, country="IS", **kwargs):
    return asyncio.run(backend.chat(
        [user_message("anything on tonight?")], web_search=True,
        search_location={"city": "Reykjavik", "region": "", "country": country}, **kwargs))


def test_an_unsupported_country_is_dropped_and_the_reply_still_comes(backend):
    text = ask(backend)
    assert text == "Here is what is on tonight."
    first, second = backend._client.messages.requests
    assert first["tools"][0]["user_location"]["country"] == "IS"
    assert "user_location" not in second["tools"][0] and second["tools"][0]["name"] == "web_search"
    assert ClaudeBackend.search_location_unsupported == {"IS"}


def test_the_country_is_remembered_so_the_next_request_does_not_try_it(backend):
    ask(backend)
    ask(backend)
    requests = backend._client.messages.requests
    assert len(requests) == 3                                   # the second question needed no retry
    assert "user_location" not in requests[2]["tools"][0]


def test_a_supported_country_keeps_its_location(backend):
    ask(backend, country="DE")
    (only,) = backend._client.messages.requests
    assert only["tools"][0]["user_location"] == {"type": "approximate", "city": "Reykjavik", "country": "DE"}
    assert ClaudeBackend.search_location_unsupported == set()


def test_the_newer_search_tool_gets_the_same_treatment(backend):
    """On the long model the tool is web_search_20260209: the location is dropped, the tool kind is kept."""
    text = ask(backend, long_form=True)
    assert text == "Here is what is on tonight."
    first, second = backend._client.messages.requests
    assert first["tools"][0]["type"] == second["tools"][0]["type"] == "web_search_20260209"
    assert "user_location" not in second["tools"][0]


def test_two_refusals_in_one_request_are_both_survived(backend):
    backend._client.messages.also_refuse_effort = True
    assert ask(backend, effort="low") == "Here is what is on tonight."
    last = backend._client.messages.requests[-1]
    assert "output_config" not in last and "user_location" not in last["tools"][0]


def test_any_other_bad_request_is_still_raised(backend):
    async def create(**_kwargs):
        raise bad_request("messages: text content blocks must be non-empty")

    backend._client.messages.create = create
    with pytest.raises(anthropic.BadRequestError):
        ask(backend, country="DE")


def test_the_tool_builder_is_still_a_plain_function():
    tool = llm_module.ClaudeBackend._web_search_tool("claude-haiku-5-5", 3, {"city": "Seattle", "country": "US"})
    assert tool == {"type": "web_search_20250305", "name": "web_search", "max_uses": 3,
                    "user_location": {"type": "approximate", "city": "Seattle", "country": "US"}}
    assert "user_location" not in llm_module.ClaudeBackend._web_search_tool("claude-haiku-5-5", 3, {})
