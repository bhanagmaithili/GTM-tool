"""Older assigned accounts (spec 31.18): no live deal and nothing recent, so they wait for Annie in Account Research, high intent first. M6 still checks them, and only her Approve spends anything."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.engagement import last_touch_subquery
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentAlertRecord, IntentSignalRecord, IntentWatchRecord
from gtm.modules.migration import eligibility, guards, older_backlog, starts
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.schemas import OlderAccount, OlderAccounts, OlderAccountsApproved, OlderDeal
from gtm.modules.migration.vocabulary import M7, PROSPECT_BATCH, PROSPECT_RUNS_AT_ONCE, STOPPED
from gtm.modules.prospect_runs import batches, queueing
from gtm.modules.sourcing import pacing, returning
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES, REVIEW_CAPABILITY
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

SIGNALS_SHOWN = 3
_p = MigrationAccountPlanRecord
_r = StudioRunRecord
_DEALS = text("SELECT company_id, name, stage FROM deals WHERE deleted_at IS NULL AND company_id = ANY(:ids) ORDER BY created_at DESC")
_DROP_ACCOUNT = text("UPDATE companies SET assigned_to_id = NULL, assigned_rep = NULL, assigned_rep_name = NULL, assigned_rep_email = NULL, sdr_id = NULL, sdr_name = NULL, sdr_email = NULL, sdr_assigned_at = NULL, updated_at = :now WHERE id = :company")
_DROP_AE = text("UPDATE contacts SET assigned_to_id = NULL, assigned_rep_email = NULL, updated_at = :now WHERE company_id = :company AND assigned_to_id = :owner")
_DROP_SDR = text("UPDATE contacts SET sdr_id = NULL, sdr_name = NULL, updated_at = :now WHERE company_id = :company AND sdr_id = :owner")


def _require(actor: Actor) -> None:
    if not actor.can(REVIEW_CAPABILITY["sales"]):
        raise Forbidden("Only someone who reviews sales accounts can decide this.")


async def waiting_accounts(session: AsyncSession) -> list[Any]:
    """What M6 checks for Annie, as intent is never held."""
    query = select(AccountRecord.id, AccountRecord.name, AccountRecord.domain).join(_p, _p.company_id == AccountRecord.id).where(_p.status.in_(eligibility.OLDER_WAITING), _p.company_id.not_in(eligibility.set_aside(utc_now_naive().date()))).order_by(AccountRecord.name)
    return list((await session.execute(query)).all())


async def _intent_of(session: AsyncSession, domains: list[str]) -> tuple[dict[str, Any], dict[str, str], dict[str, list[str]]]:
    watches = {row.domain: row for row in (await session.execute(select(IntentWatchRecord.domain, IntentWatchRecord.last_score, IntentWatchRecord.last_checked_at).where(IntentWatchRecord.domain.in_(domains)))).all()}
    alerts: dict[str, str] = {}
    for row in (await session.execute(select(IntentAlertRecord.domain, IntentAlertRecord.title).where(IntentAlertRecord.domain.in_(domains)).order_by(IntentAlertRecord.created_at.desc()))).all():
        alerts.setdefault(row.domain, row.title)
    signals: dict[str, list[str]] = {}
    found = select(IntentSignalRecord.domain, IntentSignalRecord.detail).where(IntentSignalRecord.domain.in_(domains), IntentSignalRecord.polarity == "positive", IntentSignalRecord.detail.is_not(None)).order_by(IntentSignalRecord.created_at.desc())
    for row in (await session.execute(found)).all():
        shown = signals.setdefault(row.domain, [])
        if len(shown) < SIGNALS_SHOWN:
            shown.append(row.detail)
    return watches, alerts, signals


async def listing(session: AsyncSession, actor: Actor, today: date) -> OlderAccounts:
    """High intent first, then by score. One Annie's put off until a later day sits below the rest until then."""
    _require(actor)
    rows = (await session.execute(
        select(_p, AccountRecord.name, AccountRecord.domain, AccountRecord.assigned_to_id, AccountRecord.sdr_id, last_touch_subquery(AccountRecord.id))
        .join(AccountRecord, AccountRecord.id == _p.company_id).where(_p.status.in_(eligibility.OLDER_WAITING), AccountRecord.deleted_at.is_(None), _p.company_id.not_in(eligibility.set_aside(today)))
    )).all()  # fmt: skip
    # Someone who has left is named so, so Annie sees the account needs someone new.
    users = (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.is_active, UserRecord.role))).all()
    names = {row.id: row.name if row.is_active else f"{row.name} (left)" for row in users}
    agency = {row.id for row in users if row.role == AGENCY_ROLE}
    deals: dict[uuid.UUID, list[OlderDeal]] = {}
    for row in (await session.execute(_DEALS, {"ids": [row[0].company_id for row in rows]})).all():
        deals.setdefault(row.company_id, []).append(OlderDeal(name=row.name, stage=row.stage))
    domain_of = {row[0].company_id: root_domain(row.domain) or "" for row in rows}
    watches, alerts, signals = await _intent_of(session, [domain for domain in domain_of.values() if domain])
    tags = await returning.tags(session, [row[0].company_id for row in rows])
    items = []
    for plan, name, domain, ae, sdr, last_touch in rows:
        detail, root = plan.detail or {}, domain_of[plan.company_id]
        watch = watches.get(root)
        items.append(OlderAccount(
            company_id=plan.company_id, company=name, domain=domain, ae=names.get(ae), sdr=names.get(sdr), recent_date=detail.get("recent_date"), status=plan.status, revisit_on=plan.revisit_on, mode=plan.mode,
            contacts=int(detail.get("contacts") or 0), missing_emails=int(detail.get("missing_emails") or 0), missing_phones=int(detail.get("missing_phones") or 0), missing_linkedin=int(detail.get("missing_linkedin") or 0),
            last_activity_at=last_touch, deals=deals.get(plan.company_id, []), intent_score=watch.last_score if watch else None, intent_checked_at=watch.last_checked_at if watch else None,
            high_intent=root in alerts, intent_title=alerts.get(root), signals=signals.get(root, []), note=review_note(detail, ae in agency, sdr in agency, ae is not None or sdr is not None), requalify=tags.get(plan.company_id),
        ))  # fmt: skip
    items.sort(key=lambda item: (item.status == eligibility.NOT_NOW and item.revisit_on is not None and item.revisit_on > today, not item.high_intent, -(item.intent_score if item.intent_score is not None else -1), item.company.lower()))
    return OlderAccounts(items=items)


AGENCY_ROLE = "agency"


def agency_note(detail: dict[str, Any], ae_is_agency: bool, sdr_is_agency: bool) -> str | None:
    """An account sent here for being Agency's says which slot still needs a person, from its owners now, not what was stored
    when it came (Verify, 5 Nov: HiBob's AE is Bhavya, only its SDR is Agency). Once neither is Agency, nothing's said."""
    if not detail.get(eligibility.AGENCY_REVIEW):
        return None
    slots = "an AE and SDR" if ae_is_agency and sdr_is_agency else "an AE" if ae_is_agency else "an SDR" if sdr_is_agency else None
    return f"Owned by Agency: assign {slots}" if slots else None


def review_note(detail: dict[str, Any], ae_is_agency: bool, sdr_is_agency: bool, has_owner: bool) -> str | None:
    """Why an account is in the queue when it didn't come by age: Agency's (from its owners now), or with nobody on it, to be
    qualified first. The no-owner note goes once someone is on it."""
    if detail.get(eligibility.AGENCY_REVIEW):
        return agency_note(detail, ae_is_agency, sdr_is_agency)
    if detail.get(eligibility.NO_OWNER_REVIEW) and not has_owner:
        return detail.get("note")
    return None


def _reviewed(row: MigrationAccountPlanRecord, actor: Actor, now: datetime) -> None:
    row.reviewed_by_id, row.reviewed_at, row.updated_at = actor.user_id, now, now


async def approve(session: AsyncSession, actor: Actor, company_ids: list[uuid.UUID], now: datetime) -> OlderAccountsApproved:
    """Into the normal flow: its mode, all the enrichment rules and the credit guards, with no start button. One with nothing to look up has nothing to run."""
    _require(actor)
    rows = (await session.scalars(select(_p).where(_p.company_id.in_(company_ids), _p.status.in_(eligibility.OLDER_WAITING), _p.company_id.not_in(eligibility.set_aside(now.date()))).with_for_update())).all()
    if not rows:
        raise NotFound("Those accounts aren't waiting for review any more.")
    going = 0
    companies = {company.id: company for company in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_([row.company_id for row in rows])))).all()}
    for row in rows:
        runs = eligibility.resting_status(row.mode, row.detail or {}) == eligibility.PLANNED
        row.status = eligibility.APPROVED if runs else eligibility.DONE
        going += runs
        _reviewed(row, actor, now)
        # It stays in sight: in the Account Backlog, "Prospecting underway" while it runs, with its AE and SDR picked there (Rakesh, 4 Nov).
        if row.company_id in companies:
            await older_backlog.place(session, companies[row.company_id], actor, now)
    await returning.annie_approved(session, [row.company_id for row in rows], actor.user_id, now)
    await session.commit()
    return OlderAccountsApproved(approved=going, nothing_to_do=len(rows) - going)


async def _row(session: AsyncSession, actor: Actor, company_id: uuid.UUID) -> MigrationAccountPlanRecord:
    _require(actor)
    row = await session.get(_p, company_id, with_for_update=True)
    if row is None or row.status not in eligibility.OLDER_WAITING:
        raise NotFound("That account isn't waiting for review any more.")
    return row


async def not_now(session: AsyncSession, actor: Actor, company_id: uuid.UUID, on: date, now: datetime) -> None:
    """It stays in the view with its date, and spends nothing."""
    if on <= now.date():
        raise Unprocessable("Choose a day in the future.")
    row = await _row(session, actor, company_id)
    row.status, row.revisit_on = eligibility.NOT_NOW, on
    _reviewed(row, actor, now)
    await session.commit()


async def drop(session: AsyncSession, actor: Actor, company_id: uuid.UUID, now: datetime) -> None:
    """The rep's call: off their list, with the people who'd followed them on it. The account stays in the CRM, and spends nothing."""
    row = await _row(session, actor, company_id)
    company = await session.get(AccountRecord, company_id)
    if company is None:
        raise NotFound("That account isn't in the CRM any more.")
    await bind_actor(session, actor.user_id)
    ae, sdr = company.assigned_to_id, company.sdr_id
    if ae:
        await session.execute(_DROP_AE, {"now": now, "company": company_id, "owner": ae})
    if sdr:
        await session.execute(_DROP_SDR, {"now": now, "company": company_id, "owner": sdr})
    await session.execute(_DROP_ACCOUNT, {"now": now, "company": company_id})
    row.status = eligibility.DROPPED
    row.detail = {**(row.detail or {}), "dropped_owners": {"ae": str(ae) if ae else None, "sdr": str(sdr) if sdr else None}}
    _reviewed(row, actor, now)
    await session.commit()
    session.expire(company)


async def run_approved(session: AsyncSession, state: MigrationSettingsRecord, now: datetime) -> None:
    """What Annie approved goes in batches beside M7, with no start button. Stopping M7 stops these too, and they wait out a budget like everything else (spec 31.10, 31.18)."""
    job = await session.get(MigrationJobRecord, M7, populate_existing=True)
    set_aside = eligibility.set_aside(now.date())
    waiting = await session.scalar(select(func.count()).select_from(_p).where(_p.status == eligibility.APPROVED, _p.company_id.not_in(set_aside), _p.company_id.not_in(older_backlog.stopped()), _p.company_id.not_in(returning.queued_ids()))) or 0
    if waiting and job.status != STOPPED and not pacing.in_deal_watch_window(now) and queueing.automatic_allowed() and not await starts.prospecting_held(session) and not await guards.out_of_room(session, state, now):
        slot = await queueing.usable_slot(session)
        active = await session.scalar(select(func.count()).select_from(_r).where(_r.status.in_(ACTIVE_RUN_STATES), _r.request["migration_job"].astext == M7)) or 0
        budgets = guards.budgets_of(state)
        while slot is not None and active < PROSPECT_RUNS_AT_ONCE:
            rows = (await session.scalars(select(_p).where(_p.status == eligibility.APPROVED, _p.company_id.not_in(set_aside), _p.company_id.not_in(older_backlog.stopped()), _p.company_id.not_in(returning.queued_ids())).order_by(_p.reviewed_at, _p.company_id).limit(PROSPECT_BATCH).with_for_update(skip_locked=True))).all()
            if not rows:
                break
            run = batches.queue(session, slot, [(row.company_id, row.mode) for row in rows], now, job=M7, limits={"exa_per_account": budgets["exa_per_account"], "moltsets_records_per_account": budgets["moltsets_records_per_account_stop"]})
            run.request = {**run.request, "older_review": True}
            await session.flush()
            for row in rows:
                row.status, row.run_id, row.updated_at = eligibility.QUEUED, run.id, now
            active += 1
    await session.commit()


async def nudge(session: AsyncSession, actor: Actor, company_id: uuid.UUID, now: datetime) -> older_backlog.OwnersNudged:
    """Annie's Nudge: the account's current AE and SDR are told to look again, with its signal. Nothing else changes."""
    _require(actor)
    company = await session.get(AccountRecord, company_id)
    if company is None:
        raise NotFound("That account isn't in the CRM any more.")
    root = root_domain(company.domain) or ""
    _, alerts, signals = await _intent_of(session, [root]) if root else ({}, {}, {})
    return await older_backlog.nudge_owners(session, actor, company_id, alerts.get(root), signals.get(root, []), now)
