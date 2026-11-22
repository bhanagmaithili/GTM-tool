"""A paid Studio answer that arrives AFTER the CRM stopped waiting (the 30-minute sweeper had already failed the run) is kept, never dropped, and shown plainly as late.

``agent.finish`` stamps ``ingested_at`` when the sweeper fails a run and then ignores every later answer for it (it returns before landing anything), so a good late draft used to be lost while the Studio run read "succeeded".
``reopen`` clears that stamp BEFORE the answer is taken in, only for a content-agent run that had timed out and only for a succeeded answer; ``agent.finish`` then lands the draft as it would on time. ``note`` runs after it and says on
the piece (and on the run's message) that the draft came late. Nothing here sends, posts, retries or spends. A late FAILED answer changes nothing (there is no draft to keep).
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content_sequences import agent_binding
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.sourcing.models import StudioRunRecord

IST = ZoneInfo("Asia/Kolkata")
LATE_STATES = ("no_result", "failed_to_start")


def is_content_agent(studio: StudioRunRecord) -> bool:
    return studio.job_slot.startswith(agent_binding.SLOT_PREFIX) and isinstance((studio.request or {}).get("content_run_id"), str)


def reopen(studio: StudioRunRecord, status: str) -> bool:
    """True when this answer is a late success for a run the sweeper already closed: its stamp is cleared so the draft can land."""
    if status == "succeeded" and studio.status in LATE_STATES and studio.ingested_at is not None and is_content_agent(studio):
        studio.ingested_at = None
        return True
    return False


def _ist(moment: datetime | None) -> str:
    return moment.replace(tzinfo=timezone.utc).astimezone(IST).strftime("%H:%M") if moment else "an earlier time"


async def note(session: AsyncSession, studio: StudioRunRecord, gave_up: datetime | None, now: datetime) -> None:
    """Say on the piece and the run that the draft came late (the CRM stopped waiting at ``gave_up``)."""
    run = await session.get(Run, studio.request["content_run_id"])
    if run is None:
        return
    said = f"This draft arrived late: Studio answered at {_ist(now)} IST, after the CRM stopped waiting at {_ist(gave_up)} IST. It is kept here. A Draft task may already have been made for a person; the draft below can be used instead."
    if run.agent_state == "drafted":
        run.agent_message = f"Late draft: {said}"
    if run.piece_id is not None:
        session.add(PieceEvent(piece_id=run.piece_id, kind="comment", by_id=None, body=said, created_at=now))
