"""Account Backlog: approved accounts waiting for an AE (spec section 6).

Assigning takes effect here at once. Writing the account's owner, with its cascade to prospects, and telling the AE
belong to the classic app, so the tick does those right after (``pending_assignments``), and retries until they're done.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import excluded, repo as accounts_repo
from gtm.modules.accounts import service as accounts_service
from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.deals import owners as deal_owners
from gtm.modules.intent import alerts as intent_alerts
from gtm.modules.outreach import campaign as outreach_campaign
from gtm.modules.partner_accounts import sourcing as partner_sourcing
from gtm.modules.plan import rules as plan_rules
from gtm.modules.plan.calendar import quarter_of
from gtm.modules.prospect_runs import queueing as prospect_queueing
from gtm.modules.prospect_runs import readiness as prospect_readiness
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing import move_sides, owner_suggestions, past_context
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import SourcingAccountRecord, SourcingSettingsRecord
from gtm.modules.sourcing.queue_fields import latest_signals
from gtm.modules.sourcing.review import Outcome, carry_and_fill_motion, locked_rows
from gtm.modules.sourcing.move_schemas import MovePreview
from gtm.modules.sourcing.schemas import ActionItem, AssignmentWindow, BacklogOverview, BacklogRow, BacklogSort, BacklogView, ThinAccount
from gtm.modules.sourcing.vocabulary import UNASSIGNED_STATUSES
from gtm.platform.types import utc_now_naive
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.identity import UserRecord, capabilities_for
from gtm.platform.schemas import PersonRef

_a = SourcingAccountRecord
MOVE_NEEDS_CONFIRMATION = "Moving an account to the other side needs your confirmation."
VIEW_STATUSES: dict[str, tuple[str, ...]] = {"unassigned": UNASSIGNED_STATUSES, "snoozed": ("snoozed",), "assigned": ("assigned",), "dismissed": ("dismissed",)}
# Assign from two weeks before the quarter ends (spec 6.3).
_WINDOW_DAYS = 14
_SIGNALS_SHOWN = 3


def rank_expression():
    return func.coalesce(_a.icp_fit, 0) + func.coalesce(_a.intent, 0)


def _listed(section: str, statuses: tuple[str, ...]) -> Any:
    # An account marked Not a fit leaves the backlog until an admin undoes it (spec 51.5).
    parked = select(AccountRecord.id).where(AccountRecord.account_status == not_a_fit.STATUS)
    out = ~excluded.company_clause(_a.company_id, _a.domain) if section == "sales" else None  # an excluded company is not in the Sales backlog (Partnerships is not affected)
    return (_a.section == section, _a.is_test.is_(False), _a.status.in_(statuses), _a.company_id.is_(None) | _a.company_id.not_in(parked), *([out] if out is not None else []))


def _row_view(row: SourcingAccountRecord, today: date, suggested: tuple[PersonRef | None, PersonRef | None], names: dict[uuid.UUID, str], states: dict[uuid.UUID, prospect_readiness.Readiness], companies: dict[uuid.UUID, Any], returning: set[uuid.UUID]) -> BacklogRow:
    research = row.research if isinstance(row.research, dict) else {}
    since = (row.backlog_at or row.created_at)
    state = states.get(row.company_id) if row.company_id else None
    company = companies.get(row.company_id) if row.company_id else None
    return BacklogRow(
        id=row.id, section=row.section, motion=row.motion, domain=row.domain, company_name=row.company_name, company_id=row.company_id, status=row.status, tier=row.tier,
        icp_fit=row.icp_fit, intent=row.intent, intent_trend=row.intent_trend, latest_signals=latest_signals(research)[:_SIGNALS_SHOWN],
        days_in_backlog=(today - since.date()).days if since else None, suggested_ae=suggested[0], suggested_sdr=suggested[1],
        assigned_ae=PersonRef(id=row.assigned_ae_id, name=names.get(row.assigned_ae_id, "Someone")) if row.assigned_ae_id else None, assigned_at=row.assigned_at,
        assigned_sdr=PersonRef(id=row.assigned_sdr_id, name=names.get(row.assigned_sdr_id, "Someone")) if row.assigned_sdr_id else None,
        snoozed_until=row.snoozed_until, dismissed_reason=row.dismissed_reason, high_intent=row.high_intent, returning=row.id in returning,
        contacts_ready=state.ready if state else 0, contacts_pending=state.pending if state else 0, contacts_thin=bool(company is not None and company.prospected_at and state and not state.complete),
        contacts_state=(company.prospect_state if company is not None else None) or "waiting",
    )  # fmt: skip


async def list_backlog(session: AsyncSession, section: str, view: BacklogView, sort: BacklogSort, q: str | None, limit: int, offset: int, today: date) -> tuple[list[BacklogRow], int]:
    conditions = list(_listed(section, VIEW_STATUSES[view]))
    if q and q.strip():
        like = f"%{q.strip()}%"
        conditions.append(_a.company_name.ilike(like) | _a.domain.ilike(like))
    total = await session.scalar(select(func.count()).select_from(_a).where(*conditions)) or 0
    tier = case((_a.tier == "A", 0), (_a.tier == "B", 1), (_a.tier == "C", 2), else_=3)
    orders = {
        "rank": (rank_expression().desc(), tier),
        "oldest": (func.coalesce(_a.backlog_at, _a.created_at).asc(),),
        "company": (func.lower(_a.company_name),),
    }
    rows = list((await session.scalars(select(_a).where(*conditions).order_by(*orders[sort], func.lower(_a.company_name), _a.id).limit(limit).offset(offset))).all())
    ae_ids = {who for row in rows for who in (row.assigned_ae_id, row.assigned_sdr_id) if who}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ae_ids)))).tuples().all()) if ae_ids else {}
    suggester = await owner_suggestions.suggester(session, [row.company_id for row in rows]) if view in ("unassigned", "snoozed") else None
    states = await prospect_readiness.for_companies(session, [row.company_id for row in rows])
    companies = {company.id: company for company in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(states.keys())))).all()} if states else {}
    returning = await past_context.with_history(session, [row.id for row in rows])
    views = [_row_view(row, today, _pair(suggester, row), names, states, companies, returning) for row in rows]
    from gtm.modules.migration import older_backlog

    underway = await older_backlog.underway(session, [row.company_id for row in rows if row.company_id])
    from gtm.modules.sourcing import returning

    tags = await returning.tags(session, [row.company_id for row in rows if row.company_id])
    for view in views:
        view.prospecting_underway = underway.get(view.company_id) if view.company_id else None
        view.requalify = tags.get(view.company_id) if view.company_id else None
    return views, total


def _pair(suggester: owner_suggestions.Suggester | None, row: SourcingAccountRecord) -> tuple[PersonRef | None, PersonRef | None]:
    """The suggested AE and SDR. Whoever's chosen already is shown as chosen, so nothing's suggested in their place. The SDR goes by where the
    account's prospects are (owner_suggestions.backlog_sdr_for)."""
    if suggester is None:
        return None, None
    ae = None if row.assigned_ae_id else suggester.next_for(row)
    sdr = None if row.assigned_sdr_id else suggester.backlog_sdr_for(row.company_id)
    return ae, sdr


def _evidence_url(payload: dict[str, Any]) -> str | None:
    evidence = payload.get("evidence")
    for item in evidence if isinstance(evidence, list) else []:
        url = item.get("url") if isinstance(item, dict) else item
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            return url
    return None


def _needs_owner(section: str) -> Any:
    return (*_listed(section, UNASSIGNED_STATUSES), _a.high_intent.is_(True), _a.assigned_ae_id.is_(None))


async def action_items(session: AsyncSession, section: str, today: date) -> list[ActionItem]:
    rows = list((await session.scalars(select(_a).where(*_needs_owner(section)).order_by(rank_expression().desc(), func.lower(_a.company_name)))).all())
    # Deals belong to sales; a hot one with no active owner would otherwise reach nobody.
    deals = await intent_alerts.unowned_deal_alerts(session, today) if section == "sales" else []
    suggester = await owner_suggestions.suggester(session, [item.company_id for item in [*rows, *(deal for _, deal in deals)]])
    found = []
    for row in rows:
        payload = row.high_intent_payload if isinstance(row.high_intent_payload, dict) else {}
        found.append(ActionItem(
            id=row.id, company_name=row.company_name, domain=row.domain, motion=row.motion, trigger=str(payload.get("title") or "High intent"), why_now=payload.get("why_now"),
            evidence_url=_evidence_url(payload), suggested_ae=suggester.next_for(row),
        ))  # fmt: skip
    for alert, deal in deals:
        payload = alert.payload if isinstance(alert.payload, dict) else {}
        found.append(ActionItem(
            id=alert.id, kind="deal", deal_id=deal.id, alert_id=alert.id, company_name=deal.name, domain=alert.domain, motion=None, trigger=alert.title or "High intent", why_now=payload.get("why_now"),
            evidence_url=_evidence_url(payload), suggested_ae=suggester.next_for(deal),
        ))  # fmt: skip
    return found


async def thin_accounts(session: AsyncSession, section: str) -> list[ThinAccount]:
    """Looked for, and short of what a rep needs. They stay here until someone's approved or added enough people (spec 20.6)."""
    rows = list((await session.scalars(
        select(_a).join(AccountRecord, AccountRecord.id == _a.company_id).where(*_listed(section, UNASSIGNED_STATUSES), _a.assigned_ae_id.is_(None), AccountRecord.prospected_at.is_not(None)).order_by(rank_expression().desc(), func.lower(_a.company_name))
    )).all())  # fmt: skip
    states = await prospect_readiness.for_companies(session, [row.company_id for row in rows])
    return [
        ThinAccount(id=row.id, company_name=row.company_name, domain=row.domain, ready=states[row.company_id].ready, pending=states[row.company_id].pending, missing=states[row.company_id].missing)
        for row in rows if not states[row.company_id].complete
    ]  # fmt: skip


async def action_item_count(session: AsyncSession, section: str, today: date) -> int:
    accounts = await session.scalar(select(func.count()).select_from(_a).where(*_needs_owner(section))) or 0
    thin = len(await thin_accounts(session, section))
    return accounts + thin + (len(await intent_alerts.unowned_deal_alerts(session, today)) if section == "sales" else 0)


async def overview(session: AsyncSession, section: str, today: date) -> BacklogOverview:
    counted = dict((await session.execute(select(_a.status, func.count()).where(*_listed(section, tuple(status for statuses in VIEW_STATUSES.values() for status in statuses))).group_by(_a.status))).tuples().all())
    unassigned = sum(counted.get(status, 0) for status in UNASSIGNED_STATUSES)
    floor = sourcing_settings.windows_of(await sourcing_settings.load(session))["backlog_floor"]
    _, plan = await plan_rules.in_force(session, today)
    _, quarter = quarter_of(today, plan.fiscal_year_start_month)  # the window is the three-month block; it keeps its calendar-quarter name whatever month the fiscal year starts in
    opens_on = quarter.end - timedelta(days=_WINDOW_DAYS)
    return BacklogOverview(
        section=section, unassigned=unassigned, snoozed=counted.get("snoozed", 0), assigned=counted.get("assigned", 0), dismissed=counted.get("dismissed", 0), floor=floor, below_floor=unassigned < floor,
        window=AssignmentWindow(open=opens_on <= today <= quarter.end, quarter=f"Q{(quarter.start.month - 1) // 3 + 1}", opens_on=opens_on, closes_on=quarter.end), action_items=await action_items(session, section, today), thin_accounts=await thin_accounts(session, section),
    )  # fmt: skip


async def ensure_companies(session: AsyncSession, actor: Actor, rows: list[SourcingAccountRecord], *, hidden: bool = False) -> dict[str, uuid.UUID]:
    """A company for every row, creating what the CRM doesn't have. Commits, as creating accounts does.

    ``hidden`` is for one that's only here so its contacts have somewhere to go: it stays off the Accounts list until it has an owner.
    """
    domains = [row.domain for row in rows if not row.company_id]
    found = await accounts_repo.find_by_domains(session, domains)
    missing = {row.domain.lower(): row for row in rows if not row.company_id and row.domain.lower() not in found}
    if missing:
        await accounts_service.create_accounts(
            session, actor, [accounts_service.NewAccount(row.company_name, domain, "studio_research", {**(row.research or {}), **({"hidden_until_assigned": True} if hidden else {})}) for domain, row in missing.items()], batch_label="Account Sourcing",
            qualified=True,
        )  # fmt: skip
        found = await accounts_repo.find_by_domains(session, domains)
    return found


async def still_waiting(session: AsyncSession, company_ids: list[uuid.UUID]) -> int:
    """Prospects still waiting for review at these accounts (spec 51.2 step 3)."""
    if not company_ids:
        return 0
    return int(await session.scalar(select(func.count()).select_from(ProspectRecord).where(ProspectRecord.company_id.in_(company_ids), ProspectRecord.prospect_status == "pending_review")) or 0)


def _after_ae(row: SourcingAccountRecord) -> str:
    """An account leaves Unassigned only with both an AE and an SDR, in either order (Annie, 5 Nov). Until then it stays listed with who's
    chosen, and its AE is written and told as soon as they're picked. A partner account has no SDR."""
    if row.section == "partner" or row.assigned_sdr_id:
        return "assigned"
    return row.status if row.status in UNASSIGNED_STATUSES else "backlog"


async def move_previews(session: AsyncSession, allowed: set[str], ids: list[uuid.UUID], ae_id: uuid.UUID) -> list[MovePreview]:
    """What picking this AE would move, for the confirmation. Rows that stay where they are aren't listed."""
    ae = await session.get(UserRecord, ae_id)
    if ae is None or not ae.is_active:
        raise Unprocessable("That person isn't an active teammate.")
    partner_ae = workspace.CAPABILITY in await capabilities_for(session, ae.role, ae.id)
    team = await workspace.partnerships_team(session)
    found = []
    for row in await locked_rows(session, allowed, ids):
        side = move_sides.target_side(row, ae, partner_ae, team) if row.status in (*UNASSIGNED_STATUSES, "snoozed") else None
        if side is not None:
            found.append(await move_sides.preview(session, row, side))
    return found


async def _has_partner_sdr(session: AsyncSession, row: SourcingAccountRecord, *, row_sdr: bool = True) -> bool:
    """A partner account leaves the backlog with an SDR as well as an AE: one chosen on the row, one already on its partner row, or Settings' default
    (spec 46.4: with none of them it would reach Partnerships with nobody to prospect it)."""
    if row_sdr and row.assigned_sdr_id:
        return True
    if row.company_id and await session.scalar(select(W.sdr_id).where(W.company_id == row.company_id, W.workspace == workspace.PARTNER)):
        return True
    settings = await session.get(SourcingSettingsRecord, 1)
    return bool(settings and settings.partner_default_sdr_id)


async def assign(
    session: AsyncSession, actor: Actor, allowed: set[str], ids: list[uuid.UUID], ae_id: uuid.UUID, now: datetime, *, anyway: bool = False, confirm_move: bool = False, move_motion: str | None = None,
) -> Outcome:
    ae = await session.get(UserRecord, ae_id)
    if ae is None or not ae.is_active:
        raise Unprocessable("That person isn't an active teammate.")
    candidates = await locked_rows(session, allowed, ids)
    # A pick that would take an account to the other side moves nothing until a person confirmed it (A9b, Rakesh 15 Nov). Checked first, so a refusal changes nothing.
    partner_ae = workspace.CAPABILITY in await capabilities_for(session, ae.role, ae.id)
    team = await workspace.partnerships_team(session)
    moves = {row.id: side for row in candidates if row.status in (*UNASSIGNED_STATUSES, "snoozed") and (side := move_sides.target_side(row, ae, partner_ae, team)) is not None}
    if moves and not confirm_move:
        raise Conflict(MOVE_NEEDS_CONFIRMATION + " " + "; ".join(move_sides.sentence(row.company_name, moves[row.id]) for row in candidates if row.id in moves))
    if moves:
        for side in set(moves.values()):
            move_sides.motion_for(side, move_motion)
    # Annie reviews before she assigns. What's left after "Assign anyway" goes to the AE to decide (prospects/deciders.py).
    waiting = await still_waiting(session, [row.company_id for row in candidates if row.company_id and row.status in (*UNASSIGNED_STATUSES, "snoozed")])
    if waiting and not anyway:
        raise Conflict(f"{waiting} {'prospect is' if waiting == 1 else 'prospects are'} still waiting. Assign anyway?")
    companies = await ensure_companies(session, actor, [row for row in candidates if row.status in (*UNASSIGNED_STATUSES, "snoozed")])
    outcome = Outcome()
    # Creating companies committed, so the rows are locked again before they change.
    from gtm.modules.migration import older_backlog

    underway = await older_backlog.underway(session, [row.company_id for row in candidates if row.company_id])
    for row in await locked_rows(session, allowed, ids):
        if row.status not in (*UNASSIGNED_STATUSES, "snoozed"):
            outcome.skipped.append({"company": row.company_name, "reason": f"Already {row.status.replace('_', ' ')}"})
            continue
        if row.company_id in underway:
            outcome.skipped.append({"company": row.company_name, "reason": "Prospecting is underway: pick its AE and SDR on the row, and it goes to them when it finishes."})
            continue
        row.company_id = row.company_id or companies.get(row.domain.lower())
        # A row that ends up in Partnerships needs a partner SDR (row, partner row or Settings' default). A move to Partnerships clears the row's own SDR, so it can't count.
        if moves.get(row.id, row.section) == "partner" and not await _has_partner_sdr(session, row, row_sdr=row.id not in moves):
            outcome.skipped.append({"company": row.company_name, "reason": "Pick an SDR for this partner account first (Assign SDR), or set the default partner SDR in Settings"})
            continue
        if row.id in moves:
            # Confirmed: the account lives on one side from here (move_sides.py). The ordinary assignment below is that side's.
            await move_sides.move(session, actor.name or "Someone", actor.user_id, row, moves[row.id], move_sides.motion_for(moves[row.id], move_motion), now)
        row.status, row.assigned_ae_id, row.assigned_at, row.assign_synced_at, row.snoozed_until, row.updated_at = _after_ae(row), ae_id, now, None, None, now
        if row.section == "partner" and row.company_id:
            # Partnerships' own owner, never the sales AE or sales outreach (spec 46.4). Nothing is left for the sales sync.
            await partner_sourcing.own(session, row.company_id, ae_id, row.research, row.motion, row.tier, actor.user_id, now, row.assigned_sdr_id)
            await outreach_campaign.on_assigned(session, row, now)
            row.assign_synced_at = now
        await carry_and_fill_motion(session, row, actor.user_id, now)  # after a confirmed move the row carries the motion chosen in the confirmation; an account still without one gets the respective one
        await prospect_queueing.on_assignment(session, row, now)
        from gtm.modules.intake import follow_up as lead_follow_up
        from gtm.modules.sourcing import returning

        await lead_follow_up.converted(session, row, actor.user_id, now)

        await returning.annie_approved(session, [row.company_id] if row.company_id else [], actor.user_id, now)
        outcome.changed += 1
    await session.commit()
    return outcome


async def assign_sdr(session: AsyncSession, allowed: set[str], ids: list[uuid.UUID], sdr_id: uuid.UUID, now: datetime) -> Outcome:
    """Annie's Assign SDR, next to Assign AE. Unassigned or assigned alike: it changes only the SDR, never the AE or the status."""
    sdr = await session.get(UserRecord, sdr_id)
    if sdr is None or not sdr.is_active or sdr.role not in deal_owners.CAN_OWN:
        raise Unprocessable("That person isn't an active teammate who can be an SDR.")
    outcome = Outcome()
    works_in_partnerships = workspace.CAPABILITY in await capabilities_for(session, sdr.role, sdr.id)
    for row in await locked_rows(session, allowed, ids):
        if row.status == "dismissed":
            outcome.skipped.append({"company": row.company_name, "reason": "Dismissed"})
            continue
        if row.section == "partner" and not works_in_partnerships:
            outcome.skipped.append({"company": row.company_name, "reason": f"{sdr.name} doesn't work in Partnerships: pick someone who does"})
            continue
        if row.section == "partner":
            # Partnerships' own SDR: kept on the row until its AE is picked, and on the partner row at once if it has one.
            partner_row = await session.scalar(select(W).where(W.company_id == row.company_id, W.workspace == workspace.PARTNER).with_for_update()) if row.company_id else None
            row.assigned_sdr_id, row.sdr_synced_at, row.updated_at = sdr_id, now, now
            if partner_row is not None:
                partner_row.sdr_id, partner_row.updated_at = sdr_id, now
            outcome.changed += 1
            continue
        row.assigned_sdr_id, row.sdr_synced_at, row.updated_at = sdr_id, None, now
        if row.assigned_ae_id and row.status in UNASSIGNED_STATUSES:
            row.status = "assigned"  # the AE was picked first: with an SDR too, it leaves Unassigned
        outcome.changed += 1
    await session.commit()
    return outcome


async def snooze(session: AsyncSession, allowed: set[str], ids: list[uuid.UUID], until: date, today: date, now: datetime) -> Outcome:
    if until <= today:
        raise Unprocessable("Snooze until a day in the future.")
    outcome = Outcome()
    for row in await locked_rows(session, allowed, ids):
        if row.status not in (*UNASSIGNED_STATUSES, "snoozed"):
            outcome.skipped.append({"company": row.company_name, "reason": f"Already {row.status.replace('_', ' ')}"})
            continue
        if row.assigned_ae_id:
            outcome.skipped.append({"company": row.company_name, "reason": "It has an AE: pick its SDR to finish assigning it"})
            continue
        row.status, row.snoozed_until, row.updated_at = "snoozed", until, now
        outcome.changed += 1
    await session.commit()
    return outcome


async def dismiss(session: AsyncSession, allowed: set[str], ids: list[uuid.UUID], reason: str, now: datetime) -> Outcome:
    cleaned = reason.strip()
    if not cleaned:
        raise Unprocessable("Say why it's dismissed.")
    outcome = Outcome()
    for row in await locked_rows(session, allowed, ids):
        if row.status not in (*UNASSIGNED_STATUSES, "snoozed"):
            outcome.skipped.append({"company": row.company_name, "reason": f"Already {row.status.replace('_', ' ')}"})
            continue
        if row.assigned_ae_id:
            outcome.skipped.append({"company": row.company_name, "reason": "It has an AE: pick its SDR to finish assigning it"})
            continue
        row.status, row.dismissed_reason, row.snoozed_until, row.updated_at = "dismissed", cleaned, None, now
        outcome.changed += 1
    await session.commit()
    return outcome


async def wake_snoozed(session: AsyncSession, today: date) -> int:
    """A snoozed account whose date has come is back in the backlog, and re-qualified on today's criteria (sourcing/returning.py)."""
    from gtm.modules.sourcing import returning

    rows = (await session.scalars(select(_a).where(_a.status == "snoozed", _a.snoozed_until <= today).with_for_update(skip_locked=True))).all()
    now = utc_now_naive()
    for row in rows:
        row.status, row.snoozed_until = "backlog", None
        await returning.came_back(session, row.company_id, returning.SNOOZE, now, sourcing_account_id=row.id)
    await session.commit()
    return len(rows)


async def pending_assignments(session: AsyncSession, limit: int = 50) -> list[SourcingAccountRecord]:
    """Sales rows with an AE whose account owner the classic app hasn't written yet. That's an assigned row, or one still in Unassigned
    waiting for its SDR (the AE is written as soon as they're picked).

    A partner row is left out: writing it would put the assignee on the company's sales AE and start sales outreach (spec 46.4).
    It waits, assigned and unsynced, until Partnerships writes its own owner.
    """
    return list((await session.scalars(
        select(_a).where(_a.status.in_(("assigned", *UNASSIGNED_STATUSES)), _a.section != "partner", _a.assign_synced_at.is_(None), _a.company_id.is_not(None), _a.assigned_ae_id.is_not(None)).order_by(_a.assigned_at).limit(limit).with_for_update(skip_locked=True)
    )).all())  # fmt: skip


async def pending_sdr_assignments(session: AsyncSession, limit: int = 50) -> list[SourcingAccountRecord]:
    """Rows whose chosen SDR the account doesn't have yet. One with no account waits until assigning creates it."""
    return list((await session.scalars(
        select(_a).where(_a.assigned_sdr_id.is_not(None), _a.sdr_synced_at.is_(None), _a.section != "partner", _a.company_id.is_not(None)).order_by(_a.updated_at).limit(limit).with_for_update(skip_locked=True)
    )).all())  # fmt: skip
