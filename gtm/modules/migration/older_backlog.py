"""Approving an older account (Rakesh, 4 Nov): it goes to the Account Backlog marked "Prospecting underway" while its
prospecting runs, Annie picks its AE and SDR right there, and when prospecting finishes it goes to them, who are told "A new
account has been assigned to you". If nobody was picked by then, it stays in the backlog and is assigned the usual way.
Annie can also nudge an account's current owners without changing them.

The suggestion is whoever worked the account before and is still on the team: its AE or SDR, else the active rep with the
most touches there, else whoever has the fewest accounts.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import handover, nudge
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.suggest import Suggester, suggester
from gtm.modules.migration import eligibility
from gtm.modules.migration.models import MigrationAccountPlanRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.schemas import BacklogUnderway
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import REVIEW_CAPABILITY
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

UNDERWAY = (eligibility.APPROVED, eligibility.QUEUED, eligibility.RUNNING)
WAITING = ("backlog", "approved", "snoozed")  # the backlog row of an approved older account while it waits
OWNERS_KEY = "owners_on_done"
NOTE = "Approved from Older accounts to review"
ASSIGNED_TITLE = "A new account has been assigned to you"
_p = MigrationAccountPlanRecord
_a = SourcingAccountRecord
# The active reps with the most touches on the account's people, by role: who worked it before.
_WORKED = text(
    "SELECT co.company_id, u.id, u.role, count(*) AS touches FROM activities a JOIN contacts co ON co.id = a.contact_id JOIN users u ON u.id = a.created_by_id "
    "WHERE co.company_id = ANY(:ids) AND u.is_active AND u.role IN ('ae', 'sdr') GROUP BY co.company_id, u.id, u.role ORDER BY touches DESC"
)


def stopped() -> Any:
    """Accounts whose approved prospecting mustn't run (CRM Agent, 5 Nov: nothing set aside spends credits): deleted, or whose
    latest sales backlog row was dismissed or set aside. Checked when prospecting picks, with eligibility.set_aside."""
    latest = (
        select(_a.company_id, _a.status).where(_a.section == "sales", _a.is_test.is_(False), _a.company_id.is_not(None))
        .distinct(_a.company_id).order_by(_a.company_id, _a.updated_at.desc())
    ).subquery()  # fmt: skip
    return select(latest.c.company_id).where(latest.c.status.in_(("dismissed", "ignored"))).union(select(AccountRecord.id).where(AccountRecord.deleted_at.is_not(None)))


async def underway_ids(session: AsyncSession, company_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    return set((await session.scalars(select(_p.company_id).where(_p.company_id.in_(company_ids), _p.status.in_(UNDERWAY)))).all()) if company_ids else set()


class OwnersAfterProspecting(BaseModel):
    ae_id: uuid.UUID | None = None
    sdr_id: uuid.UUID | None = None


class OwnersNudged(BaseModel):
    told: list[str]
    left: list[str]  # owners who have left, so weren't told


def _require(actor: Actor) -> None:
    if not actor.can(REVIEW_CAPABILITY["sales"]):
        raise Forbidden("Only someone who reviews sales accounts can decide this.")


async def place(session: AsyncSession, company: AccountRecord, actor: Actor, now: datetime) -> SourcingAccountRecord:
    """The account's sales backlog row, made or brought back. One already assigned is left as it is."""
    domain = root_domain(company.domain) or (company.domain or "").lower()
    row = await session.scalar(select(_a).where(_a.section == "sales", func.lower(_a.domain) == domain, _a.is_test.is_(False)).order_by(_a.created_at.desc()).limit(1))
    note = {"reason": NOTE, "by": actor.name, "at": now.isoformat()}
    if row is None:
        row = _a(
            id=uuid.uuid4(), section="sales", motion="M1", domain=domain, company_name=company.name, company_id=company.id, status="backlog", research={}, research_history=[], routing_notes=[note],
            review_loop_state="none", backlog_at=now, created_at=now, updated_at=now, prospect_requested_at=now,
        )  # fmt: skip
        session.add(row)
        return row
    if row.status != "assigned":
        row.status, row.backlog_at, row.snoozed_until = "backlog", now, None
    row.company_id = row.company_id or company.id
    # Its prospecting is the older review's own run: the backlog's planner mustn't start a second (prospect_runs.planning).
    row.prospect_requested_at = row.prospect_requested_at or now
    row.routing_notes, row.updated_at = [*(row.routing_notes or []), note], now
    return row


async def _worked(session: AsyncSession, company_ids: list[uuid.UUID]) -> dict[tuple[uuid.UUID, str], uuid.UUID]:
    found: dict[tuple[uuid.UUID, str], uuid.UUID] = {}
    for row in (await session.execute(_WORKED, {"ids": company_ids})).all() if company_ids else []:
        found.setdefault((row.company_id, row.role), row.id)
    return found


def _ref(chosen: dict, key: str, names: dict) -> PersonRef | None:
    who = uuid.UUID(chosen[key]) if chosen.get(key) else None
    return PersonRef(id=who, name=names.get(who, "")) if who else None


def _first_active(suggest: Suggester, *candidates: uuid.UUID | None) -> uuid.UUID | None:
    return next((who for who in candidates if who in suggest.people), None)


async def underway(session: AsyncSession, company_ids: list[uuid.UUID]) -> dict[uuid.UUID, BacklogUnderway]:
    """For the backlog: the accounts whose older-review prospecting is still running, with who's picked and who's suggested."""
    plans = {row.company_id: row for row in (await session.scalars(select(_p).where(_p.company_id.in_(company_ids), _p.status.in_(UNDERWAY)))).all()} if company_ids else {}
    if not plans:
        return {}
    accounts = {row.id: row for row in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(list(plans))))).all()}
    worked = await _worked(session, list(plans))
    aes, sdrs = await suggester(session, sdr=False), await suggester(session, sdr=True)
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name))).tuples().all())
    found = {}
    for company_id, plan in plans.items():
        account = accounts.get(company_id)
        chosen = (plan.detail or {}).get(OWNERS_KEY) or {}
        ae = aes.pick(_first_active(aes, account.assigned_to_id if account else None, worked.get((company_id, "ae"))))
        sdr = sdrs.pick(_first_active(sdrs, account.sdr_id if account else None, worked.get((company_id, "sdr"))), with_ae=ae.id if ae else None)
        found[company_id] = BacklogUnderway(chosen_ae=_ref(chosen, "ae", names), chosen_sdr=_ref(chosen, "sdr", names), suggested_ae=ae, suggested_sdr=sdr)
    return found


async def choose(session: AsyncSession, actor: Actor, backlog_id: uuid.UUID, body: OwnersAfterProspecting, now: datetime) -> BacklogUnderway:
    """Who gets it when prospecting finishes. Nothing moves yet."""
    _require(actor)
    row = await session.get(_a, backlog_id)
    if row is None or row.company_id is None:
        raise NotFound("That backlog account isn't there any more.")
    plan = await session.get(_p, row.company_id, with_for_update=True)
    if plan is None or plan.status not in UNDERWAY:
        raise Unprocessable("Prospecting has finished: assign it the usual way.")
    ae = await handover.active_person(session, body.ae_id, sdr=False)
    sdr = await handover.active_person(session, body.sdr_id, sdr=True)
    plan.detail = {**(plan.detail or {}), OWNERS_KEY: {"ae": str(ae.id) if ae else None, "sdr": str(sdr.id) if sdr else None, "by": str(actor.user_id)}}
    plan.updated_at = now
    await session.commit()
    return (await underway(session, [row.company_id]))[row.company_id]


async def finish(session: AsyncSession, plan: MigrationAccountPlanRecord, now: datetime) -> list[str]:
    """Prospecting finished (or failed): the chosen AE and SDR take the account, with every prospect, and are told. Returns who was told."""
    chosen = (plan.detail or {}).get(OWNERS_KEY) or {}
    if not chosen.get("ae") and not chosen.get("sdr"):
        return []
    account = await session.get(AccountRecord, plan.company_id)
    if account is None:
        return []
    people = {person.id: person for person in (await session.scalars(select(UserRecord).where(UserRecord.id.in_([uuid.UUID(chosen[k]) for k in ("ae", "sdr") if chosen.get(k)]), UserRecord.is_active.is_(True)))).all()}
    ae, sdr = (people.get(uuid.UUID(chosen[key])) if chosen.get(key) else None for key in ("ae", "sdr"))
    company_id, name = account.id, account.name
    await handover.hand_over(session, account, now, ae=ae, sdr=sdr)
    row = await session.scalar(select(_a).where(_a.company_id == company_id, _a.section == "sales", _a.is_test.is_(False), _a.status.in_(("backlog", "approved", "snoozed"))).limit(1))
    if row is not None and ae is not None:
        from gtm.modules.linkedin_watch import signals_run
        from gtm.modules.outreach import campaign as outreach_campaign

        row.status, row.assigned_ae_id, row.assigned_at, row.assign_synced_at, row.updated_at = "assigned", ae.id, now, now, now
        await outreach_campaign.on_assigned(session, row, now)
        await signals_run.first_items(session, row, now)
    told = []
    for person in (ae, sdr):
        if person is not None and await nudge.send(session, person.id, company_id, ASSIGNED_TITLE, f"{name} is yours: its prospecting has finished.", now, dedupe="assigned"):
            told.append(person.name)
    plan.detail = {**(plan.detail or {}), OWNERS_KEY: {**chosen, "done_at": now.isoformat()}}
    return told


async def nudge_owners(session: AsyncSession, actor: Actor, company_id: uuid.UUID, intent_title: str | None, signals: list[str], now: datetime) -> OwnersNudged:
    """Tells the account's current AE and SDR to look again, with its signal. Owners don't change; one who has left is named, not told."""
    _require(actor)
    account = await session.get(AccountRecord, company_id)
    if account is None:
        raise NotFound("That account isn't in the CRM any more.")
    people = {person.id: person for person in (await session.scalars(select(UserRecord).where(UserRecord.id.in_([who for who in (account.assigned_to_id, account.sdr_id) if who])))).all()}
    told, left = [], []
    for who in dict.fromkeys(who for who in (account.assigned_to_id, account.sdr_id) if who):
        person = people.get(who)
        if person is None or not person.is_active:
            left.append(person.name if person else "A removed user")
        elif await nudge.send(session, who, account.id, f"{actor.name} asks you to look at {account.name} again", nudge.why_now(intent_title, signals), now, dedupe=f"older_nudge:{now:%Y%m%d}"):
            told.append(person.name)
    await session.commit()
    return OwnersNudged(told=told, left=left)
