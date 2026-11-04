"""What waits for a person: new account candidates from Signado and Sales Navigator signals that match nothing, each with a suggested
AE and SDR to assign, and what Annie assigned this week, where she can nudge the owners (P0, 4 Nov)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import DateTime, String, Text, column, func, or_, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch import salesnav_items
from gtm.modules.sourcing import owner_suggestions
from gtm.modules.sourcing.names import root_domain
from gtm.modules.watchtower.matching import excluded_companies
from gtm.modules.watchtower.schemas import Attached, Nudged, TriagePage, TriageRow
from gtm.modules.watchtower.signado import crm_company
from gtm.platform import workspace
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_s = IntentSignalRecord
_a = AccountRecord
TriageList = Literal["candidate", "unmatched", "sent"]
AttachStep = Literal["add", "place", "assign"]
WAITING = ("candidate", "unmatched")
NOT_IN_CRM = "Not in the CRM yet."
# As long as an Engage on LinkedIn item lasts: older news only goes on the account's timeline.
SENT_FOR = timedelta(days=7)
_bell = table(
    "notifications", column("id", UUID(as_uuid=True)), column("user_id", UUID(as_uuid=True)), column("type", String), column("title", String), column("body", Text),
    column("action_payload", JSONB), column("dedup_key", String), column("created_at", DateTime), column("updated_at", DateTime), column("workspace", String),
)  # fmt: skip


def _sent(now: datetime):
    """What Annie assigned from the list in the last 7 days."""
    return (_s.triage.is_(None), _s.extra["assigned_at"].astext >= (now - SENT_FOR).isoformat())


async def listed(session: AsyncSession, which: TriageList, limit: int, offset: int, now: datetime) -> TriagePage:
    counts = dict((await session.execute(select(_s.triage, func.count()).where(_s.triage.in_(WAITING)).group_by(_s.triage))).tuples().all())
    sent = int(await session.scalar(select(func.count()).select_from(_s).where(*_sent(now))) or 0)
    where = _sent(now) if which == "sent" else (_s.triage == which,)
    rows = (await session.scalars(select(_s).where(*where).order_by(_s.created_at.desc(), _s.id).limit(limit).offset(offset))).all()
    accounts = {row.id: row for row in (await session.execute(select(_a.id, _a.name, _a.assigned_to_id, _a.sdr_id).where(_a.id.in_({row.company_id for row in rows if row.company_id})))).all()}
    people = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({who for row in accounts.values() for who in (row.assigned_to_id, row.sdr_id) if who})))).tuples().all())
    suggester = await owner_suggestions.suggester(session, accounts) if which != "sent" else None
    items = []
    for row in rows:
        account = accounts.get(row.company_id) if row.company_id else None
        ae = PersonRef(id=account.assigned_to_id, name=people.get(account.assigned_to_id, "Someone")) if account and account.assigned_to_id else None
        sdr = PersonRef(id=account.sdr_id, name=people.get(account.sdr_id, "Someone")) if account and account.sdr_id else None
        suggested_ae = suggester.next_for(row) if suggester else None
        items.append(TriageRow(
            id=row.id, source=row.source, person=row.person, person_url=row.person_url, title=row.title, company_name=row.company_name, domain=row.domain, company_id=row.company_id, type=row.type, detail=row.detail, monitor=row.monitor,
            source_url=row.source_url, date=row.date, strength=row.strength, created_at=row.created_at, account_name=account.name if account else None, ae=ae, sdr=sdr,
            suggested_ae=suggested_ae, suggested_sdr=suggester.sdr_for(row.company_id, suggested_ae) if suggester else None,
        ))  # fmt: skip
    total = sent if which == "sent" else counts.get(which, 0)
    return TriagePage(items=items, total=total, limit=limit, offset=offset, candidates=counts.get("candidate", 0), unmatched=counts.get("unmatched", 0), sent=sent)


async def dismiss(session: AsyncSession, signal_id: uuid.UUID) -> None:
    """Off the list. The row stays, so the same lead arriving again doesn't bring it back."""
    row = await session.get(_s, signal_id)
    if row is None or row.triage not in WAITING:
        raise NotFound("That isn't on the list.")
    row.triage = "dismissed"
    await session.commit()


async def to_owners(session: AsyncSession, account: AccountRecord, signals: list[IntentSignalRecord], now: datetime) -> int:
    """Signals now on an account with an AE or SDR leave the list, and this week's make their Engage on LinkedIn items."""
    if not (account.assigned_to_id or account.sdr_id):
        return 0
    sent = 0
    for signal in signals:
        signal.triage = None
        sent += 1
        if signal.source == "salesnav" and (signal.captured_at or signal.created_at) >= now - SENT_FOR:
            await salesnav_items.make(
                session, signal_id=signal.id, signal_type=signal.type, company_id=account.id, person=signal.person, person_url=signal.person_url,
                post_url=signal.source_url, detail=signal.detail, strength=signal.strength or "medium", now=now,
            )  # fmt: skip
    return sent


async def attach(session: AsyncSession, signal_id: uuid.UUID, now: datetime, *, step: AttachStep = "add", by: str | None = None) -> Attached:
    """Once the company is an account, this signal, and any others waiting for the same company, move onto it.

    add: Add as account. A candidate leaves the list, as before.
    place: Assign's first step. On the account, still on the list, so Assign can write the owners on it.
    assign: Assign's last step, once the owners are written. Off the list, to the AE and SDR, and on Annie's Assigned list to nudge.

    A company not in the CRM yet is added first, the usual way (Account Sourcing's manual add). One marked do not target is refused.
    """
    row = await session.get(_s, signal_id)
    if row is None or row.triage not in WAITING:
        raise NotFound("That isn't on the list.")
    domain = root_domain(row.domain) if row.domain else ""
    account_id = row.company_id or await crm_company(session, domain, row.company_name)
    if account_id is None:
        raise NotFound(NOT_IN_CRM)
    account = await session.get(_a, account_id, populate_existing=True)
    if await excluded_companies(session, {account_id}):
        raise Conflict(f"{account.name} is marked do not target, so its signal wasn't moved onto it.")
    same = _s.domain == row.domain if row.domain else func.lower(_s.company_name) == (row.company_name or "").lower()
    moved = (await session.execute(
        update(_s).where(_s.triage == row.triage, or_(_s.id == row.id, same)).values(company_id=account_id, domain=account.domain).execution_options(synchronize_session=False).returning(_s.id)
    )).scalars().all()  # fmt: skip
    signals = list((await session.scalars(select(_s).where(_s.id.in_(moved)).execution_options(populate_existing=True))).all())
    if step == "add" and row.triage == "candidate":
        for signal in signals:
            signal.triage = None
    if step == "assign" and await to_owners(session, account, signals, now):
        for signal in signals:
            signal.extra = {**(signal.extra or {}), "assigned_at": now.isoformat(), "assigned_by": by}
    await session.commit()
    return Attached(account_id=account_id, account_name=account.name, moved=len(moved))


async def nudge(session: AsyncSession, signal_id: uuid.UUID, by: str, now: datetime) -> Nudged:
    """Annie's nudge on a signal she assigned: the bell for its account's AE and SDR, once a day each."""
    row = await session.get(_s, signal_id)
    if row is None or row.company_id is None or row.triage is not None:
        raise NotFound("That signal isn't with an account's owners.")
    account = await session.get(_a, row.company_id)
    owners = [who for who in dict.fromkeys((account.assigned_to_id, account.sdr_id)) if who] if account else []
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
