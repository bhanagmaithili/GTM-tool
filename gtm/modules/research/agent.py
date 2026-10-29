"""One research run: Claude searches and reads the web, then hands in its brief through a tool.

With TREG_TOKEN set, the searches and page reads are our own tools (``web``): each turn Claude asks for some, we run
them through treg and send back the results, until it hands in. Without it, Anthropic's web search and web fetch run
on Anthropic's side inside the request, and a paused turn is continued (the server's tool loop has a limit per
request). Either way: nudge once if it stops without handing in, and stop on a refusal or a brief cut short. Every
request is logged with what it cost, searches included; the growing conversation is cached between requests.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import anthropic
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.research import web
from gtm.modules.research.sources import Registry
from gtm.platform import ai

log = logging.getLogger(__name__)

ROUNDS = 16  # requests per run: with our own web tools, each turn of searching is one
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models with the web tools' dynamic filtering (they filter results in code before reading them); others,
# Haiku 5.5 among them, get the basic versions.
FILTERING = ("claude-opus-5-5", "claude-opus-5", "claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6", "claude-sonnet-5-5",
             "claude-sonnet-5", "claude-sonnet-4-6", "claude-fable-5", "claude-fable-5-1")  # fmt: skip
# Models whose refusals Anthropic can re-run on a fallback model server-side; Haiku 5.5 has none.
FALLBACK = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1")


def _family(model: str, names: tuple[str, ...]) -> bool:
    return any(model == name or model.startswith(f"{name}-") for name in names)


def web_tools(model: str, searches: int, fetches: int) -> list[dict[str, Any]]:
    search, fetch = ("web_search_20260209", "web_fetch_20260209") if _family(model, FILTERING) else ("web_search_20250305", "web_fetch_20250910")
    tools: list[dict[str, Any]] = [{"type": search, "name": "web_search", "max_uses": searches}]
    if fetches:
        tools.append({"type": fetch, "name": "web_fetch", "max_uses": fetches, "max_content_tokens": 12000})
    return tools


def hand_in(name: str, description: str, schema: type[BaseModel]) -> dict[str, Any]:
    """The tool the brief comes back through, with the brief's own schema. A brief this size is too big for strict tool
    use (the API refuses to compile its grammar), so ``run`` validates the hand-in and sends any errors back once."""
    return {"name": name, "description": description, "input_schema": strict_schema(schema.model_json_schema())}


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Pydantic's JSON schema as strict tool use wants it: every property required, nothing extra, $defs inlined."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            out = {key: walk(value) for key, value in node.items() if key not in ("$defs", "title", "default")}
            if out.get("type") == "object":
                out["additionalProperties"] = False
                out["required"] = list(out.get("properties", {}))
            return out
        if isinstance(node, list):
            return [walk(item) for item in node]
        return node

    return walk(schema)


@dataclass
class Result:
    brief: BaseModel | None = None
    error: str | None = None
    model: str = ""
    searches: int = 0
    cost: Decimal = field(default_factory=lambda: Decimal(0))


async def run(
    client: anthropic.AsyncAnthropic, session: AsyncSession, *, model: str, system: list[dict[str, Any]], prompt: str, tool: dict[str, Any],
    schema: type[BaseModel], registry: Registry, feature: str, user_id: uuid.UUID | None, searches: int = 10, fetches: int = 5,
    effort: str = "high",
) -> Result:  # fmt: skip
    """Research until the brief is handed in through ``tool``; the registry collects every page seen on the way."""
    result = Result(model=model)
    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
    own = web.client({"feature": feature, **({"user": str(user_id)} if user_id else {})})
    browser = web.Browser(own, registry, searches=searches, fetches=fetches) if own else None
    tools = [*(browser.tools() if browser else web_tools(model, searches, fetches)), tool]
    request: dict[str, Any] = {"model": model, "max_tokens": 32000, "system": system, "tools": tools, "thinking": {"type": "adaptive"},
                               "output_config": {"effort": effort}, "cache_control": {"type": "ephemeral"}}  # fmt: skip
    stream = client.messages.stream
    if _family(model, FALLBACK):
        request |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        stream = client.beta.messages.stream
    nudged = retried = False
    for _ in range(ROUNDS):
        started = time.monotonic()
        try:
            async with stream(**request, messages=messages) as live:
                message = await live.get_final_message()
        except anthropic.APIStatusError as error:
            ai.log_call(session, user_id=user_id, feature=feature, model=model, usage=None, latency_ms=None, outcome="error", error=str(error)[:500])
            result.error = "The AI service had a problem; try again in a minute." if error.status_code >= 500 else f"The AI request failed ({error.status_code})."
            return result
        except anthropic.APIConnectionError:
            result.error = "Couldn't reach the AI service; try again in a minute."
            return result
        result.model = message.model or model
        result.cost += ai.log_call(session, user_id=user_id, feature=feature, model=result.model, usage=message.usage,
                                   latency_ms=int((time.monotonic() - started) * 1000), outcome=message.stop_reason or "end_turn")  # fmt: skip
        seen = registry.collect(message.content)
        billed = getattr(getattr(message.usage, "server_tool_use", None), "web_search_requests", None)
        result.searches += billed if isinstance(billed, int) else seen
        handed = next((block for block in message.content if block.type == "tool_use" and block.name == tool["name"]), None)
        if handed is not None:
            try:
                raw = handed.input if isinstance(handed.input, dict) else json.loads(handed.input)
                result.brief = schema.model_validate(raw)
                return result
            except (ValidationError, ValueError) as error:
                log.warning("research brief didn't parse: %s", error)
                if retried:
                    result.error = "The research came back incomplete; run it again."
                    return result
                retried = True
                problem = error.errors(include_url=False) if isinstance(error, ValidationError) else str(error)
                # Every tool call needs its result, a search asked for alongside the hand-in too.
                skipped = [{"type": "tool_result", "tool_use_id": block.id, "is_error": True, "content": "Not run: hand in the brief first."}
                           for block in message.content if block.type == "tool_use" and block.id != handed.id]  # fmt: skip
                messages += [{"role": "assistant", "content": message.content},
                             {"role": "user", "content": [{"type": "tool_result", "tool_use_id": handed.id, "is_error": True,
                                                           "content": f"The brief doesn't match the schema: {str(problem)[:2000]}. Call {tool['name']} again with the whole brief."},
                                                          *skipped]}]  # fmt: skip
                continue
        if message.stop_reason == "refusal":
            result.error = "The AI declined to research this one."
            return result
        if message.stop_reason == "max_tokens":
            result.error = "The research ran out of room before it finished; run it again."
            return result
        messages.append({"role": "assistant", "content": message.content})
        if message.stop_reason == "pause_turn":
            continue  # the server picks up its tool loop where it stopped
        asked = [block for block in message.content if browser and block.type == "tool_use" and block.name in web.NAMES]
        if browser and asked:
            used = await browser.use(asked)
            result.searches += used.searches
            for call in used.calls:
                result.cost += ai.log_spend(session, user_id=user_id, feature=feature, service=f"treg:{call.endpoint}", cost=call.cost,
                                            latency_ms=call.latency_ms, outcome="ok" if call.ok else "error")  # fmt: skip
            messages.append({"role": "user", "content": used.results})
            continue
        if nudged:
            break
        nudged = True
        messages.append({"role": "user", "content": f"Hand in the brief now: call {tool['name']} with what you found."})
    result.error = result.error or "The research didn't finish; run it again."
    return result
