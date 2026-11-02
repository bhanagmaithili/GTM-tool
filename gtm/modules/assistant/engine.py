"""One turn with Zippy: send the conversation to Claude, run the tools it asks for, stream it all to the panel.

The conversation is append-only: every message exchanged with the model,
thinking and tool calls included, is stored and replayed unchanged, so prompt
caching keeps earlier turns cheap and thinking stays valid. Today's date, the
person and the page they're on go in a system message after their question,
which keeps the long system prompt and the tool list byte-identical (cached).
"""
from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import anthropic

from gtm.modules.assistant.toolkit import Tool, ToolContext, run

# Models that take operator notes as {"role": "system"} messages mid-conversation.
SYSTEM_NOTES = {"claude-opus-5-5", "claude-opus-5", "claude-opus-4-8", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5", "claude-fable-5-1"}
# Models that can retry a declined request on Anthropic's recommended substitute, server-side.
DEFAULT_FALLBACK = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1"}
EFFORT = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-sonnet-4-6", "claude-opus-4-8", "claude-fable-5-1"}
MAX_STEPS = 8  # model calls per turn
MAX_TOKENS = 8192  # an answer plus its thinking; Zippy's answers are short
WROTE_NOTHING = "I didn't get to an answer on this one. Nothing was changed. Ask again, or narrow the question."
UNFINISHED = "This step didn't finish."
# Asking again won't change these: the request itself or the key is wrong.
FINAL = (anthropic.BadRequestError, anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError, anthropic.UnprocessableEntityError)


@dataclass
class TurnResult:
    added: list[dict[str, Any]] = field(default_factory=list)  # messages to store, in order
    text: str = ""
    steps: list[str] = field(default_factory=list)
    cost: Decimal = Decimal(0)
    status: str = "ok"  # ok, error, refused, truncated, stopped
    error: str | None = None


Log = Callable[..., Decimal]


def request(model: str, effort: str, system: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
    params: dict[str, Any] = {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": system,
        "tools": tools,
        "thinking": {"type": "adaptive"},
        # Caches the conversation up to its last block, so the next call (and the next turn) reads it at a tenth of the price.
        "cache_control": {"type": "ephemeral"},
    }
    if model in EFFORT:
        params["output_config"] = {"effort": effort}
    if model in DEFAULT_FALLBACK:
        params["betas"] = ["server-side-fallback-2026-07-01"]
        params["fallbacks"] = "default"
    return params


def opening(model: str, question: str, note: str) -> list[dict[str, Any]]:
    """The person's message, then the facts about them and their page as an operator note."""
    if model in SYSTEM_NOTES:
        return [{"role": "user", "content": question}, {"role": "system", "content": note}]
    return [{"role": "user", "content": [{"type": "text", "text": f"<context>\n{note}\n</context>"}, {"type": "text", "text": question}]}]


def closed(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The conversation with every tool call answered. One a dying turn left open would have the API refuse each later question in the thread."""
    out: list[dict[str, Any]] = []
    for index, message in enumerate(messages):
        out.append(message)
        blocks = message.get("content")
        calls = [block["id"] for block in blocks if block.get("type") == "tool_use"] if message["role"] == "assistant" and isinstance(blocks, list) else []
        after = messages[index + 1] if index + 1 < len(messages) else None
        answered = after is not None and after["role"] == "user" and isinstance(after.get("content"), list) and any(block.get("type") == "tool_result" for block in after["content"])
        if calls and not answered:
            out.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": call, "content": UNFINISHED, "is_error": True} for call in calls]})
    return out


async def run_turn(
    client: anthropic.AsyncAnthropic,
    params: dict[str, Any],
    history: list[dict[str, Any]],
    opener: list[dict[str, Any]],
    tools: dict[str, Tool],
    ctx: ToolContext,
    log: Log,
    result: TurnResult,
) -> AsyncIterator[dict[str, Any]]:
    """Yields events for the panel and fills ``result`` with what to store."""
    messages = [*history]

    def add(message: dict[str, Any]) -> None:
        messages.append(message)
        result.added.append(message)

    for message in opener:
        add(message)
    bad_json = 0
    retried = asked_again = False
    for _step in range(MAX_STEPS):
        started = time.monotonic()
        said_before = len(result.text)
        try:
            async with client.beta.messages.stream(messages=messages, **params) as stream:
                async for event in stream:
                    if event.type == "text":
                        result.text += event.text
                        yield {"type": "text", "delta": event.text}
                    elif event.type == "content_block_start" and getattr(event.content_block, "type", "") == "text" and result.text and not result.text.endswith("\n\n"):
                        # Text written before a tool call and after it are separate paragraphs, not one run-on line.
                        gap = "\n" if result.text.endswith("\n") else "\n\n"
                        result.text += gap
                        yield {"type": "text", "delta": gap}
                    elif event.type == "content_block_start" and getattr(event.content_block, "type", "") == "tool_use":
                        tool = tools.get(event.content_block.name)
                        yield {"type": "thinking", "label": tool.doing if tool else "Working"}
                response = await stream.get_final_message()
        except ValueError:
            # The SDK couldn't parse a streamed tool input at all: re-issue the call, twice at most.
            bad_json += 1
            if bad_json > 2:
                result.status, result.error = "error", "Zippy's answer came back garbled. Try again."
                break
            continue
        except anthropic.APIError as error:
            result.cost += log(usage=None, latency_ms=int((time.monotonic() - started) * 1000), outcome="error", error=str(error)[:500])
            await ctx.session.commit()
            # Once, when nothing of this step has reached the person yet. The SDK has already retried what failed before streaming began.
            if not retried and len(result.text) == said_before and not isinstance(error, FINAL):
                retried = True
                continue
            result.status = "error"
            result.error = _explain(error)
            ctx.failed("claude", "Writing the answer", error)
            break
        result.cost += log(usage=response.usage, latency_ms=int((time.monotonic() - started) * 1000), outcome=response.stop_reason or "end_turn")
        # Spend stays on the books whatever happens later in the turn.
        await ctx.session.commit()
        wrote = any(block.type == "tool_use" or (block.type == "text" and block.text.strip()) for block in response.content)
        if not wrote and response.stop_reason not in ("refusal", "max_tokens"):
            # Thinking and no answer. It isn't kept, since an assistant turn with nothing in it can't be replayed, and the same request goes once more.
            if not asked_again:
                asked_again = True
                continue
            result.status = "error"
            result.error = WROTE_NOTHING
            ctx.failed("claude", "Writing the answer", "The model finished twice without writing anything.")
            break
        add({"role": "assistant", "content": [block.to_dict(mode="json") for block in response.content]})
        if response.stop_reason == "refusal":
            result.status = "refused"
            break
        uses = [block for block in response.content if block.type == "tool_use"]
        if not uses:
            if response.stop_reason == "max_tokens":
                result.status = "truncated"
            break
        if response.stop_reason == "max_tokens":
            # A tool input cut off mid-way parses as a valid but partial object: never run it.
            result.status = "truncated"
            break
        results = []
        for use in uses:
            shown = len(ctx.cards)
            text, is_error, label = await run(tools, use.name, use.input, ctx)
            result.steps.append(label)
            yield {"type": "step", "label": label, "error": is_error}
            for card in ctx.cards[shown:]:
                yield {"type": "card", "card": card}
            results.append({"type": "tool_result", "tool_use_id": use.id, "content": text, **({"is_error": True} if is_error else {})})
        add({"role": "user", "content": results})
        await ctx.session.commit()
    else:
        result.status = "stopped"


def _explain(error: anthropic.APIError) -> str:
    if isinstance(error, anthropic.RateLimitError):
        return "Zippy is busy right now. Try again in a minute."
    if isinstance(error, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return "Zippy's Claude key isn't working. An admin needs to check it."
    if isinstance(error, anthropic.APIConnectionError):
        return "Couldn't reach Claude. Check the connection and try again."
    return "Claude returned an error, so I couldn't finish this answer. Nothing was changed. Ask again in a minute."
