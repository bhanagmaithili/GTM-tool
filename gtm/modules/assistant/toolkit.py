"""How Zippy's tools are declared, validated, run and kept small.

A tool is a name, a description that says when to use it, a pydantic model for
its input (validated before anything runs, since streamed input isn't checked
by the API) and a function. Results go back to the model as compact JSON: long
text is clipped and long lists cut, because every token is paid for, again on
every later turn of the conversation.
"""
from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform.auth import Actor
from gtm.platform.errors import Problem

MAX_TEXT = 700  # characters per text field
MAX_ITEMS = 25  # items per list
MAX_RESULT = 24_000  # characters per tool result, about 6k tokens
ATTEMPTS = 2  # a tool that breaks gets one more try, then the answer goes on without it

logger = logging.getLogger(__name__)


class Verbatim(str):
    """Text a tool hands over whole (a transcript, a playbook passage) instead of clipped, within the result cap."""


@dataclass
class ToolContext:
    """What a tool run can see: the database, who's asking, and what this turn has produced so far."""

    session: AsyncSession
    actor: Actor
    tz: str
    thread_id: uuid.UUID
    # Records the answer may link to, by app path.
    refs: dict[str, dict[str, str]] = field(default_factory=dict)
    # Changes proposed this turn, shown as cards.
    cards: list[dict[str, Any]] = field(default_factory=list)
    # What broke this turn: stored on the answer and counted in System health, never shown with the question.
    failures: list[dict[str, str]] = field(default_factory=list)

    def failed(self, tool: str, label: str, error: BaseException | str) -> None:
        detail = f"{type(error).__name__}: {error}" if isinstance(error, BaseException) else error
        self.failures.append({"tool": tool, "label": label, "error": detail[:300]})

    def ref(self, kind: str, record_id: Any, label: str | None) -> str:
        """The app path of a record, remembered so the panel can show it as a chip."""
        path = {"account": "/accounts/", "prospect": "/prospects/", "deal": "/deals/", "meeting": "/meetings/"}[kind] + str(record_id)
        self.refs[path] = {"type": kind, "id": str(record_id), "label": label or kind.title()}
        return path


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    params: type[BaseModel]
    run: Callable[[ToolContext, Any], Awaitable[Any]]
    # What the panel shows while the model is writing the call ("Looking at deals"),
    # then once it ran, from its input ("Read Acme – Beacon").
    doing: str
    label: Callable[[Any], str]
    writes: bool = False


def _clean(schema: Any) -> Any:
    """Pydantic's JSON schema without titles (tokens the model doesn't need)."""
    if isinstance(schema, dict):
        return {key: _clean(value) for key, value in schema.items() if key != "title"}
    if isinstance(schema, list):
        return [_clean(value) for value in schema]
    return schema


def declare(tool: Tool) -> dict[str, Any]:
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": _clean(tool.params.model_json_schema()),
        "eager_input_streaming": True,
    }


def compact(value: Any, depth: int = 0) -> Any:
    """A result trimmed for the model: no empty values, long text clipped, long lists cut with a count."""
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            cleaned = compact(item, depth + 1)
            if cleaned not in (None, "", [], {}):
                out[key] = cleaned
        return out
    if isinstance(value, (list, tuple)):
        items = [compact(item, depth + 1) for item in value[:MAX_ITEMS]]
        if len(value) > MAX_ITEMS:
            items.append(f"…and {len(value) - MAX_ITEMS} more")
        return items
    if isinstance(value, Verbatim):
        return value.strip()
    if isinstance(value, str):
        text = value.strip()
        return text if len(text) <= MAX_TEXT else text[:MAX_TEXT].rstrip() + "…"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (Decimal, uuid.UUID)):
        return str(value) if isinstance(value, uuid.UUID) else float(value)
    if isinstance(value, float):
        return round(value, 4)
    return value


def encode(result: Any) -> str:
    text = json.dumps(compact(result), ensure_ascii=False, separators=(",", ":"), default=str)
    if len(text) > MAX_RESULT:
        text = text[:MAX_RESULT] + '…"(cut: ask for fewer items or one record)"'
    return text


async def run(tools: dict[str, Tool], name: str, raw: Any, ctx: ToolContext) -> tuple[str, bool, str]:
    """Run one tool call; returns (result text, is_error, status label). Problems become errors the model can act on."""
    tool = tools.get(name)
    if tool is None:
        return f"There is no tool called {name}.", True, "Looking something up"
    try:
        params = tool.params.model_validate(raw if isinstance(raw, dict) else {})
    except ValidationError as error:
        details = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in error.errors()[:5])
        return json.dumps({"INVALID_INPUT": details, "received": raw}, default=str), True, "Checking the request"
    label = tool.label(params)
    for attempt in range(1, ATTEMPTS + 1):
        shown = len(ctx.cards)
        try:
            # A savepoint per call: a refused call undoes only its own work, never the cards and cost logged before it.
            async with ctx.session.begin_nested():
                result = await tool.run(ctx, params)
            return encode(result), False, label
        except Problem as problem:
            return problem.detail or str(problem), True, label
        except Exception as error:  # noqa: BLE001 - one part breaking never takes the whole answer down
            del ctx.cards[shown:]
            if not ctx.session.is_active:
                await ctx.session.rollback()
            if attempt == ATTEMPTS:
                logger.exception("Zippy tool %s failed twice on thread %s", name, ctx.thread_id)
                ctx.failed(name, label, error)
    return f"This part didn't work: “{label}”. It was tried twice. Say in a few words what you couldn't read, then answer with everything else you have.", True, label
