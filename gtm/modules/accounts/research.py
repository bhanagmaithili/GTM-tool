"""The AI research's playbook for an account: what it says to do, beyond the thesis it copies onto the record.

The research (app/services/icp_intelligence.py, run free of provider credits
from the record page) keeps its whole analysis in ``enrichment_cache.icp_analysis``.
The thesis, why now and Beacon angle land on the account's own fields; this
reads the rest reps act on: the opener, the approach, next steps, how long
their implementations take, who they compete with, and why it scored them.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.platform.errors import NotFound
from gtm.platform.types import UtcDatetime

# What the research writes when it found nothing.
_NOTHING = {"", "none", "none observed", "n/a", "na", "unknown", "null", "not available", "not applicable", "-", "—"}
_BULLET = re.compile(r"^\s*(?:[-•*]|\d+[.)])\s*")
_NUMBERED = re.compile(r"\s+(?=\d+[.)]\s)")


class ImplementationCycle(BaseModel):
    enterprise: str | None
    midmarket: str | None
    minimum: str | None
    drivers: list[str] = Field(description="What makes their implementations long: data migration, compliance, …")
    reviews: str | None = Field(description="What G2, Capterra or Reddit reviews say about implementing their product.")


class AccountResearch(BaseModel):
    analyzed_at: UtcDatetime | None
    confidence: str | None
    classification: str | None
    overview: str | None
    category: str | None
    core_focus: str | None
    fit_score: float | None = Field(description="The research's ICP fit, 0-10.")
    fit_why: str | None
    intent_score: float | None = Field(description="The research's read of intent, 0-10.")
    intent_why: str | None
    opener: str | None = Field(description="A first line for outreach.")
    approach: str | None = Field(description="Who to contact first, what to say, which channels.")
    next_steps: list[str]
    competitors: list[str]
    implementation: ImplementationCycle | None


def _text(value: Any) -> str | None:
    if isinstance(value, list):
        value = "; ".join(str(item) for item in value if item)
    text = str(value).strip() if value is not None and not isinstance(value, dict) else ""
    return None if text.lower().rstrip(".") in _NOTHING else text


def _items(value: Any, limit: int = 8) -> list[str]:
    """A list from a list, or from a string of lines or "1. … 2. …"."""
    if isinstance(value, str):
        raw = [line for line in value.splitlines() if line.strip()]
        if len(raw) == 1:
            raw = _NUMBERED.split(raw[0])
    elif isinstance(value, list):
        raw = [item.get("name") or item.get("title") if isinstance(item, dict) else item for item in value]
    else:
        return []
    items = [_text(_BULLET.sub("", str(item))) for item in raw if item]
    return [item for item in items if item][:limit]


def _score(value: Any) -> float | None:
    try:
        score = float(value)
    except (TypeError, ValueError):
        return None
    return score if 0 <= score <= 10 else None


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _implementation(value: Any) -> ImplementationCycle | None:
    if not isinstance(value, dict):
        return None
    cycle = ImplementationCycle(
        enterprise=_text(value.get("enterprise")),
        midmarket=_text(value.get("midmarket")),
        minimum=_text(value.get("minimum")),
        drivers=_items(value.get("key_drivers")),
        reviews=_text(value.get("review_signals")),
    )
    return cycle if any((cycle.enterprise, cycle.midmarket, cycle.minimum, cycle.drivers, cycle.reviews)) else None


def playbook(entry: Any) -> AccountResearch | None:
    """The playbook from a cached analysis (with or without its ``data`` wrapper); None when it holds nothing to act on."""
    if not isinstance(entry, dict):
        return None
    data = entry.get("data") if isinstance(entry.get("data"), dict) else entry
    research = AccountResearch(
        analyzed_at=_when(entry.get("analyzed_at")),
        confidence=_text(data.get("confidence")),
        classification=_text(data.get("classification")),
        overview=_text(data.get("company_overview")),
        category=_text(data.get("category")),
        core_focus=_text(data.get("core_focus")),
        fit_score=_score(data.get("icp_fit_score")),
        fit_why=_text(data.get("icp_why")),
        intent_score=_score(data.get("intent_score")),
        intent_why=_text(data.get("intent_why")),
        opener=_text(data.get("conversation_starter")),
        approach=_text(data.get("recommended_outreach_strategy")),
        next_steps=_items(data.get("next_steps"), limit=5),
        competitors=_items(data.get("competitive_landscape")),
        implementation=_implementation(data.get("implementation_cycle")),
    )
    useful = (research.opener, research.approach, research.next_steps, research.competitors, research.implementation, research.fit_why, research.intent_why)
    return research if any(useful) else None


async def account_research(session: AsyncSession, account_id: uuid.UUID) -> AccountResearch | None:
    row = (
        await session.execute(
            select(AccountRecord.id, AccountRecord.enrichment_cache["icp_analysis"]).where(
                AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None)
            )
        )
    ).first()
    if row is None:
        raise NotFound("This account doesn't exist or was deleted.")
    return playbook(row[1])
