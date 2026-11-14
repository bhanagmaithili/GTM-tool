"""Settings → Outreach → Reply tone read: the on/off switch, a status line, and the one-time read of the last 60 days (a preview first, then "Run it").

The preview reads a few replies for real (a small model call each, nothing stored) and prices the rest; "Run it" only queues the 60 days, which the
minute step then reads under the same caps as new replies (``reply_tone.run``). Admins only.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import reply_tone
from gtm.modules.outreach import settings as outreach_settings
from gtm.platform import ai
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Forbidden

SAMPLE = 20
# What one read uses, from the production calls so far: the prompt and a short reply, a few hundred tokens.
READ_USAGE = SimpleNamespace(input_tokens=450, output_tokens=40, cache_read_input_tokens=0, cache_creation_input_tokens=0)

_COUNT = text("""
SELECT count(*) FROM activities a
JOIN LATERAL (SELECT id FROM enrollments WHERE contact_id = a.contact_id AND replied_at IS NOT NULL AND reply_outcome IS NULL ORDER BY replied_at DESC LIMIT 1) e ON true
WHERE a.metadata->>'event_type' = 'reply_received' AND a.created_at >= :since AND a.content IS NOT NULL AND a.metadata->>'reply_tone_by' IS NULL
""")
_FIRST = text("""
SELECT a.content, a.created_at, c.first_name || ' ' || c.last_name AS person, s.name AS campaign
FROM activities a
JOIN contacts c ON c.id = a.contact_id
JOIN LATERAL (SELECT sequence_id FROM enrollments WHERE contact_id = a.contact_id AND replied_at IS NOT NULL AND reply_outcome IS NULL ORDER BY replied_at DESC LIMIT 1) e ON true
JOIN sequences s ON s.id = e.sequence_id
WHERE a.metadata->>'event_type' = 'reply_received' AND a.created_at >= :since AND a.content IS NOT NULL AND a.metadata->>'reply_tone_by' IS NULL
ORDER BY a.created_at DESC LIMIT :n
""")


class ToneStatus(BaseModel):
    on: bool
    can_edit: bool
    cap_per_hour: int
    per_pass: int
    reads_24h: int
    waiting: int
    last_read_at: datetime | None
    backfill_queued: bool
    note: str | None


class ToneSwitch(BaseModel):
    on: bool


class SampleRead(BaseModel):
    campaign: str
    person: str
    replied_on: str
    reply: str
    tone: str
    sure: str | None
    why: str | None


class ToneBackfillPreview(BaseModel):
    days: int
    replies: int
    read_now: int
    estimated_cost_usd: float
    per_read_usd: float
    samples: list[SampleRead]
    note: str | None


def _since(now: datetime, days: int) -> datetime:
    return now - timedelta(days=days)


async def _note(session: AsyncSession) -> str | None:
    if ai.claude_client() is None:
        return "AI isn't set up here, so nothing can be read."
    return await ai.workspace_blocked(session)


async def status(session: AsyncSession, actor: Actor, now: datetime) -> ToneStatus:
    state = await outreach_settings.state_of(session)
    day_ago = func.now() - timedelta(hours=24)
    reads = await session.scalar(select(func.count()).select_from(ai.AiCall).where(ai.AiCall.feature == reply_tone.FEATURE, ai.AiCall.outcome == "ok", ai.AiCall.created_at >= day_ago)) or 0
    last = await session.scalar(select(func.max(ai.AiCall.created_at)).where(ai.AiCall.feature == reply_tone.FEATURE, ai.AiCall.outcome == "ok"))
    days = reply_tone.LOOKBACK_DAYS if state.get(reply_tone.BACKFILL) else reply_tone.NEW_DAYS
    waiting = await session.scalar(_COUNT, {"since": _since(now, days)}) or 0
    return ToneStatus(on=bool(state.get(reply_tone.SWITCH)), can_edit=actor.is_admin, cap_per_hour=reply_tone.HOURLY_CAP, per_pass=reply_tone.BATCH, reads_24h=reads, waiting=waiting, last_read_at=last, backfill_queued=bool(state.get(reply_tone.BACKFILL)), note=await _note(session))


async def switch(session: AsyncSession, actor: Actor, on: bool, now: datetime) -> ToneStatus:
    if not actor.is_admin:
        raise Forbidden("Only an admin can switch the reply tone read.")
    await reply_tone.set_on(session, on)
    await session.commit()
    return await status(session, actor, now)


async def preview(session: AsyncSession, actor: Actor, now: datetime, reader=reply_tone.read) -> ToneBackfillPreview:
    """What reading the last 60 days would do. Reads up to SAMPLE replies for real, stores nothing (not even their usage rows)."""
    if not actor.is_admin:
        raise Forbidden("Only an admin can read the last 60 days.")
    since = _since(now, reply_tone.LOOKBACK_DAYS)
    total = await session.scalar(_COUNT, {"since": since}) or 0
    per = float(ai.cost(get_settings().reply_tone_model, READ_USAGE))
    samples = []
    for row in (await session.execute(_FIRST, {"since": since, "n": SAMPLE})).all():
        found = await reader(session, row.content)
        samples.append(SampleRead(campaign=row.campaign, person=row.person, replied_on=row.created_at.strftime("%Y-%m-%d"), reply=row.content[:500], tone=found.outcome if found else "not read", sure=found.confidence if found else None, why=found.why if found else None))
    await session.rollback()
    note = await _note(session)
    return ToneBackfillPreview(days=reply_tone.LOOKBACK_DAYS, replies=total, read_now=len(samples), estimated_cost_usd=round(per * total, 2), per_read_usd=round(per, 5), samples=samples, note=note)


async def run_backfill(session: AsyncSession, actor: Actor, now: datetime) -> ToneStatus:
    """Queues the last 60 days. The minute step reads them at the usual caps, and only while the switch is on."""
    if not actor.is_admin:
        raise Forbidden("Only an admin can read the last 60 days.")
    await outreach_settings.save_state(session, {reply_tone.BACKFILL: True})
    await session.commit()
    return await status(session, actor, now)
