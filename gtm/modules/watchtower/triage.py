"""What waits for a person: new account candidates from Signado and Sales Navigator signals that match nothing, each with a suggested
AE and SDR to assign, and what Annie assigned this week, where she can nudge the owners (P0, 4 Nov)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import DateTime, String, Text, and_, column, func, or_, select, table, text, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import owners as deal_owners
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch import salesnav_items
from gtm.modules.sourcing import owner_suggestions
from gtm.modules.sourcing.names import root_domain
from gtm.modules.watchtower import nudges
from gtm.modules.watchtower.account_alerts import is_account_alert
from gtm.modules.watchtower.accounts_match import load_accounts
from gtm.modules.watchtower.matching import excluded_companies
from gtm.modules.watchtower.schemas import Attached, Nudged, OwnerState, TriagePage, TriageRow
from gtm.modules.watchtower.signado import crm_company
from gtm.platform import workspace
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_s = IntentSignalRecord
_a = AccountRecord
TriageList = Literal["candidate", "unmatched", "sent"]
WAITING = ("candidate", "unmatched")
NOT_IN_CRM = "Not in the CRM yet."
# As long as an Engage on LinkedIn item lasts: older news only goes on the account's timeline.
SENT_FOR = timedelta(days=7)
_partner = table("company_workspace", column("company_id", UUID(as_uuid=True)), column("workspace", String), column("ae_id", UUID(as_uuid=True)))
_bell = table(
    "notifications", column("id", UUID(as_uuid=True)), column("user_id", UUID(as_uuid=True)), column("type", String), column("title", String), column("body", Text),
    column("action_payload", JSONB), column("dedup_key", String), column("created_at", DateTime), column("updated_at", DateTime), column("workspace", String),
)  # fmt: skip


def _sent(now: datetime):
    """What went to an account's owners in the last 7 days: matched as it came in, or assigned from the list."""
    active = select(UserRecord.id).where(UserRecord.is_active.is_(True))
    # Or only Partnerships works it, with an active partner AE: it went to them (Rakesh, 5 Nov).
    partner_only = and_(_a.assigned_to_id.is_(None), _a.sdr_id.is_(None), _a.id.in_(select(_partner.c.company_id).where(_partner.c.workspace == workspace.PARTNER, _partner.c.ae_id.in_(active))))
    owned = select(_a.id).where(_a.deleted_at.is_(None), or_(_a.assigned_to_id.in_(active), partner_only))
    came_in = and_(_s.source.in_(("salesnav", "signado")), _s.created_at >= now - SENT_FOR, _s.company_id.in_(owned))
    return (_s.triage.is_(None), or_(came_in, _s.extra["assigned_at"].astext >= (now - SENT_FOR).isoformat()))


async def listed(session: AsyncSession, which: TriageList, limit: int, offset: int, now: datetime) -> TriagePage:
    counts = dict((await session.execute(select(_s.triage, func.count()).where(_s.triage.in_(WAITING)).group_by(_s.triage))).tuples().all())
    sent = int(await session.scalar(select(func.count()).select_from(_s).where(*_sent(now))) or 0)
    where = _sent(now) if which == "sent" else (_s.triage == which,)
    rows = (await session.scalars(select(_s).where(*where).order_by(_s.created_at.desc(), _s.id).limit(limit).offset(offset))).all()
    # A waiting row from before the account matching (or before its account was added) is shown on the account it names, as Assign
    # will place it: "Not in the CRM" only when no account matches (Rakesh, 5 Nov).
    found = await _named_accounts(session, [row for row in rows if row.company_id is None and row.triage in WAITING])
    company_of = {row.id: row.company_id or found.get(row.id) for row in rows}
    accounts = {row.id: row for row in (await session.execute(select(_a.id, _a.name, _a.assigned_to_id, _a.sdr_id).where(_a.id.in_({cid for cid in company_of.values() if cid})))).all()}
    partner_aes = await _partner_aes(session, [row for row in accounts.values() if row.assigned_to_id is None and row.sdr_id is None])
    wanted = {who for row in accounts.values() for who in (row.assigned_to_id, row.sdr_id) if who} | {who for row in rows for who in planned(row) if who} | set(partner_aes.values())
    people = {row.id: row for row in (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.is_active).where(UserRecord.id.in_(wanted)))).all()}
    active = {who for who, person in people.items() if person.is_active}
    suggester = await owner_suggestions.suggester(session, accounts) if which != "sent" else None
    items = []
    for row in rows:
        company_id = company_of[row.id]
        account = accounts.get(company_id) if company_id else None
        # Until the tick has written them, who Annie picked. Whoever has left is no owner.
        picked = planned(row) if not ((row.extra or {}).get("assign") or {}).get("synced_at") else (None, None)
        partner_ae = partner_aes.get(company_id) if partner_aes.get(company_id) in active else None
        ae_id = picked[0] or (account.assigned_to_id if account and account.assigned_to_id in active else None) or partner_ae
        sdr_id = picked[1] or (account.sdr_id if account and account.sdr_id in active else None)
        ae = PersonRef(id=ae_id, name=people[ae_id].name if ae_id in people else "Someone") if ae_id else None
        sdr = PersonRef(id=sdr_id, name=people[sdr_id].name if sdr_id in people else "Someone") if sdr_id else None
        suggested_ae = suggester.next_for(_OnAccount(company_id)) if suggester else None
        items.append(TriageRow(
            id=row.id, source=row.source, person=row.person, person_url=row.person_url, title=row.title, company_name=row.company_name, domain=row.domain, company_id=company_id, type=row.type, detail=row.detail, monitor=row.monitor,
            source_url=row.source_url, date=row.date, strength=row.strength, created_at=row.created_at, account_name=account.name if account else None, ae=ae, sdr=sdr,
            suggested_ae=suggested_ae, suggested_sdr=suggester.sdr_for(company_id, suggested_ae) if suggester else None, owner_state="partner_ae" if partner_ae and not any(picked) else _owner_state(account, active),
            sdr_left=bool(account and account.sdr_id and account.sdr_id not in active),
        ))  # fmt: skip
    total = sent if which == "sent" else counts.get(which, 0)
    return TriagePage(items=items, total=total, limit=limit, offset=offset, candidates=counts.get("candidate", 0), unmatched=counts.get("unmatched", 0), sent=sent)


async def _partner_aes(session: AsyncSession, accounts: list) -> dict[uuid.UUID, uuid.UUID]:
    """The partner AE of each account with no sales AE or SDR assigned."""
    if not accounts:
        return {}
    found = select(_partner.c.company_id, _partner.c.ae_id).where(_partner.c.company_id.in_([row.id for row in accounts]), _partner.c.workspace == workspace.PARTNER, _partner.c.ae_id.is_not(None))
    return dict((await session.execute(found)).tuples().all())


@dataclass(frozen=True)
class _OnAccount:
    company_id: uuid.UUID | None


def _owner_state(account, active: set[uuid.UUID]) -> OwnerState:
    if account is None:
        return "not_in_crm"
    if account.assigned_to_id in active:
        return "has_ae"
    if account.assigned_to_id is not None:
        return "ae_left"
    return "no_ae" if account.sdr_id in active else "no_owner"


async def _named_accounts(session: AsyncSession, rows: list[IntentSignalRecord]) -> dict[uuid.UUID, uuid.UUID]:
    """The account each of these names, the way a new signal is matched: by domain, then name, and not when two accounts share it."""
    if not rows:
        return {}
    accounts = await load_accounts(session)
    return {row.id: hit.id for row in rows if (hit := accounts.find(domain=row.domain, company_url=row.company_url, name=row.company_name))}


async def dismiss(session: AsyncSession, signal_id: uuid.UUID) -> None:
    """Off the list. The row stays, so the same lead arriving again doesn't bring it back."""
    row = await session.get(_s, signal_id)
    if row is None or row.triage not in WAITING:
        raise NotFound("That isn't on the list.")
    row.triage = "dismissed"
    await session.commit()


async def to_owners(session: AsyncSession, account: AccountRecord, signals: list[IntentSignalRecord], now: datetime) -> int:
    """Signals now on an account with an AE leave the list. This week's nudge its AE and SDR in My day, and Sales Navigator's make their
    Engage on LinkedIn items. With an SDR but no AE, or an AE who has left, they stay for Annie to assign an AE (Rakesh, 5 Nov), and
    the SDR is still nudged. One only Partnerships works goes to its partner AE, in Partnerships' My day, and its Engage on LinkedIn item (13 Nov)."""
    ae, sdr = await nudges.active_owners(session, account)
    # An account only Partnerships works goes to its partner AE, and off the list (Rakesh, 5 Nov).
    partner = await nudges.partner_owner(session, account) if not (ae or sdr) else None
    if not (ae or sdr or partner):
        return 0
    sent = 0
    for signal in signals:
        if ae is not None or partner is not None:
            signal.triage = None
            sent += 1
        if (signal.captured_at or signal.created_at) < now - SENT_FOR:
            continue
        await nudges.nudge(session, account.id, **nudges.of(signal), now=now)
        if signal.source == "salesnav":
            await salesnav_items.make(
                session, signal_id=signal.id, signal_type=signal.type, company_id=account.id, person=signal.person, person_url=signal.person_url,
                post_url=signal.source_url, detail=signal.detail, strength=signal.strength or "medium", now=now,
                account_alert=is_account_alert(signal.salesnav_type, signal.person, signal.company_name, signal.company_url), company_url=signal.company_url,
            )  # fmt: skip
    return sent


async def _place(session: AsyncSession, signal_id: uuid.UUID) -> tuple[IntentSignalRecord, AccountRecord, list[IntentSignalRecord]]:
    """A waiting signal, and the others waiting for the same company, moved onto its account. Still waiting: the caller says what next."""
    row = await session.get(_s, signal_id)
    if row is None or row.triage not in WAITING:
        raise NotFound("That isn't on the list.")
    domain = root_domain(row.domain) if row.domain else ""
    account_id = row.company_id or (await _named_accounts(session, [row])).get(row.id) or await crm_company(session, domain, row.company_name)
    if account_id is None:
        raise NotFound(NOT_IN_CRM)
    account = await session.get(_a, account_id, populate_existing=True)
    if await excluded_companies(session, {account_id}):
        raise Conflict(f"{account.name} is marked do not target, so its signal wasn't moved onto it.")
    same = _s.domain == row.domain if row.domain else func.lower(_s.company_name) == (row.company_name or "").lower()
    moved = (await session.execute(
        update(_s).where(_s.triage == row.triage, or_(_s.id == row.id, same)).values(company_id=account_id, domain=account.domain).execution_options(synchronize_session=False).returning(_s.id)
    )).scalars().all()  # fmt: skip
    return row, account, list((await session.scalars(select(_s).where(_s.id.in_(moved)).execution_options(populate_existing=True))).all())


async def attach(session: AsyncSession, signal_id: uuid.UUID) -> Attached:
    """Add as account's last step: once the company is an account, this candidate, and any others for the same company, move onto it.

    A company not in the CRM yet is added first, the usual way (Account Sourcing's manual add). One marked do not target is refused.
    """
    row, account, signals = await _place(session, signal_id)
    if row.triage == "candidate":
        for signal in signals:
            signal.triage = None
    await session.commit()
    return Attached(account_id=account.id, account_name=account.name, moved=len(signals))


async def assign(session: AsyncSession, signal_id: uuid.UUID, ae_id: uuid.UUID | None, sdr_id: uuid.UUID | None, by: str, now: datetime) -> Attached:
    """Annie's Assign. The signals go on the account, off the list and onto Assigned at once. The AE and SDR are written onto the
    account by the sourcing tick within a minute, the way the Account Backlog's assignments are (app/tasks/sourcing.py), and the
    signals then go to them. 404 "Not in the CRM yet." until the company's been added. An account left with no AE keeps its signals
    on the list: only an active AE takes them off (Rakesh, 5 Nov)."""
    if ae_id is None and sdr_id is None:
        raise Unprocessable("Pick an AE or an SDR.")
    people = {row.id: row for row in (await session.execute(select(UserRecord.id, UserRecord.role, UserRecord.is_active).where(UserRecord.id.in_({ae_id, sdr_id} - {None})))).all()}
    if ae_id is not None and (ae_id not in people or not people[ae_id].is_active or people[ae_id].role not in deal_owners.AE_ROLES):
        raise Unprocessable(deal_owners.NOT_AN_AE if ae_id in people and people[ae_id].role == deal_owners.SDR_ROLE else "That AE isn't an active teammate.")
    if sdr_id is not None and (sdr_id not in people or not people[sdr_id].is_active or people[sdr_id].role not in deal_owners.CAN_OWN):
        raise Unprocessable("That SDR isn't an active teammate.")
    _, account, signals = await _place(session, signal_id)
    plan = {"ae": str(ae_id) if ae_id else None, "sdr": str(sdr_id) if sdr_id else None, "synced_at": None}
    has_ae = (await nudges.active_owners(session, account))[0] is not None
    for signal in signals:
        if ae_id is not None or has_ae:
            signal.triage = None
        signal.extra = {**(signal.extra or {}), "assigned_at": now.isoformat(), "assigned_by": by, "assign": plan}
    await session.commit()
    return Attached(account_id=account.id, account_name=account.name, moved=len(signals))


# Written out to match the partial index (migration 282): a bound value stops matching it once Postgres caches the plan.
_PENDING = text("intent_signal.extra ? 'assign' AND (intent_signal.extra -> 'assign' ->> 'synced_at') IS NULL")


async def pending_assignments(session: AsyncSession, limit: int = 50) -> list[IntentSignalRecord]:
    """Assigned signals whose AE and SDR the account doesn't have yet. The tick writes them (app/tasks/sourcing.py)."""
    return list((await session.scalars(select(_s).where(_PENDING, _s.company_id.is_not(None)).order_by(_s.created_at).limit(limit).with_for_update(skip_locked=True))).all())


def planned(signal: IntentSignalRecord) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    plan = (signal.extra or {}).get("assign") or {}
    return tuple(uuid.UUID(plan[key]) if plan.get(key) else None for key in ("ae", "sdr"))  # type: ignore[return-value]


async def synced(session: AsyncSession, signal: IntentSignalRecord, now: datetime) -> None:
    """The account has its owners now: the signal goes to them."""
    account = await session.get(_a, signal.company_id, populate_existing=True)
    if account is not None:
        await to_owners(session, account, [signal], now)
    extra = dict(signal.extra or {})
    signal.extra = {**extra, "assign": {**(extra.get("assign") or {}), "synced_at": now.isoformat()}}


async def nudge(session: AsyncSession, signal_id: uuid.UUID, by: str, now: datetime) -> Nudged:
    """Annie's nudge on a signal she assigned: the bell for its account's AE and SDR, once a day each."""
    row = await session.get(_s, signal_id)
    if row is None or row.company_id is None or row.triage is not None:
        raise NotFound("That signal isn't with an account's owners.")
    account = await session.get(_a, row.company_id)
    owners = [who for who in dict.fromkeys(await nudges.active_owners(session, account)) if who] if account else []
    if not owners:
        raise Unprocessable("Nobody owns that account yet. Assign it first.")
    who = row.person or "Someone"
    told = 0
    for owner in owners:
        dedupe = f"signal-nudge:{row.id}:{owner}:{now.date().isoformat()}"
        if await session.scalar(select(_bell.c.id).where(_bell.c.user_id == owner, _bell.c.dedup_key == dedupe).limit(1)):
            continue
        await session.execute(_bell.insert().values(
            id=uuid.uuid4(), user_id=owner, type="signal_nudge", title=f"{by} says look at {account.name}: {who} {(row.type or 'signal').replace('_', ' ')}"[:300],
            body=(row.detail or "")[:1000], action_payload={"company_id": str(account.id), "url": f"/accounts/{account.id}"}, dedup_key=dedupe, created_at=now, updated_at=now, workspace=workspace.current(session),
        ))  # fmt: skip
        told += 1
    await session.commit()
    return Nudged(told=told)
