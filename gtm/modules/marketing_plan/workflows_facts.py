"""What the channel detail's Summary reads about a channel's history and its runs: who changed it last, the next slot not yet published and the newest run that needs attention. Read only; kept apart from
workflows.py (which imports this module, never the other way round)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.models import ChannelRecord, TrailRecord
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef


async def slot_facts(session: AsyncSession, channel: ChannelRecord) -> dict[str, Any]:
    """Read only, for the Summary: the next slot not yet published and the newest run that needs attention, both worked out from the channel's runs.
    A run belongs to the channel by its own channel_key (slots of the new flow; read defensively until that column exists) or by its sequence's channel name."""
    from gtm.modules.content.models import ContentPieceRecord as Piece
    from gtm.modules.content_sequences.models import ContentRunRecord as Run, ContentSequenceRecord as Seq
    from gtm.modules.marketing_plan import program_match
    from gtm.platform.types import utc_now_naive

    key = program_match.channel_key(channel.name, loose=True)
    own_key = getattr(Run, "channel_key", None)
    rows = (await session.execute(select(Run, Seq.channel, Piece.status).outerjoin(Seq, Seq.id == Run.sequence_id).outerjoin(Piece, Piece.id == Run.piece_id)
                                  .where((Run.slot_state.is_not(None)) | (Run.agent_state == "needs_attention")))).all()
    mine = [(run, status) for run, seq_channel, status in rows if (program_match.channel_key(seq_channel, loose=True) if run.sequence_id else (getattr(run, "channel_key", None) if own_key is not None else None)) == key]
    today = utc_now_naive().date()
    upcoming = [r.publish_on for r, status in mine if r.slot_state is not None and r.publish_on and r.publish_on >= today and status != "posted"]
    problems = sorted((r for r, _ in mine if r.agent_state == "needs_attention" and r.agent_message), key=lambda r: r.created_at, reverse=True)
    return {"next_slot_on": min(upcoming) if upcoming else None, "last_problem": problems[0].agent_message if problems else None}


async def last_changed(session: AsyncSession, channel: ChannelRecord) -> dict[str, Any]:
    """The newest recorded change to this channel: who and when (a data load has no person)."""
    row = (await session.execute(select(TrailRecord.at, TrailRecord.by_user_id).where(TrailRecord.record_kind == "channel", TrailRecord.record_id == channel.id).order_by(TrailRecord.at.desc()).limit(1))).first()
    if row is None:
        return {"last_changed_by": None, "last_changed_at": None}
    user = await session.get(UserRecord, row.by_user_id) if row.by_user_id else None
    return {"last_changed_by": PersonRef(id=user.id, name=user.name) if user else None, "last_changed_at": row.at}
