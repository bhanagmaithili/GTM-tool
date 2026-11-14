"""The note a rep leaves when a deal moves into a stage that needs one (spec section 11).

The stage rules' ``needs_note`` flag says which stages. Moves by agents and imports don't pass through here: they're
exempt, and the stage history logs them as it logs every move. The reason is the deal's one reason list, close reasons,
plus "Deal won" for a win, so nobody is asked why twice.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Date, DateTime, ForeignKey, String, Text, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.deals import partner_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.vocabulary import CLOSE_REASONS, ENTITY
from gtm.modules.sourcing.models import CommentAudioRecord
from gtm.platform import picklists, workspace
from gtm.platform.db import Base
from gtm.platform.errors import NotFound, Unprocessable

MIN_NOTE_CHARS = 30
DEAL_WON = "deal_won"
# The stages a win is recorded at: Sales' Closed won, and the partner pipeline's Signed (gtm.modules.deals.partner_stages).
WON_STAGES = ("closed_won", "p_signed")
LOST_TO_COMPETITOR = "lost_to_competitor"
NOTES_FOR_AGENTS = 5
KeepWatching = Literal["yes", "no", "until"]
# A recording this old with no words never got transcribed: the worker lost it.
_TRANSCRIPT_GIVES_UP_AFTER = timedelta(hours=2)


class StageNoteRecord(Base):
    __tablename__ = "deal_stage_note"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deals.id", ondelete="CASCADE"))
    from_stage: Mapped[str | None] = mapped_column(String)
    to_stage: Mapped[str] = mapped_column(String)
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)
    audio_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sourcing_comment_audio.id", ondelete="SET NULL"))
    transcript_status: Mapped[str | None] = mapped_column(String(8))
    transcript_error: Mapped[str | None] = mapped_column(Text)
    reason_category: Mapped[str] = mapped_column(String)
    competitor: Mapped[str | None] = mapped_column(String)
    keep_watching: Mapped[str] = mapped_column(String(8))
    watch_until: Mapped[date | None] = mapped_column(Date)
    reengage_trigger: Mapped[str | None] = mapped_column(Text)
    # rep, or agent when the deal cycle moved it (spec 33.3).
    moved_by: Mapped[str] = mapped_column(String(8), default="rep")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class StageNoteIn(BaseModel):
    """What the stage-change dialog sends."""

    model_config = ConfigDict(extra="ignore")

    note: str | None = Field(default=None, max_length=10_000)
    audio_id: uuid.UUID | None = None
    reason_category: str | None = None
    competitor: str | None = Field(default=None, max_length=200)
    keep_watching: KeepWatching | None = None
    watch_until: date | None = None
    reengage_trigger: str | None = Field(default=None, max_length=2_000)


def _clean(value: str | None) -> str | None:
    return (value or "").strip() or None


async def stages_needing_note(session: AsyncSession) -> frozenset[str]:
    rules = await partner_stages.own_rules(session, await picklists.options(session, ENTITY, "stage_rules"), workspace.current(session))
    return picklists.with_flag(rules, "needs_note")


def reasons() -> frozenset[str]:
    return frozenset(option.value for option in CLOSE_REASONS) | {DEAL_WON}


async def check(session: AsyncSession, user_id: uuid.UUID, to_stage: str, given: StageNoteIn | None, today: date) -> StageNoteIn | None:
    """A move's note, tidied, or None when the stage needs none and none came. Refuses what's missing before anything is saved."""
    if given is None:
        if to_stage in await stages_needing_note(session):
            raise Unprocessable("Moving a deal to this stage needs a note, a reason and whether to keep watching it.")
        return None
    note, reason, competitor, trigger = _clean(given.note), _clean(given.reason_category), _clean(given.competitor), _clean(given.reengage_trigger)
    if given.audio_id is None and len(note or "") < MIN_NOTE_CHARS:
        raise Unprocessable(f"Say what happened and why the deal is moving, in at least {MIN_NOTE_CHARS} characters, or record it.")
    if given.audio_id is not None:
        owner = await session.scalar(select(CommentAudioRecord.uploaded_by_id).where(CommentAudioRecord.id == given.audio_id))
        if owner != user_id:
            raise Unprocessable("That recording isn't yours, or it's gone. Record it again.")
    if reason not in reasons() or (reason == DEAL_WON and to_stage not in WON_STAGES):
        raise Unprocessable("Pick a reason for the move.")
    if reason == LOST_TO_COMPETITOR and not competitor:
        raise Unprocessable("Say which competitor it was lost to.")
    if given.keep_watching is None:
        raise Unprocessable("Say whether to keep watching this deal for intent.")
    if given.keep_watching == "until" and (given.watch_until is None or given.watch_until <= today):
        raise Unprocessable("Pick a day in the future to stop watching.")
    return StageNoteIn(
        note=note, audio_id=given.audio_id, reason_category=reason, competitor=competitor if reason == LOST_TO_COMPETITOR else None, keep_watching=given.keep_watching,
        watch_until=given.watch_until if given.keep_watching == "until" else None, reengage_trigger=trigger,
    )  # fmt: skip


def close_reason_of(given: StageNoteIn) -> tuple[str | None, str | None]:
    """What the note means for the deal's close reason. A win needs no reason of its own, and the note is the detail."""
    return (None if given.reason_category == DEAL_WON else given.reason_category), given.note


def add(session: AsyncSession, deal_id: uuid.UUID, from_stage: str | None, to_stage: str, author_id: uuid.UUID | None, given: StageNoteIn, at: datetime, *, moved_by: str = "rep") -> None:
    session.add(StageNoteRecord(
        id=uuid.uuid4(), deal_id=deal_id, from_stage=from_stage, to_stage=to_stage, author_id=author_id, moved_by=moved_by, note=given.note, audio_id=given.audio_id, transcript_status="pending" if given.audio_id else None,
        reason_category=given.reason_category or "other", competitor=given.competitor, keep_watching=given.keep_watching or "yes", watch_until=given.watch_until, reengage_trigger=given.reengage_trigger, created_at=at,
    ))  # fmt: skip


async def finish_transcript(session: AsyncSession, audio_id: uuid.UUID, text: str | None, error: str | None) -> int:
    """Put the words on every note this recording backs (a bulk move shares one), beside anything typed. The recording stays either way."""
    said = (text or "").strip()
    notes = (await session.scalars(select(StageNoteRecord).where(StageNoteRecord.audio_id == audio_id, StageNoteRecord.transcript_status == "pending"))).all()
    for found in notes:
        if said:
            found.note, found.transcript_status = f"{found.note}\n\n{said}" if found.note else said, "done"
        else:
            found.transcript_status, found.transcript_error = "failed", error or "No speech was heard in this recording."
    await session.commit()
    return len(notes)


async def fail_stale_transcripts(session: AsyncSession, now: datetime) -> None:
    stale = (await session.scalars(select(StageNoteRecord.audio_id).where(StageNoteRecord.transcript_status == "pending", StageNoteRecord.created_at < now - _TRANSCRIPT_GIVES_UP_AFTER).distinct())).all()
    for audio_id in stale:
        await finish_transcript(session, audio_id, None, "Transcription didn't finish. The recording is kept.")


async def latest_for_deals(session: AsyncSession, deal_ids: list[uuid.UUID]) -> dict[uuid.UUID, StageNoteRecord]:
    """Each deal's newest note, for the card's tooltip."""
    if not deal_ids:
        return {}
    rows = await session.scalars(select(StageNoteRecord).where(StageNoteRecord.deal_id.in_(deal_ids)).distinct(StageNoteRecord.deal_id).order_by(StageNoteRecord.deal_id, StageNoteRecord.created_at.desc()))
    return {row.deal_id: row for row in rows.all()}


async def for_deal(session: AsyncSession, deal_id: uuid.UUID) -> list[StageNoteRecord]:
    return list((await session.scalars(select(StageNoteRecord).where(StageNoteRecord.deal_id == deal_id).order_by(StageNoteRecord.created_at.desc()))).all())


async def for_agents(session: AsyncSession, company_ids: set[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """The latest notes on each company's deals, as agents are told them (spec section 11)."""
    if not company_ids:
        return {}
    rows = await session.execute(
        select(StageNoteRecord, DealRecord.company_id).join(DealRecord, DealRecord.id == StageNoteRecord.deal_id)
        .where(DealRecord.company_id.in_(company_ids), DealRecord.deleted_at.is_(None)).order_by(StageNoteRecord.created_at.desc())
    )  # fmt: skip
    found: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for note, company_id in rows.all():
        items = found.setdefault(company_id, [])
        if len(items) < NOTES_FOR_AGENTS:
            items.append({
                "to_stage": note.to_stage, "date": note.created_at.date().isoformat(), "reason_category": note.reason_category, "competitor": note.competitor, "note": note.note,
                "keep_watching": note.keep_watching, "watch_until": note.watch_until.isoformat() if note.watch_until else None, "reengage_trigger": note.reengage_trigger,
            })  # fmt: skip
    return found


async def audio_of(session: AsyncSession, note_id: uuid.UUID) -> tuple[str, bytes]:
    found = (await session.execute(
        select(CommentAudioRecord.content_type, CommentAudioRecord.data).join(StageNoteRecord, StageNoteRecord.audio_id == CommentAudioRecord.id).where(StageNoteRecord.id == note_id)
    )).first()  # fmt: skip
    if found is None:
        raise NotFound("This note has no recording.")
    return found[0], found[1]


async def set_watching(session: AsyncSession, deal: DealRecord, keep: KeepWatching, until: date | None, today: date) -> None:
    """A person changes their mind about tracking a deal, without moving it."""
    if keep == "until" and (until is None or until <= today):
        raise Unprocessable("Pick a day in the future to stop watching.")
    deal.keep_watching, deal.watch_until = keep, until if keep == "until" else None
    await session.commit()
