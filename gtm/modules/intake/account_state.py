"""What a lead's matched account is doing right now: status, do-not-contact, hold, who owns it, live deals, and whether the person is already in outreach.

Read only. Used by auto-accept (a lead whose account is on do-not-contact, on hold, has a live deal, an owner or is in outreach is never accepted by itself: it waits in the inbox for a person)
and by the inbox row and the Review snapshot. Never raises into its caller's flow: a lookup that fails reads as "nothing known" only where the caller wraps it.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import holds as account_holds
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.platform.identity import UserRecord

CLOSED = ("closed_won", "closed_lost")
ACTIVE_ENROLMENT = ("active", "queued")


@dataclass
class DealFact:
    id: uuid.UUID
    name: str
    stage: str
    owner: str | None
    value: float | None
    last_activity_at: datetime | None


@dataclass
class State:
    account_id: uuid.UUID | None = None
    account_name: str | None = None
    status: str | None = None
    dnd: bool = False
    hold_by: str | None = None
    hold_by_id: uuid.UUID | None = None
    owner: str | None = None
    owner_id: uuid.UUID | None = None
    sdr: str | None = None
    sdr_id: uuid.UUID | None = None
    deals: list[DealFact] = field(default_factory=list)
    prospect_id: uuid.UUID | None = None
    prospect_name: str | None = None
    prospect_dnd: bool = False
    campaign: str | None = None
    campaign_step: int | None = None
    campaign_status: str | None = None
    on_hold: bool = False
    marketing: bool = False  # a Marketing Inbound account: marketing-only, or shared with marketing

    @property
    def matched(self) -> bool:
        return self.account_id is not None or self.prospect_id is not None

    def blocker(self) -> tuple[str, str] | None:
        """The reason auto-accept must not take this lead, as (code, words); None when the account is clear (or there is none)."""
        who = self.account_name or self.prospect_name or "This account"
        if self.dnd or self.prospect_dnd:
            return "dnd", f"{who} is on do-not-contact."
        if self.on_hold:
            return "hold", f"{who} is on hold" + (f" (placed by {self.hold_by})" if self.hold_by else "") + "."
        live = next((d for d in self.deals), None)
        if live is not None:
            return "live_deal", f"{who} has a live deal: {live.stage.replace('_', ' ')}" + (f", owner {live.owner}" if live.owner else "") + "."
        if self.campaign is not None:
            return "in_outreach", f"{self.prospect_name or 'The person'} is already in outreach: {self.campaign}" + (f", step {self.campaign_step}" if self.campaign_step else "") + "."
        if self.owner_id or self.sdr_id:
            people = " and ".join(n for n in (self.owner, self.sdr) if n)
            return "owned", f"{who} is already worked by {people}."
        return None


async def of_lead(session: AsyncSession, lead: Lead) -> State:
    """The state of the account and person this lead matches (by the lead's account id or exact domain, and its email)."""
    return (await states_for(session, [lead]))[lead.id]


async def states_for(session: AsyncSession, leads: list[Lead]) -> dict[uuid.UUID, State]:
    """The same answer for many leads in a handful of set-based queries (accounts, people, enrolments, holds, deals, names), never one set per lead."""
    out: dict[uuid.UUID, State] = {lead.id: State() for lead in leads}
    if not leads:
        return out
    domains = {(lead.domain or "").strip().lower() for lead in leads} - {""}
    emails = {(lead.email or "").strip().lower() for lead in leads} - {""}
    ids = {lead.account_id for lead in leads if lead.account_id}
    live = (AccountRecord.deleted_at.is_(None), AccountRecord.merged_into_id.is_(None))
    prospects: dict[str, ProspectRecord] = {}
    if emails:
        for person in (await session.scalars(select(ProspectRecord).where(func.lower(ProspectRecord.email).in_(emails)).order_by(ProspectRecord.id))).all():
            prospects.setdefault((person.email or "").lower(), person)
    ids |= {p.company_id for p in prospects.values() if p.company_id}
    accounts: list[AccountRecord] = []
    if ids or domains:
        wanted = [AccountRecord.id.in_(ids)] if ids else []
        if domains:
            wanted.append(AccountRecord.domain.in_(domains))
        accounts = list((await session.scalars(select(AccountRecord).where(or_(*wanted)).order_by(AccountRecord.id))).all())
    by_id = {a.id: a for a in accounts}
    by_domain: dict[str, AccountRecord] = {}
    for a in accounts:
        if a.deleted_at is None and a.merged_into_id is None:
            by_domain.setdefault((a.domain or "").strip().lower(), a)
    campaigns: dict[uuid.UUID, tuple[str, int, str]] = {}
    if prospects:
        for contact_id, name, step, status in (await session.execute(
            select(EnrollmentRecord.contact_id, SequenceRecord.name, EnrollmentRecord.current_step, EnrollmentRecord.status)
            .join(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id)
            .where(EnrollmentRecord.contact_id.in_({p.id for p in prospects.values()}), EnrollmentRecord.status.in_(ACTIVE_ENROLMENT)).order_by(EnrollmentRecord.enrolled_at.desc())
        )).all():  # fmt: skip
            campaigns.setdefault(contact_id, (name, step, status))
    chosen: dict[uuid.UUID, AccountRecord | None] = {}
    for lead in leads:
        account = by_id.get(lead.account_id) if lead.account_id else None
        if account is None and (lead.domain or "").strip():
            account = by_domain.get(lead.domain.strip().lower())
        person = prospects.get((lead.email or "").strip().lower())
        if account is not None and (account.deleted_at is not None or account.merged_into_id is not None):
            account = None
        if person is not None and account is None and person.company_id:
            account = by_id.get(person.company_id)
            if account is not None and (account.deleted_at is not None or account.merged_into_id is not None):
                account = None
        chosen[lead.id] = account
    shown = {a.id for a in chosen.values() if a is not None}
    held = await account_holds.active(session, shown, datetime.now(UTC).date()) if shown else {}
    deals: dict[uuid.UUID, list[DealRecord]] = {}
    if shown:
        for deal in (await session.scalars(select(DealRecord).where(DealRecord.company_id.in_(shown), DealRecord.deleted_at.is_(None), DealRecord.stage.not_in(CLOSED)).order_by(DealRecord.last_activity_at.desc().nullslast()))).all():
            deals.setdefault(deal.company_id, []).append(deal)
    people_ids = set()
    for a in chosen.values():
        if a is not None:
            people_ids |= {a.assigned_to_id, a.sdr_id}
            if (hold := account_holds.on(held, a.id)) is not None:
                people_ids.add(hold.rep_user_id)
    for group in deals.values():
        people_ids |= {d.assigned_to_id for d in group}
    people_ids.discard(None)
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(people_ids)))).all()) if people_ids else {}
    for lead in leads:
        state, account = out[lead.id], chosen[lead.id]
        person = prospects.get((lead.email or "").strip().lower())
        if person is not None:
            state.prospect_id, state.prospect_name = person.id, f"{person.first_name or ''} {person.last_name or ''}".strip() or person.email
            state.prospect_dnd = bool(person.do_not_contact)
            if person.id in campaigns:
                state.campaign, state.campaign_step, state.campaign_status = campaigns[person.id]
        if account is None:
            continue
        state.account_id, state.account_name, state.status = account.id, account.name, account.account_status
        state.dnd = (account.account_status or "").lower() == "dnd"
        state.owner_id, state.sdr_id = account.assigned_to_id, account.sdr_id
        state.marketing = account.lead_origin == "marketing" or getattr(account, "marketing_shared_at", None) is not None
        state.owner, state.sdr = names.get(account.assigned_to_id), names.get(account.sdr_id)
        if (hold := account_holds.on(held, account.id)) is not None:
            state.on_hold, state.hold_by_id, state.hold_by = True, hold.rep_user_id, names.get(hold.rep_user_id)
        state.deals = [DealFact(d.id, d.name, d.stage, names.get(d.assigned_to_id), float(d.value) if d.value is not None else None, d.last_activity_at) for d in deals.get(account.id, [])]
    return out
