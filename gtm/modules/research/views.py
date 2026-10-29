"""Research briefs as the API sends them."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import String, column, select, table
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.research import account_research as legacy_research
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.research import call as call_prep
from gtm.modules.research import notes, runs
from gtm.modules.research.models import ResearchBrief
from gtm.modules.research.schemas import (
    AccountResearchBrief, AccountResearchView, CallPrepBrief, CallPrepView, MeetingPrepBrief, MeetingPrepView, ResearchRun, ResearchRunRow,
    ResearchSource,
)  # fmt: skip
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive


async def run_view(session: AsyncSession, brief: ResearchBrief) -> ResearchRun:
    user = await session.get(UserRecord, brief.requested_by_id) if brief.requested_by_id else None
    status = "failed" if brief.status == "running" and not runs.running(brief) else brief.status
    error = brief.error or ("The research stopped before it finished; run it again." if status == "failed" and brief.status == "running" else None)
    return ResearchRun(id=brief.id, status=status, started_at=brief.created_at, finished_at=brief.finished_at, error=error,  # type: ignore[arg-type]
                       requested_by=PersonRef(id=user.id, name=user.name) if user else None, searches=brief.searches, cost_usd=brief.cost_usd)  # fmt: skip


def sources(brief: ResearchBrief) -> list[ResearchSource]:
    return [ResearchSource.model_validate(source) for source in brief.sources or []]


async def account(session: AsyncSession, account_id: uuid.UUID) -> AccountResearchView:
    if not await session.scalar(select(AccountRecord.id).where(AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None))):
        raise NotFound("This account doesn't exist or was deleted.")
    last = await runs.latest(session, "account", account_id=account_id)
    ready = last if last and last.status == "ready" else await runs.latest(session, "account", ready=True, account_id=account_id)
    return AccountResearchView(
        run=await run_view(session, last) if last else None,
        brief=AccountResearchBrief.model_validate(ready.content) if ready and ready.content else None,
        researched_at=ready.finished_at if ready else None,
        sources=sources(ready) if ready else [],
        legacy=None if ready else await legacy_research(session, account_id),
    )


async def call(session: AsyncSession, prospect_id: uuid.UUID) -> CallPrepView:
    if not await session.scalar(select(ProspectRecord.id).where(ProspectRecord.id == prospect_id)):
        raise NotFound("This prospect doesn't exist or was deleted.")
    last = await runs.latest(session, "call", prospect_id=prospect_id)
    ready = last if last and last.status == "ready" else await runs.latest(session, "call", ready=True, prospect_id=prospect_id)
    return CallPrepView(
        run=await run_view(session, last) if last else None,
        brief=CallPrepBrief.model_validate(ready.content) if ready and ready.content else None,
        prepared_at=ready.finished_at if ready else None,
        fresh=call_prep.fresh(ready, await call_prep.last_heard(session, prospect_id, utc_now_naive())),
        sources=sources(ready) if ready else [],
        notes=await notes.latest(session, "call", prospect_id=prospect_id),
    )


async def meeting(session: AsyncSession, meeting_id: uuid.UUID) -> MeetingPrepView:
    last = await runs.latest(session, "meeting", meeting_id=meeting_id)
    ready = last if last and last.status == "ready" else await runs.latest(session, "meeting", ready=True, meeting_id=meeting_id)
    return MeetingPrepView(
        run=await run_view(session, last) if last else None,
        brief=MeetingPrepBrief.model_validate(ready.content) if ready and ready.content else None,
        prepared_at=ready.finished_at if ready else None,
        sources=sources(ready) if ready else [],
        notes=await notes.latest(session, "meeting", meeting_id=meeting_id),
    )


KIND_LABELS = {"account": "Account research", "prospect": "Prospect research", "call": "Call prep", "meeting": "Meeting prep"}
_companies = table("companies", column("id", PgUUID), column("name", String))
_contacts = table("contacts", column("id", PgUUID), column("first_name", String), column("last_name", String))
_meetings = table("meetings", column("id", PgUUID), column("title", String))


async def audit(session: AsyncSession, since: datetime, limit: int = 100) -> list[ResearchRunRow]:
    """Every research and prep run since ``since``, newest first: who asked, for what, and what it cost."""
    rows = (await session.execute(
        select(ResearchBrief, UserRecord.name).outerjoin(UserRecord, UserRecord.id == ResearchBrief.requested_by_id)
        # AI runs only: a rep's pasted notes cost nothing.
        .where(ResearchBrief.created_at >= since, ResearchBrief.kind.in_(KIND_LABELS)).order_by(ResearchBrief.created_at.desc()).limit(limit)
    )).all()  # fmt: skip
    ids = {"account": {b.account_id for b, _ in rows if b.account_id}, "prospect": {b.prospect_id for b, _ in rows if b.prospect_id},
           "meeting": {b.meeting_id for b, _ in rows if b.meeting_id}}  # fmt: skip
    names: dict[uuid.UUID, str] = {}
    if ids["account"]:
        names.update(dict((await session.execute(select(_companies.c.id, _companies.c.name).where(_companies.c.id.in_(ids["account"])))).all()))
    if ids["prospect"]:
        for row in (await session.execute(select(_contacts).where(_contacts.c.id.in_(ids["prospect"])))).all():
            names[row.id] = " ".join(part for part in (row.first_name, row.last_name) if part) or "Unnamed prospect"
    if ids["meeting"]:
        names.update({k: v or "Meeting" for k, v in (await session.execute(select(_meetings.c.id, _meetings.c.title).where(_meetings.c.id.in_(ids["meeting"])))).all()})
    out = []
    for brief, user_name in rows:
        kind, subject_id = ("meeting", brief.meeting_id) if brief.meeting_id else ("prospect", brief.prospect_id) if brief.prospect_id else ("account", brief.account_id)
        status = "failed" if brief.status == "running" and not runs.running(brief) else brief.status
        out.append(ResearchRunRow(
            at=brief.created_at, kind=brief.kind, label=KIND_LABELS.get(brief.kind, brief.kind), subject=names.get(subject_id, "Deleted record"),
            subject_type=kind, subject_id=subject_id, user=PersonRef(id=brief.requested_by_id, name=user_name or "Former teammate") if brief.requested_by_id else None,
            status=status, searches=brief.searches, cost_usd=round(float(brief.cost_usd or 0), 4),
        ))  # fmt: skip
    return out
