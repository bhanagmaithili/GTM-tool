"""Create a content sequence from a standard template: a DRAFT with its channel set explicitly and its steps, no run, no task, nothing sent (X-5)."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.content import chains
from gtm.modules.content_sequence_templates import templates
from gtm.modules.content_sequences import service
from gtm.modules.content_sequences.models import ContentSequenceRecord as Seq
from gtm.modules.content_sequences.models import ContentStepRecord as StepRow
from gtm.modules.content_sequences.schemas import ContentSequenceDetail
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/content-sequence-templates", tags=["content"])
HEAD_LABEL = "Head approval"


class ContentTemplateStep(BaseModel):
    kind: str
    label: str
    offset_days: int


class ContentTemplateItem(BaseModel):
    key: str
    title: str
    channel: str = Field(description="The channel the sequence is made for. The create call must repeat it, so the channel is chosen on purpose.")
    piece_kind: str
    rhythm: str
    interval_days: int | None
    steps: list[ContentTemplateStep]
    note: str | None = None
    approver_ready: bool = Field(description="Whether the head-of-marketing seat is filled, so the draft can be sent for approval at once.")


class ContentTemplateCreate(BaseModel):
    channel: str = Field(min_length=1, max_length=120, description="Must equal the template's channel.")
    program: str | None = Field(None, max_length=80, description="One of the Marketing programs; the channel is checked against its channels.")
    start_date: date
    name: str | None = Field(None, max_length=200)
    owner_id: uuid.UUID | None = Field(None, description="You, when left out.")


async def head_seat(session: DbSession) -> uuid.UUID | None:
    """Whoever the admin filled the head-of-marketing seat with (the person on the stored chains' Head approval step). No name is kept in code."""
    for steps in (await chains.stored(session)).values():
        for step in steps or []:
            if step.get("label") == HEAD_LABEL and step.get("approver_id"):
                return uuid.UUID(str(step["approver_id"]))
    return None


@router.get("", response_model=list[ContentTemplateItem])
async def list_content_templates(session: DbSession, actor: CurrentActor) -> list[ContentTemplateItem]:
    service.require_marketing(actor)
    ready = await head_seat(session) is not None
    return [ContentTemplateItem(key=t.key, title=t.title, channel=t.channel, piece_kind=t.piece_kind, rhythm=t.rhythm, interval_days=t.interval_days, note=t.note, approver_ready=ready,
                                steps=[ContentTemplateStep(kind=s.kind, label=s.label, offset_days=s.offset_days) for s in t.steps]) for t in templates.ALL]  # fmt: skip


@router.post("/{key}/create", response_model=ContentSequenceDetail, status_code=201)
async def create_content_sequence_from_template(key: str, body: ContentTemplateCreate, session: DbSession, actor: CurrentActor) -> ContentSequenceDetail:
    service.require_marketing(actor)
    t = templates.BY_KEY.get(key)
    if t is None:
        raise Unprocessable("That template doesn't exist.")
    channel = body.channel.strip()
    if channel != t.channel:
        raise Unprocessable(f"This template is for the channel '{t.channel}'. Repeat it to confirm.")
    program = (body.program or "").strip() or None
    await service.check_channel(session, program, channel)
    await service.check_people(session, body.owner_id)
    name = (body.name or "").strip() or t.title
    existing = await session.scalar(select(Seq).where(Seq.name == name, Seq.channel == channel, Seq.start_date == body.start_date, Seq.piece_kind == t.piece_kind).limit(1))
    if existing is not None:
        return await service.detail(session, actor, existing, utc_now_naive().date())  # the same template on the same start date: the draft that is already there
    now = utc_now_naive()
    seq = Seq(id=uuid.uuid4(), name=name, channel=channel, program=program, piece_kind=t.piece_kind, rhythm=t.rhythm, interval_days=t.interval_days if t.rhythm == "custom" else None,
              start_date=body.start_date, status="draft", owner_id=body.owner_id or actor.user_id, approver_id=await head_seat(session), created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    session.add(seq)
    await session.flush()
    session.add_all(StepRow(id=uuid.uuid4(), sequence_id=seq.id, position=i + 1, kind=s.kind, label=s.label, offset_days=s.offset_days) for i, s in enumerate(t.steps))
    await session.commit()
    return await service.detail(session, actor, seq, now.date())
