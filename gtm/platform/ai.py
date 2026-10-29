"""The AI gateway: the Claude client, model prices, and one log row per model call.

Every model call in gtm goes through here, so model ids come from config, cost is
worked out one way, and spend shows per person and feature in ``ai_calls``. Paid web
calls research makes for the model (searches through treg) are logged there too.
Calls happen only when someone asks for them; nothing here runs on a schedule.
"""
from __future__ import annotations

import uuid
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Any

import anthropic
from fastapi import Depends
from sqlalchemy import BigInteger, DateTime, Integer, Numeric, String, Text, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.config import get_settings
from gtm.platform.db import Base

# USD per million tokens: input, output, cache read, cache write (5-minute cache).
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-sonnet-5-5": (2.0, 10.0, 0.20, 2.5),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-opus-5": (5.0, 25.0, 0.50, 6.25),
    "claude-sonnet-5": (2.0, 10.0, 0.20, 2.5),
    "claude-opus-4-8": (5.0, 25.0, 0.50, 6.25),
    "claude-opus-4-6": (5.0, 25.0, 0.50, 6.25),
    "claude-sonnet-4-6": (3.0, 15.0, 0.30, 3.75),
    "claude-haiku-4-5": (1.0, 5.0, 0.10, 1.25),
}
# Models whose every rate goes up when a prompt (input, cache reads and writes) is longer than this: (tokens, multiplier).
LONG_PROMPT: dict[str, tuple[int, int]] = {"claude-haiku-5-5": (100_000, 5)}


def _price(model: str) -> tuple[float, float, float, float]:
    """A model's prices; dated ids ("claude-haiku-4-5-20251001") use their family's."""
    for known, price in PRICES.items():
        if model == known or model.startswith(f"{known}-"):
            return price
    return PRICES.get(get_settings().zippy_model) or PRICES["claude-opus-5-5"]


class AiCall(Base):
    __tablename__ = "ai_calls"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    feature: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(64))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 5), default=Decimal(0))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(24))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[Any] = mapped_column(DateTime(timezone=True), server_default=func.now())


@lru_cache
def _client(key: str) -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=key, max_retries=2, timeout=anthropic.Timeout(120.0, connect=10.0))


def claude_client() -> anthropic.AsyncAnthropic | None:
    """The Claude client, or None when no key is configured. A dependency, so tests can swap it."""
    settings = get_settings()
    key = settings.anthropic_api_key or settings.claude_api_key
    return _client(key) if key else None


Claude = Annotated[anthropic.AsyncAnthropic | None, Depends(claude_client)]


def _tokens(usage: Any) -> tuple[int, int, int, int]:
    read = getattr(usage, "cache_read_input_tokens", None) or 0
    write = getattr(usage, "cache_creation_input_tokens", None) or 0
    return (getattr(usage, "input_tokens", 0) or 0), (getattr(usage, "output_tokens", 0) or 0), read, write


# Web search is billed per search on top of tokens: $10 per 1,000.
SEARCH_USD = 0.01


def cost(model: str, usage: Any) -> Decimal:
    """What a call cost in USD, from its usage (its web searches included); unknown models are priced as the default model."""
    price = _price(model)
    tokens = _tokens(usage)
    for known, (limit, factor) in LONG_PROMPT.items():
        if (model == known or model.startswith(f"{known}-")) and tokens[0] + tokens[2] + tokens[3] > limit:
            price = tuple(rate * factor for rate in price)
    total = sum(count * rate for count, rate in zip(tokens, price, strict=True))
    searches = getattr(getattr(usage, "server_tool_use", None), "web_search_requests", None) or 0
    return Decimal(str(round(total / 1_000_000 + searches * SEARCH_USD, 5)))


def log_call(
    session: AsyncSession, *, user_id: uuid.UUID | None, feature: str, model: str, usage: Any, latency_ms: int | None, outcome: str,
    error: str | None = None,
) -> Decimal:  # fmt: skip
    """Add one ``ai_calls`` row to the session (the caller commits) and return the call's cost."""
    spent = cost(model, usage) if usage is not None else Decimal(0)
    inp, out, read, write = _tokens(usage) if usage is not None else (0, 0, 0, 0)
    session.add(AiCall(user_id=user_id, feature=feature, model=model, input_tokens=inp, output_tokens=out, cache_read_tokens=read,
                       cache_write_tokens=write, cost_usd=spent, latency_ms=latency_ms, outcome=outcome, error=error))  # fmt: skip
    return spent


def log_spend(session: AsyncSession, *, user_id: uuid.UUID | None, feature: str, service: str, cost: Decimal, latency_ms: int | None, outcome: str) -> Decimal:
    """Add one ``ai_calls`` row for a paid call that isn't a model call (research's web searches through treg): its cost, no
    tokens. ``service`` goes where a model id would ("treg:serper.web.search"), so spend counts toward the same allowance."""
    session.add(AiCall(user_id=user_id, feature=feature, model=service, cost_usd=cost, latency_ms=latency_ms, outcome=outcome))
    return cost


async def spent_this_month(session: AsyncSession, user_id: uuid.UUID, feature: str) -> Decimal:
    """What someone's calls for a feature (and its variants, e.g. "zippy.meeting_prep") cost this calendar month."""
    since = func.date_trunc("month", func.now())
    total = await session.scalar(
        select(func.coalesce(func.sum(AiCall.cost_usd), 0)).where(
            AiCall.user_id == user_id, (AiCall.feature == feature) | AiCall.feature.startswith(f"{feature}."), AiCall.created_at >= since
        )
    )
    return Decimal(total or 0)
