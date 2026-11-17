"""E49-2: follow up the people captured at an event by lead rating, with a reviewed sequence for each rating.

Marketing's side only. This calls the same enrol path as the sequence page (``sequences.enroll.enroll``), with ``automatic=True`` so an unreviewed (self-sending)
sequence is refused outright: every email step of a reviewed sequence waits as a blank draft until a person approves it in Review and send. Nothing is sent here.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import column, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.partner_only import partner_only_ids
from gtm.modules.events import accounts_service as service
from gtm.modules.events.accounts_models import EventSequenceRecord
from gtm.modules.events.during_models import EventLeadDetailRecord as D
from gtm.modules.events.followup_models import EventFollowupSequenceRecord as F
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import enroll as sequence_enroll
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.modules.sequences.service import get as get_sequence
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive

RATINGS = ("hot", "warm", "cold")
CHUNK = 200


async def mapping(session: AsyncSession, event_id: uuid.UUID) -> list[F]:
    return list(
        (
            await session.scalars(select(F).where(F.event_id == event_id, F.workspace == workspace.current(session)))
        ).all()
    )


async def save_mapping(
    session: AsyncSession, actor: Actor, event_id: uuid.UUID, wanted: dict[str, uuid.UUID | None]
) -> list[F]:
    """Name the reviewed sequence for each rating (null clears it). A sequence that is not reviewed is refused. The caller commits."""
    await service.event_of(session, event_id)
    existing = {r.rating: r for r in await mapping(session, event_id)}
    for rating, sequence_id in wanted.items():
        if rating not in RATINGS:
            raise Unprocessable("A rating is hot, warm or cold.")
        if sequence_id is None:
            if rating in existing:
                await session.delete(existing[rating])
            continue
        sequence = await get_sequence(session, actor, sequence_id)
        if not sequence.reviewed:
            raise Unprocessable(
                "Pick a reviewed sequence: every step waits for a person's approval in Review and send before anything is sent."
            )
        if rating in existing:
            existing[rating].sequence_id = sequence.id
        else:
            session.add(
                F(
                    id=uuid.uuid4(),
                    event_id=event_id,
                    workspace=workspace.current(session),
                    rating=rating,
                    sequence_id=sequence.id,
                )
            )
    await session.flush()
    return await mapping(session, event_id)


async def start(session: AsyncSession, actor: Actor, event_id: uuid.UUID) -> dict[str, Any]:
    """Enrol the people of every open lead into the sequence named for its rating. Leads with no person record, partner-only accounts and anyone the usual
    checks stop (do not contact, a teammate's touch) are listed as left out, with the reason. Safe to press again: people already in are skipped by the enrol checks."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Follow-up from the event is for the Marketing team.")
    await service.event_of(session, event_id)
    chosen = await mapping(session, event_id)
    if not chosen:
        raise Unprocessable("Name a reviewed sequence for at least one rating first.")
    out: dict[str, Any] = {"ratings": [], "left_out": []}
    for row in chosen:
        leads = (
            await session.execute(
                select(Lead.id, Lead.first_name, Lead.last_name, Lead.prospect_id)
                .join(D, D.lead_id == Lead.id)
                .where(D.event_id == event_id, D.rating == row.rating, D.end_status.is_(None))
            )
        ).all()
        ids: list[uuid.UUID] = []
        for lead in leads:
            if lead.prospect_id is None:
                out["left_out"].append({"name": " ".join(p for p in (lead.first_name, lead.last_name) if p) or "A lead", "reason": "No person record in the CRM yet."})
            else:
                ids.append(lead.prospect_id)
        company_ids = (
            {
                r.company_id
                for r in (
                    await session.execute(
                        select(ProspectRecord.id, ProspectRecord.company_id).where(ProspectRecord.id.in_(ids))
                    )
                ).all()
            }
            if ids
            else set()
        )
        partner = (
            set((await session.scalars(partner_only_ids().where(column("company_id").in_(list(company_ids))))).all())
            if company_ids
            else set()
        )
        if partner:
            blocked = {
                r.id
                for r in (
                    await session.execute(
                        select(ProspectRecord.id).where(
                            ProspectRecord.id.in_(ids), ProspectRecord.company_id.in_(list(partner))
                        )
                    )
                ).all()
            }
            out["left_out"] += [
                {"name": "A person", "reason": "Partnerships-only account: not started from here."}
            ] * len(blocked)
            ids = [i for i in ids if i not in blocked]
        enrolled = queued = 0
        before = (
            set(
                (
                    await session.scalars(
                        select(EnrollmentRecord.id).where(
                            EnrollmentRecord.sequence_id == row.sequence_id, EnrollmentRecord.contact_id.in_(ids)
                        )
                    )
                ).all()
            )
            if ids
            else set()
        )
        for at in range(0, len(ids), CHUNK):
            result = await sequence_enroll.enroll(
                session, actor, row.sequence_id, EnrollIn(prospect_ids=ids[at : at + CHUNK]), automatic=True
            )
            enrolled, queued = enrolled + result.enrolled, queued + result.queued
            out["left_out"] += [{"name": s.name, "reason": s.reason or "Not added."} for s in result.skipped]
        if ids:
            await session.execute(
                update(EnrollmentRecord)
                .where(
                    EnrollmentRecord.sequence_id == row.sequence_id,
                    EnrollmentRecord.contact_id.in_(ids),
                    EnrollmentRecord.event_id.is_(None),
                    EnrollmentRecord.id.not_in(before) if before else True,
                )
                .values(event_id=event_id)
            )
        row.started_at, row.people_enrolled, row.people_left_out = (
            utc_now_naive(),
            row.people_enrolled + enrolled + queued,
            row.people_left_out + (len(leads) - len(ids)),
        )
        log = await session.scalar(
            select(EventSequenceRecord).where(
                EventSequenceRecord.event_id == event_id,
                EventSequenceRecord.group_key == f"lead:{row.rating}",
                EventSequenceRecord.sequence_id == row.sequence_id,
                EventSequenceRecord.workspace == workspace.current(session),
            )
        )
        if log is None:
            log = EventSequenceRecord(
                id=uuid.uuid4(),
                event_id=event_id,
                workspace=workspace.current(session),
                group_key=f"lead:{row.rating}",
                sequence_id=row.sequence_id,
                people_enrolled=0,
                people_left_out=0,
            )
            session.add(log)
        log.people_enrolled += enrolled + queued
        log.people_left_out += len(leads) - len(ids)
        log.started_by_id, log.started_at = actor.user_id, utc_now_naive()
        out["ratings"].append(
            {
                "rating": row.rating,
                "sequence_id": row.sequence_id,
                "leads": len(leads),
                "enrolled": enrolled,
                "queued": queued,
            }
        )
    return out
