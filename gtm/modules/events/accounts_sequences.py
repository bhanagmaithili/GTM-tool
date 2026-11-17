"""Starting a sequence from the event page for one group, in bulk, through the sequence page's own enroll path.

Nothing is sent by this. The sequence must be a reviewed one, so every step waits for the rep's approval; the usual checks (do not contact, a teammate's
recent touch, who may enroll whom) apply to each person, and anyone they stop is listed with the reason.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import column, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.partner_only import partner_only_ids
from gtm.modules.events import accounts_dnc as dnc
from gtm.modules.events import accounts_invites as invites_of
from gtm.modules.events import accounts_service as service
from gtm.modules.events.accounts_models import EventSequenceRecord
from gtm.modules.events.accounts_schemas import EventSequence, SequenceInvite, SequenceLeftOut, SequenceStarted, SequenceStartIn
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import enroll as sequence_enroll
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.modules.sequences.service import get as get_sequence
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

CHUNK = 500


PARTNER_ONLY = "Partnerships-only account: not started from here."


@dataclass
class Chosen:
    """Who a start (or its preview) would work on: the people to check, and the partner-only ones kept out before any check."""

    sequence: SequenceRecord
    accounts: list[Any]
    people: list[Any]  # ProspectRecord rows in creation order, partner-only people already removed
    partner: list[Any]  # the partner-only people, left out for good
    account_names: dict[uuid.UUID, str]
    invites: list[invites_of.Invite] = field(default_factory=list)  # active-deal accounts: a personal-invite task for the deal owner, no enrolment
    on_dnc: list[Any] = field(default_factory=list)  # people on the event's own do-not-contact list (E47-2), left out with the reason


def person_name(p: Any) -> str:
    return " ".join(x for x in (p.first_name, p.last_name) if x) or p.email or "Prospect"


async def choose(session: AsyncSession, actor: Actor, event_id: uuid.UUID, body: SequenceStartIn, *, own_only: bool = False) -> Chosen:
    """The one place that picks the people, so the real start and its read-only preview can never disagree."""
    await service.event_of(session, event_id)
    sequence = await get_sequence(session, actor, body.sequence_id)
    if not sequence.reviewed:
        raise Unprocessable("Pick a reviewed sequence: from the event page every step waits for the rep's approval before anything is sent.")
    listed = await service.list_accounts(session, event_id, can_edit=True, group=body.group)
    chosen = set(body.account_ids)
    if own_only and not actor.can("manage_event_accounts"):
        # A rep starts people only on accounts they own here as AE or SDR; naming anyone else's (or none) is refused.
        mine = {i.id for i in listed.items if actor.user_id in ((i.ae.id if i.ae else None), (i.sdr.id if i.sdr else None))}
        if not chosen or not chosen <= mine:
            raise Forbidden("You can start sequences only for event accounts you own as AE or SDR.")
    accounts = [i for i in listed.items if i.account_id and (not chosen or i.id in chosen)]
    if not accounts:
        raise Unprocessable("No matched accounts in that group. Companies that aren't tied to an account yet have no people to start.")
    invites = await invites_of.invites_among(session, accounts)
    invited = {i.account_id for i in invites}
    rows = (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_([i.account_id for i in accounts if i.account_id not in invited])).order_by(ProspectRecord.created_at, ProspectRecord.id))).all() if len(invited) < len(accounts) else []
    if not rows and not invites:
        raise Unprocessable("None of these accounts has a person to start yet.")
    # Companies only Partnerships works are never started from the Sales event page.
    partner_ids = set((await session.scalars(partner_only_ids().where(column("company_id").in_([r.company_id for r in rows])))).all())
    domains, emails = await dnc.listed(session, event_id)
    domain_of = {i.account_id: getattr(i, "domain", None) for i in accounts}
    kept = [r for r in rows if r.company_id not in partner_ids]
    listed_people = [r for r in kept if (domains or emails) and dnc.blocked(r, domain_of.get(r.company_id), domains, emails)]
    gone = {r.id for r in listed_people}
    return Chosen(sequence, accounts, [r for r in kept if r.id not in gone], [r for r in rows if r.company_id in partner_ids], {i.account_id: i.name for i in accounts}, invites, listed_people)


async def start(session: AsyncSession, actor: Actor, event_id: uuid.UUID, body: SequenceStartIn, *, own_only: bool = False) -> SequenceStarted:
    picked = await choose(session, actor, event_id, body, own_only=own_only)
    sequence, accounts = picked.sequence, picked.accounts
    people = [p.id for p in picked.people]
    left: list[SequenceLeftOut] = [SequenceLeftOut(name=f"{person_name(p)} at {picked.account_names.get(p.company_id, 'a Partnerships account')}", reason=PARTNER_ONLY) for p in picked.partner]
    left += [SequenceLeftOut(name=f"{person_name(p)} at {picked.account_names.get(p.company_id, 'an account')}", reason=dnc.REASON) for p in picked.on_dnc]
    # Accounts with an active deal get a personal-invite task for the deal owner instead (only while the event tasks switch is on); a second Start makes no second task.
    event = await service.event_of(session, event_id)
    now = utc_now_naive()
    made = {i.account_id for i in await invites_of.make(session, event, picked.invites, now)}
    shown = [SequenceInvite(account_id=i.account_id, account_name=i.account_name, owner=PersonRef(id=i.owner_id, name=i.owner_name), task_made=i.account_id in made) for i in picked.invites]
    if not people:
        await session.commit()
        return SequenceStarted(group=body.group, sequence_id=sequence.id, accounts=len(accounts), people=0, enrolled=0, queued=0, left_out=left, invites=shown)
    before = set((await session.scalars(select(EnrollmentRecord.id).where(EnrollmentRecord.sequence_id == sequence.id, EnrollmentRecord.contact_id.in_(list(people))))).all())
    enrolled = queued = 0
    for at in range(0, len(people), CHUNK):
        result = await sequence_enroll.enroll(session, actor, sequence.id, EnrollIn(prospect_ids=list(people[at:at + CHUNK])))
        enrolled, queued = enrolled + result.enrolled, queued + result.queued
        left += [SequenceLeftOut(name=s.name, reason=s.reason or "Not added.") for s in result.skipped]
    # The people just added now say which event they came from, so the event page and the sequence's own People tab can both find them.
    await session.execute(update(EnrollmentRecord).where(EnrollmentRecord.sequence_id == sequence.id, EnrollmentRecord.contact_id.in_(list(people)), EnrollmentRecord.event_id.is_(None), EnrollmentRecord.id.not_in(before) if before else true()).values(event_id=event_id))
    ws = workspace.current(session)
    row = await session.scalar(select(EventSequenceRecord).where(EventSequenceRecord.event_id == event_id, EventSequenceRecord.group_key == body.group, EventSequenceRecord.sequence_id == sequence.id, EventSequenceRecord.workspace == ws))
    if row is None:
        row = EventSequenceRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws, group_key=body.group, sequence_id=sequence.id, people_enrolled=0, people_left_out=0)
        session.add(row)
    row.people_enrolled += enrolled + queued
    row.people_left_out += len(left)
    row.started_by_id, row.started_at = actor.user_id, utc_now_naive()
    await session.commit()
    return SequenceStarted(group=body.group, sequence_id=sequence.id, accounts=len(accounts), people=len(people), enrolled=enrolled, queued=queued, left_out=left, invites=shown)


async def listing(session: AsyncSession, event_id: uuid.UUID) -> list[EventSequence]:
    from gtm.modules.events.accounts_match import user_names

    rows = (await session.execute(
        select(EventSequenceRecord, SequenceRecord.name).join(SequenceRecord, SequenceRecord.id == EventSequenceRecord.sequence_id)
        .where(EventSequenceRecord.event_id == event_id, workspace.mine(EventSequenceRecord.workspace, session)).order_by(EventSequenceRecord.started_at.desc())
    )).all()  # fmt: skip
    names = await user_names(session, {r.started_by_id for r, _ in rows})
    return [EventSequence(id=r.id, group=r.group_key, sequence_id=r.sequence_id, sequence_name=name, people_enrolled=r.people_enrolled, people_left_out=r.people_left_out, started_at=r.started_at,  # type: ignore[arg-type]
                          started_by=PersonRef(id=r.started_by_id, name=names.get(r.started_by_id, "Someone")) if r.started_by_id else None) for r, name in rows]  # fmt: skip

