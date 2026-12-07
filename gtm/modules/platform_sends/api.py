"""Send to platforms API. Everyone in Marketing reads; building, holding a row back and sending are for the people named for it (and marketing admins). Nothing is sent until someone clicks Send."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.lead_scoring import access
from gtm.modules.marketing_plan.access import MarketingAdmin, is_marketing_admin
from gtm.modules.platform_sends import feedback, mapping, service
from gtm.modules.platform_sends.models import PlatformEventRecord as Event
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/platform-sends", tags=["platform-sends"])
Status = Literal["pending", "held", "sent", "failed", "skipped"]


class PlatformSummary(BaseModel):
    key: str
    label: str
    connected: bool
    counts: dict[str, int]


class Summary(BaseModel):
    platforms: list[PlatformSummary]
    can_send: bool


class Row(BaseModel):
    id: uuid.UUID
    platform: str
    person: str
    company: str | None
    stage: str
    stage_label: str
    event_time: datetime
    value: Decimal
    currency: str
    identifier_kind: str | None
    identifier: str = Field(description="Shortened: the full click ID or hash is never shown.")
    status: Status
    reason: str | None
    attempts: int
    sent_at: datetime | None


class Rows(BaseModel):
    items: list[Row]


class Held(BaseModel):
    held: bool


class Built(BaseModel):
    added: int


class Sent(BaseModel):
    platform: str
    sent: int
    failed: int
    skipped: int
    connected: bool


@router.get("/summary", response_model=Summary)
async def summary(session: DbSession, actor: access.MarketingReader) -> Summary:
    found = await service.counts(session)
    return Summary(platforms=[PlatformSummary(key=k, label=label, connected=k in service.SENDERS, counts=found[k]) for k, label in service.PLATFORMS.items()], can_send=await access.may(session, actor, "send"))


async def _load(session: DbSession, platform: str, status: Status | None = None, limit: int = 300, row_id: uuid.UUID | None = None) -> list[Row]:
    query = select(Event, Lead).join(Lead, Lead.id == Event.lead_id).where(Event.platform == platform)
    if status:
        query = query.where(Event.status == status)
    if row_id:
        query = query.where(Event.id == row_id)
    found = (await session.execute(query.order_by(Event.event_time).limit(limit))).all()
    return [Row(
        id=e.id, platform=e.platform, person=" ".join(x for x in (l.first_name, l.last_name) if x) or l.email or "Unknown", company=l.company_name, stage=e.stage, stage_label=service.STAGES.get(e.stage, e.stage), event_time=e.event_time, value=e.value,
        currency=e.currency, identifier_kind=e.identifier_kind, identifier=service.mask(e.identifier), status=e.status, reason=e.reason, attempts=e.attempts, sent_at=e.sent_at,
    ) for e, l in found]  # fmt: skip


@router.get("/rows", response_model=Rows)
async def rows(session: DbSession, _: access.MarketingReader, platform: str = Query(...), status: Status | None = None, limit: int = Query(300, ge=1, le=1000)) -> Rows:
    """The events of one platform, oldest first (what a person reviews before sending)."""
    return Rows(items=await _load(session, platform, status, limit))


@router.post("/build", response_model=Built)
async def build(session: DbSession, actor: access.MarketingReader) -> Built:
    """Make the rows for the stages people have reached since the last build. The same pass runs each morning at 09:00 IST; it sends nothing."""
    await access.require(session, actor, "send")
    added = await service.build(session, utc_now_naive())
    await session.commit()
    return Built(added=added)


@router.put("/rows/{row_id}/hold", response_model=Row)
async def hold(row_id: uuid.UUID, body: Held, session: DbSession, actor: access.MarketingReader) -> Row:
    """Hold a row back from the next send (untick it), or put it back."""
    await access.require(session, actor, "send")
    await service.hold(session, row_id, body.held)
    await session.commit()
    platform = (await session.get(Event, row_id)).platform
    return (await _load(session, platform, row_id=row_id))[0]


@router.post("/platforms/{platform}/send", response_model=Sent)
async def send(platform: str, session: DbSession, actor: access.MarketingReader) -> Sent:
    """Send the platform's pending and failed rows that are not held back: one click per platform. A platform that is not connected fails the rows with the reason and keeps them."""
    await access.require(session, actor, "send")
    out = await service.send(session, actor, platform, utc_now_naive())
    await session.commit()
    return Sent(**out)


class MappingIn(BaseModel):
    values: dict[str, Decimal] = Field(description="What an MQL and an SQL event is worth, in US dollars.")
    deal_stage: dict[str, Literal["sql", "opportunity", "closed_won"]] = Field(description="Which deal stage makes which event.")
    windows: dict[str, int] = Field(description="How many days old an event may be when it is sent, per platform.")


class StageChoice(BaseModel):
    id: str
    label: str


class MappingView(BaseModel):
    values: dict[str, Decimal]
    deal_stage: dict[str, str]
    windows: dict[str, int]
    stages: list[StageChoice] = Field(description="The deal stages a person can pick from, in pipeline order.")
    events: dict[str, str] = Field(description="Event key to its name.")
    platforms: dict[str, str]
    defaults: MappingIn
    changed: bool
    saved_by: str | None = None
    saved_at: str | None = None
    can_edit: bool = False


def _view(found: mapping.Mapping, actor_can: bool) -> MappingView:
    return MappingView(
        values=found.values, deal_stage=found.deal_stage, windows=found.windows, stages=[StageChoice(id=k, label=v.title()) for k, v in mapping.STAGE_IDS.items()], events={k: service.STAGES[k] for k in ("mql", *mapping.EVENTS)}, platforms=service.PLATFORMS,
        defaults=MappingIn(values=mapping.DEFAULT_VALUES, deal_stage=mapping.DEFAULT_DEAL_STAGE, windows=mapping.DEFAULT_WINDOWS), changed=found.changed, saved_by=found.saved_by, saved_at=found.saved_at, can_edit=actor_can,
    )


@router.get("/mapping", response_model=MappingView)
async def get_mapping(session: DbSession, actor: access.MarketingReader) -> MappingView:
    """What each event is worth, which deal stage makes it and how old it may be when sent. Everyone in Marketing reads; a marketing admin edits."""
    return _view(await mapping.load(session), is_marketing_admin(actor))


@router.put("/mapping", response_model=MappingView)
async def put_mapping(body: MappingIn, session: DbSession, actor: MarketingAdmin) -> MappingView:
    """Save the mapping (marketing admins). It changes the rows built from now on; rows already built keep their value, and nothing is sent."""
    saved = await mapping.save(session, {"values": {k: str(v) for k, v in body.values.items()}, "deal_stage": body.deal_stage, "windows": body.windows}, actor.name, utc_now_naive())
    await session.commit()
    return _view(saved, True)


@router.post("/mapping/reset", response_model=MappingView)
async def reset_mapping(session: DbSession, _: MarketingAdmin) -> MappingView:
    """Back to the Demand gen flow's own values."""
    found = await mapping.reset(session)
    await session.commit()
    return _view(found, True)


class PlatformFeedback(BaseModel):
    key: str
    label: str
    connected: bool
    built: int = Field(description="Events built in the week (by the day the person reached the stage, or the day the batch was built).")
    sent: int = Field(description="Events sent in the week.")
    failed: int = Field(description="Events failed and still waiting for a retry, whatever the week.")
    waiting: int = Field(description="Events built more than two days ago and not sent, whatever the week.")
    accepted: int | None = Field(None, description="Blank until the platform reports what it accepted.")
    matched: int | None = Field(None, description="Blank until the platform reports what it matched.")
    platform_conversions: Decimal | None = Field(None, description="The platform's own conversions in the week, from the uploaded exports; blank where there is no export for the platform.")
    crm_mqls: int = Field(description="MQL events of the week built for this platform.")


class FeedbackGap(BaseModel):
    title: str
    detail: str
    link: str


class Feedback(BaseModel):
    week_start: str
    week_end: str
    platforms: list[PlatformFeedback]
    budget: dict[str, int] = Field(description="Budget changes approved in the week, done in the week, and approved but not done after three days.")
    pushed: dict[str, int] = Field(description="Pushed to sales in the week, how many an SDR accepted, sent back, and how many reached SQL.")
    gaps: list[FeedbackGap]
    checked_at: str


@router.get("/feedback", response_model=Feedback)
async def get_events_feedback(session: DbSession, _: access.MarketingReader, week: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="Any day of the Indian week to check; the last full week when left out.")) -> Feedback:
    """The Monday check: last week's events, budget changes and pushes to sales, and the gaps in them."""
    try:
        monday = datetime.strptime(week, "%Y-%m-%d").date() if week else None
    except ValueError as error:
        raise Unprocessable("That is not a date.") from error
    return Feedback(**await feedback.report(session, utc_now_naive(), monday))
