"""An event's account list: reading it with each company's group, choosing owners, linking a company a person has looked at, and the sweep's companies."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import segment
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import accounts_match as match
from gtm.modules.events import accounts_review_state as review
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.accounts_schemas import AccountList, AccountsSettings, EventAccount, OwnerChange, ResearchView
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform import workspace
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_a = EventAccountRecord


def event_settings(row: Any) -> dict[str, Any]:
    return {**v.DEFAULT_SETTINGS, **{k: val for k, val in (row.event_sweeps or {}).items() if k in v.DEFAULT_SETTINGS}}


async def settings_of(session: AsyncSession) -> AccountsSettings:
    return AccountsSettings(**event_settings(await load_settings(session)))


async def save_settings(session: AsyncSession, actor_id: uuid.UUID, body: AccountsSettings) -> AccountsSettings:
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), **body.model_dump(mode="json")}
    row.updated_by_id, row.updated_at = actor_id, utc_now_naive()
    await session.commit()
    return body


async def event_of(session: AsyncSession, event_id: uuid.UUID) -> EventRecord:
    event = await session.get(EventRecord, event_id)
    if event is None:
        raise NotFound("That event doesn't exist.")
    return event


APPROVED = ("approved",)
EVERY_STATE = ("pending", "approved", "ignored")


async def rows_of(session: AsyncSession, event_id: uuid.UUID, states: tuple[str, ...] = APPROVED) -> list[_a]:
    """An event's rows. By default only the APPROVED ones: pending and ignored rows are not the event's list (they wait in the review queue)."""
    return list((await session.scalars(select(_a).where(_a.event_id == event_id, _a.review_state.in_(states), workspace.mine(_a.workspace, session)).order_by(_a.created_at, _a.id))).all())


def _person(names: dict[uuid.UUID, str], user_id: uuid.UUID | None) -> PersonRef | None:
    return PersonRef(id=user_id, name=names.get(user_id, "Someone")) if user_id else None


async def review_counts(session: AsyncSession, event_id: uuid.UUID) -> dict[str, int]:
    """How many rows wait for review, are ignored and are approved (the list)."""
    found = dict((await session.execute(select(_a.review_state, func.count()).where(_a.event_id == event_id, workspace.mine(_a.workspace, session)).group_by(_a.review_state))).tuples().all())
    return {s: int(found.get(s, 0)) for s in EVERY_STATE}


async def list_accounts(session: AsyncSession, event_id: uuid.UUID, *, can_edit: bool, group: str | None = None, viewer_id: uuid.UUID | None = None, abm_tiers: tuple[str, ...] = (), segments: tuple[str, ...] = ()) -> AccountList:
    await event_of(session, event_id)
    items = await items_of(session, await rows_of(session, event_id), viewer_id)
    by_group: dict[str, int] = {g: 0 for g in v.GROUPS}
    for item in items:
        by_group[item.group] += 1
    shown = [i for i in items if (group is None or i.group == group) and segment.matches(i.abm_tier, i.segment, abm_tiers, segments)]
    counts = await review_counts(session, event_id)
    return AccountList(event_id=event_id, can_edit=can_edit, total=len(items), unowned=sum(1 for i in items if i.unowned), by_group=by_group, items=shown, pending_review=counts["pending"], ignored=counts["ignored"])


async def items_of(session: AsyncSession, rows: list[_a], viewer_id: uuid.UUID | None = None) -> list[EventAccount]:
    """The rows as the list shows them, each with its group worked out from the CRM now."""
    ids = [r.account_id for r in rows] + [r.suggested_account_id for r in rows]
    accounts = {a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_({i for i in ids if i})))).all()} if any(ids) else {}
    states = await match.states_of(session, [r.account_id for r in rows])
    names = await match.user_names(session, {u for r in rows for u in (r.owner_ae_id, r.owner_sdr_id)} | {a.assigned_to_id for a in accounts.values()} | {a.sdr_id for a in accounts.values()} | {s.deal_owner_id for s in states.values()} | {r.reviewed_by_id for r in rows})
    items: list[EventAccount] = []
    for r in rows:
        account = accounts.get(r.account_id) if r.account_id else None
        state = states.get(r.account_id) if r.account_id else None
        crm_group = state.group if state else v.NEW
        ae_id = r.owner_ae_id or (account.assigned_to_id if account else None)
        sdr_id = r.owner_sdr_id or (account.sdr_id if account else None)
        suggested = accounts.get(r.suggested_account_id) if r.suggested_account_id else None
        item = EventAccount(
            id=r.id, account_id=r.account_id, name=(account.name if account else r.raw_name) or r.raw_domain or "Unnamed company", abm_tier=account.abm_tier if account else None, segment=account.motion if account else None, domain=(account.domain if account else r.raw_domain), matched=account is not None, match_kind=r.match_kind,  # type: ignore[arg-type]
            suggested_id=suggested.id if suggested else None, suggested_name=suggested.name if suggested else None, group=v.NOT_ATTENDING if not r.attending else crm_group, crm_group=crm_group, attending=r.attending, role=r.role,  # type: ignore[arg-type]
            source=r.source, research=ResearchView(**r.research) if r.research else None, ae=_person(names, ae_id), sdr=_person(names, sdr_id), owner_set_here=bool(account) and (r.owner_ae_id, r.owner_sdr_id) != (account.assigned_to_id, account.sdr_id) and bool(r.owner_ae_id or r.owner_sdr_id),
            unowned=ae_id is None and sdr_id is None, mine=viewer_id is not None and viewer_id in (ae_id, sdr_id), status=state.status if state else None, rank_score=r.rank_score, rank_reason=r.rank_reason, offer_ticket=r.offer_ticket, deal_id=state.deal_id if state else None, deal_stage=state.deal_stage if state else None, deal_owner=_person(names, state.deal_owner_id) if state else None,
            review_state=r.review_state, review_comment=r.review_comment, reviewed_by=_person(names, r.reviewed_by_id), reviewed_at=r.reviewed_at,  # type: ignore[arg-type]
        )  # fmt: skip
        items.append(item)
    return items


async def row_of(session: AsyncSession, event_id: uuid.UUID, row_id: uuid.UUID) -> _a:
    row = await session.get(_a, row_id)
    if row is None or row.event_id != event_id:
        raise NotFound("That company isn't on this event's list.")
    return row


async def _check_user(session: AsyncSession, user_id: uuid.UUID | None) -> None:
    if user_id and await session.scalar(select(UserRecord.id).where(UserRecord.id == user_id, UserRecord.is_active.is_(True))) is None:
        raise Unprocessable("Owners must be active teammates.")


async def set_owners(session: AsyncSession, event_id: uuid.UUID, row_id: uuid.UUID, body: OwnerChange) -> None:
    """Choose who owns a company for this event. It changes the event's list only, never the account's own AE or SDR."""
    row = await row_of(session, event_id, row_id)
    if body.set_ae:
        await _check_user(session, body.ae_id)
        row.owner_ae_id = body.ae_id
    if body.set_sdr:
        await _check_user(session, body.sdr_id)
        row.owner_sdr_id = body.sdr_id
    row.updated_at = utc_now_naive()
    await session.commit()


async def link_account(session: AsyncSession, event_id: uuid.UUID, row_id: uuid.UUID, account_id: uuid.UUID) -> None:
    """A person decides a raw row is this account. Its owners default from the account unless someone already chose them."""
    row = await row_of(session, event_id, row_id)
    account = await session.get(AccountRecord, account_id)
    if account is None or account.deleted_at is not None:
        raise NotFound("That account doesn't exist.")
    taken = await session.scalar(select(_a.id).where(_a.event_id == event_id, _a.account_id == account_id, _a.id != row.id, workspace.mine(_a.workspace, session)))
    if taken is not None:
        raise Conflict("That account is already on this event's list.")
    row.account_id, row.match_kind, row.suggested_account_id = account_id, "manual", None
    row.owner_ae_id = row.owner_ae_id or account.assigned_to_id
    row.owner_sdr_id = row.owner_sdr_id or account.sdr_id
    row.updated_at = utc_now_naive()
    await session.commit()


async def add_from_sweep(session: AsyncSession, event_id: uuid.UUID, actor_id: uuid.UUID, now: datetime | None = None, *, approved: bool = False) -> int:
    """Put the companies the participation sweep found (confirmed, not rejected) on the list. They are already tied to accounts, so each is matched.

    Added by someone who may approve event accounts (``approved``) they join the list at once; added by anyone else they wait for review."""
    at = now or utc_now_naive()
    event = await event_of(session, event_id)
    found = (await session.execute(
        select(EventParticipationRecord.company_id, EventParticipationRecord.role).where(EventParticipationRecord.event_id == event.id, EventParticipationRecord.confirmed.is_(True), EventParticipationRecord.rejected.is_(False)).order_by(EventParticipationRecord.captured_at)
    )).all()  # fmt: skip
    have = {r.account_id for r in await rows_of(session, event_id, EVERY_STATE) if r.account_id}
    accounts = {a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_({c for c, _ in found})))).all()} if found else {}
    added = 0
    for company_id, role in found:
        account = accounts.get(company_id)
        if account is None or company_id in have:
            continue
        have.add(company_id)
        row = _a(id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), account_id=company_id, raw_name=account.name, raw_domain=account.domain, match_kind="domain", source="sweep", attending=True, role=role,
                 owner_ae_id=account.assigned_to_id, owner_sdr_id=account.sdr_id, created_by_id=actor_id, created_at=at, updated_at=at)  # fmt: skip
        session.add(row)
        review.start(session, row, approved=approved, by=actor_id, at=at, comment="Added from the participation sweep")
        added += 1
    await session.commit()
    if added:
        from gtm.modules.events import audit_call

        await audit_call.after_import(session, event)
    return added
