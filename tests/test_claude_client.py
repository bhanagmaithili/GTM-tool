from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.clients.claude import ClaudeClient


class _Messages:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def _client_with_response(response):
    client = ClaudeClient()
    client.api_key = "test-key"
    client.mock = False
    messages = _Messages(response)
    client._get_client = lambda: SimpleNamespace(messages=messages, close=AsyncMock())
    return client, messages


@pytest.mark.asyncio
async def test_complete_uses_anthropic_1_x_supported_parameters():
    client, messages = _client_with_response(
        SimpleNamespace(content=[SimpleNamespace(type="text", text="done")])
    )

    result = await client.complete("system", "user", max_tokens=50)

    assert result == "done"
    assert len(messages.calls) == 1
    assert "temperature" not in messages.calls[0]


@pytest.mark.asyncio
async def test_complete_structured_uses_anthropic_1_x_supported_parameters():
    payload = {"classification": "champion"}
    client, messages = _client_with_response(
        SimpleNamespace(
            content=[SimpleNamespace(type="tool_use", name="classify", input=payload)]
        )
    )

    result = await client.complete_structured(
        system="system",
        user="user",
        tool_name="classify",
        tool_description="Classify the record",
        input_schema={"type": "object"},
    )

    assert result == payload
    assert len(messages.calls) == 1
    assert "temperature" not in messages.calls[0]


# ── explicit tiers (no more guessing from prompt keywords) ───────────────────


@pytest.mark.asyncio
async def test_default_tier_is_standard_whatever_the_prompt_says():
    from app.config import settings

    client, messages = _client_with_response(
        SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")])
    )
    # "analysis" + max_tokens >= 650 used to silently pick the complex model.
    await client.complete("Deep competitive analysis", "user", max_tokens=1200)
    assert messages.calls[0]["model"] == settings.CLAUDE_MODEL_STANDARD


@pytest.mark.asyncio
async def test_call_site_picks_its_tier():
    from app.config import settings

    client, messages = _client_with_response(
        SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")])
    )
    await client.complete("system", "user", max_tokens=10, tier="simple")
    await client.complete("system", "user", max_tokens=10, tier="complex")
    assert [c["model"] for c in messages.calls] == [settings.CLAUDE_MODEL_SIMPLE, settings.CLAUDE_MODEL_COMPLEX]


def test_each_tier_gets_a_timeout_sized_to_it():
    from app.clients.claude import TIER_TIMEOUT_SECONDS, resolve_model
    from app.config import settings

    assert TIER_TIMEOUT_SECONDS["simple"] < TIER_TIMEOUT_SECONDS["standard"] < TIER_TIMEOUT_SECONDS["complex"]
    # A pinned model that is a configured tier model gets that tier's timeout.
    model, tier, timeout = resolve_model("standard", settings.CLAUDE_MODEL_COMPLEX)
    assert (model, tier, timeout) == (settings.CLAUDE_MODEL_COMPLEX, "complex", TIER_TIMEOUT_SECONDS["complex"])
    assert resolve_model("bogus")[1] == "standard"


@pytest.mark.asyncio
async def test_timeout_is_logged_not_silent(monkeypatch, caplog):
    import asyncio
    import logging

    from app.clients import claude as claude_module

    class _Slow:
        async def create(self, **kwargs):
            await asyncio.sleep(1)

    client = ClaudeClient()
    client.api_key = "test-key"
    client.mock = False
    client._get_client = lambda: SimpleNamespace(messages=_Slow(), close=AsyncMock())
    monkeypatch.setitem(claude_module.TIER_TIMEOUT_SECONDS, "simple", 0.01)

    with caplog.at_level(logging.WARNING, logger="app.clients.claude"):
        result = await client.complete("system", "user", tier="simple")

    assert result is None
    assert any("timed out" in record.getMessage() for record in caplog.records)
