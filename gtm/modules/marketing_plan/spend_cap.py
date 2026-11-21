"""The admin "New-flow agent spend cap" row on the Channel types screen (next to the content Limits): a daily budget in US dollars, DEFAULT 0 = no real agent call from a new-flow run.

The value lives in the ONE existing workspace settings key ``content_agent_spend_cap`` (the event_sweeps map, no table, no migration) that ``content_sequences.agent_spend`` reads and enforces on the server; this module
only reads and writes it, and checks a new value with the reader's own ``cap_problem``. Marketing admins only (the routes depend on MarketingAdmin). Nothing is sent, posted or spent here.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import agent_spend
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Unprocessable


class SpendCap(BaseModel):
    cap_usd: float = Field(description="The daily budget for real agent runs from new-flow channels, in US dollars. 0 means none is allowed.")
    default_cap_usd: float
    overridden: bool = Field(description="True when an admin has set the cap; false when the default (0) is in force.")
    estimate_usd: float = Field(description="What one real agent run is counted at when Studio sends no dollar figure (a conservative estimate).")
    counted_today_usd: float = Field(description="What new-flow real agent runs started today (IST) are counted at so far.")


class SpendCapBody(BaseModel):
    cap_usd: float


async def read(session: AsyncSession, now: datetime) -> SpendCap:
    cap, estimate, overridden = await agent_spend.read(session)
    return SpendCap(cap_usd=cap, default_cap_usd=agent_spend.DEFAULT_CAP_USD, overridden=overridden, estimate_usd=estimate, counted_today_usd=await agent_spend.spent_today(session, now, estimate))


async def _write(session: AsyncSession, value: dict | None) -> None:
    row = await load_settings(session)
    settings = {k: v for k, v in (row.event_sweeps or {}).items() if k != agent_spend.KEY}
    row.event_sweeps = {**settings, **({agent_spend.KEY: value} if value else {})}
    await session.flush()


async def save(session: AsyncSession, body: SpendCapBody, now: datetime) -> SpendCap:
    if (why := agent_spend.cap_problem(body.cap_usd)) is not None:
        raise Unprocessable(why)
    stored = ((await load_settings(session)).event_sweeps or {}).get(agent_spend.KEY)
    await _write(session, {**(stored if isinstance(stored, dict) else {}), "daily_usd": round(body.cap_usd, 2)})
    return await read(session, now)


async def reset(session: AsyncSession, now: datetime) -> SpendCap:
    """Reset to default: the cap is back to 0 (no real agent call). A stored per-run estimate stays."""
    stored = ((await load_settings(session)).event_sweeps or {}).get(agent_spend.KEY)
    kept = {k: v for k, v in stored.items() if k != "daily_usd"} if isinstance(stored, dict) else {}
    await _write(session, kept or None)
    return await read(session, now)
