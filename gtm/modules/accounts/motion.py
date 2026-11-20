"""An account's motion (M1 Enterprise, M2 Mid-market & SMB, M4 Support automation on the Sales side; M3 SI partners, M5 Partners on the
Partnerships side), and the one place that changes it (R24, 15 Nov).

One source of truth per workspace, no third copy: Sales keeps it on ``companies.motion``, Partnerships on ``company_workspace.motion``,
and a company in both has both. ``companies.icp_motion`` is the ICP verdict's opinion only; nothing here writes it.

A person's value stays: ``companies.motion_set_by_id`` holds who set the Sales one (null while a machine did), and for the partner
row the latest history line with a person on it that still matches. A machine (Approve, Account Backlog assign, a later run) never
overwrites it: it leaves a note on the sourcing row it came from instead. Every change is a line in ``account_motion_history``.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import and_, exists, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountMotionChange, AccountRecord, CompanyWorkspaceRecord
from gtm.modules.sourcing.vocabulary import MOTION_LABELS, SECTION_OF
from gtm.platform import workspace as workspaces
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

# The workspace each side's motions belong to: the sourcing vocabulary's sections are the same two sides.
SIDE_OF_WORKSPACE: dict[str, str] = {workspaces.SALES: "sales", workspaces.PARTNER: "partner"}
Outcome = Literal["set", "unchanged", "kept", "invalid"]


def motions_for(workspace: str) -> tuple[str, ...]:
    """The motions a workspace's accounts may carry: sales M1, M2, M4; partner M3, M5."""
    side = SIDE_OF_WORKSPACE.get(workspace)
    return tuple(motion for motion, section in SECTION_OF.items() if section == side) if side else ()


def label(motion: str | None) -> str | None:
    return MOTION_LABELS.get(motion, motion) if motion else None


def effective(company: AccountRecord, workspace: str, partner_row: CompanyWorkspaceRecord | None = None) -> str | None:
    """The motion the workspace shows for the company. Sales: the company's. Partnerships: its partner row's (pass the row; none means unset)."""
    if workspace == workspaces.SALES:
        return company.motion or None
    return (partner_row.motion if partner_row is not None else None) or None


@dataclass(frozen=True)
class MotionChange:
    outcome: Outcome
    before: str | None
    after: str | None


async def _partner_row(session: AsyncSession, company_id: uuid.UUID) -> CompanyWorkspaceRecord | None:
    return await session.scalar(
        select(CompanyWorkspaceRecord).where(CompanyWorkspaceRecord.company_id == company_id, CompanyWorkspaceRecord.workspace == workspaces.PARTNER).with_for_update()
    )


async def set_by_person(session: AsyncSession, company: AccountRecord, workspace: str, current: str | None) -> bool:
    """Whether a person, not a machine, put the workspace's current motion there."""
    if not current:
        return False
    if workspace == workspaces.SALES:
        return company.motion_set_by_id is not None
    latest = await session.scalar(
        select(AccountMotionChange).where(AccountMotionChange.company_id == company.id, AccountMotionChange.workspace == workspace).order_by(AccountMotionChange.changed_at.desc(), AccountMotionChange.id).limit(1)
    )
    return latest is not None and latest.changed_by_id is not None and latest.to_motion == current


async def set_motion(
    session: AsyncSession,
    company: AccountRecord,
    workspace: str,
    motion: str | None,
    by: uuid.UUID | None,
    reason: str | None,
    machine: bool = False,
    *,
    note_on=None,
    now: datetime | None = None,
) -> MotionChange:
    """Give the company's workspace a motion, and record it. Flushes, never commits.

    A person's change (``machine=False``) must name a motion valid for the workspace (sales M1, M2, M4; partner M3, M5), or None to clear it,
    else Unprocessable; it is marked as theirs and stays. A machine's (``machine=True``) is meant to never fail its caller: a motion that isn't
    valid for the workspace is "invalid" and writes nothing; one over a person's value is "kept", and ``note_on`` (the sourcing row it came
    from) gets a note saying so. A machine fills an empty value or follows an earlier machine's. Partnerships needs the company's partner row:
    without one, a person's change is Unprocessable and a machine's is "invalid".
    """
    now = now or utc_now_naive()
    allowed = motions_for(workspace)
    if not allowed:
        raise Unprocessable("The workspace is Sales or Partnerships.")
    if motion is not None and motion not in allowed:
        if machine:
            return MotionChange("invalid", effective(company, workspace, await _partner_row(session, company.id) if workspace == workspaces.PARTNER else None), None)
        side = "Sales" if workspace == workspaces.SALES else "Partnerships"
        raise Unprocessable(f"{side} accounts take {', '.join(MOTION_LABELS[m] for m in allowed)}.")
    if motion is None and machine:
        return MotionChange("invalid", None, None)
    row = await _partner_row(session, company.id) if workspace == workspaces.PARTNER else None
    if workspace == workspaces.PARTNER and row is None:
        if machine:
            return MotionChange("invalid", None, None)
        raise Unprocessable("That isn't a partner account.")
    before = effective(company, workspace, row)
    if before == motion:
        return MotionChange("unchanged", before, motion)
    if machine and await set_by_person(session, company, workspace, before):
        if note_on is not None:
            from gtm.modules.sourcing.review import note_on as add_note

            add_note(session, note_on, by, f"Motion kept at {label(before)}: a person set it, so the sourcing result's {label(motion)} was not applied.", "note", now)
        return MotionChange("kept", before, before)
    if workspace == workspaces.SALES:
        company.motion = motion
        company.motion_set_by_id, company.motion_set_at = (None if machine else by), now
        company.updated_at = now
    else:
        assert row is not None
        row.motion, row.updated_at = motion, now
    session.add(AccountMotionChange(id=uuid.uuid4(), company_id=company.id, workspace=workspace, from_motion=before, to_motion=motion, changed_by_id=None if machine else by, changed_at=now, reason=(reason or "").strip() or None))
    await session.flush()
    return MotionChange("set", before, motion)


async def carry_from_sourcing(session: AsyncSession, row, by: uuid.UUID | None, now: datetime | None = None) -> MotionChange | None:
    """Approve and Account Backlog assign: the sourcing row's motion becomes the account's, on the row's own side, as a machine's value.

    Never blocks the decision it rides on: a row with no account yet or no motion does nothing, and any failure is rolled back on its own savepoint.
    """
    if not getattr(row, "company_id", None) or not row.motion or row.is_test:
        return None
    workspace = workspaces.PARTNER if row.section == "partner" else workspaces.SALES
    try:
        async with session.begin_nested():
            company = await session.get(AccountRecord, row.company_id)
            if company is None:
                return None
            return await set_motion(session, company, workspace, row.motion, by, f"Carried from the {row.section} sourcing result", machine=True, note_on=row, now=now)
    except Exception:  # noqa: BLE001 - a motion write must never block an approval
        return None


async def copy_from_verdict(session: AsyncSession, company: AccountRecord, motion: str | None, by: uuid.UUID | None, now: datetime | None = None) -> MotionChange | None:
    """A research verdict just wrote ``icp_motion``: a Sales account with NO motion gets it as its motion too (Rakesh, 19 Nov 2026), as a machine's value with a history line.

    Never overwrites: any motion already there, a person's or a machine's, stays. Only a motion valid for Sales (M1, M2, M4) counts, and a partner-only company (Partnerships'
    alone, never listed in Sales) is left out, so Partnerships' accounts never get a Sales motion. A verdict with no motion does nothing here: the numbers rule belongs to the accept
    paths and the backfill, not to every verdict. Writes nothing on its own beyond the account row and the history line (flushes, never commits); never blocks the verdict.
    """
    if motion not in motions_for(workspaces.SALES) or (company.motion or "").strip():
        return None
    from gtm.modules.accounts.partner_only import partner_only_ids

    try:
        async with session.begin_nested():  # a failed query is undone on its own: without it Postgres would fail the verdict's whole transaction
            if await session.scalar(select(AccountRecord.id).where(AccountRecord.id == company.id, AccountRecord.id.in_(partner_only_ids()))) is not None:
                return None
    except Exception:  # noqa: BLE001 - the verdict must never fail on this: skip the copy, keep the verdict
        return None
    change, _ = await fill_if_empty(session, company, offered=motion, by=by, why="the ICP verdict", now=now, how="Copied from", offered_as="its motion")
    return change


async def fill_if_empty(session: AsyncSession, company: AccountRecord, *, offered: str | None, by: uuid.UUID | None, why: str, now: datetime | None = None, how: str = "Accepted from", offered_as: str | None = None) -> tuple[MotionChange | None, str]:
    """Annie accepted this account (market research or a marketing lead): give a Sales account that has NO motion the respective one (Rakesh, 19 Nov 2026).

    Never overwrites: any motion already there, a person's or a machine's, stays and nothing is written. The motion comes from, in order: ``offered`` (the sourcing row's or the lead's),
    the account's ``icp_motion``, then its own numbers (motion_rule.from_numbers; employees, revenue or ARR estimate, funding; nothing is looked up). Written as a machine's value through
    set_motion, so the history says why. Returns (change, note): change is None when nothing was written, and note says why an empty account stays empty (for the person to see and for the
    backfill's Unset list). Sales only: Partnerships' motions (M3, M5) are not derivable from numbers, and a partner row already carries its row's or lead's own motion. Never blocks the accept.
    """
    from gtm.modules.accounts import motion_rule
    from gtm.modules.sourcing.models import SourcingAccountRecord as Sourcing

    now = now or utc_now_naive()
    try:
        async with session.begin_nested():
            if (company.motion or "").strip():
                return None, ""
            valid = motions_for(workspaces.SALES)
            if offered in valid:
                rule, motion = offered_as or ("the sourcing result" if why == "market research" else "the lead"), offered
            elif company.icp_motion in valid:
                rule, motion = "the ICP verdict", company.icp_motion
            else:
                row = (await session.execute(select(Sourcing.revenue_best_usd, Sourcing.funding_total_usd).where(Sourcing.company_id == company.id, Sourcing.section == "sales", Sourcing.is_test.is_(False)).order_by(Sourcing.updated_at.desc()).limit(1))).first()
                revenue = row.revenue_best_usd if row and row.revenue_best_usd is not None else company.arr_estimate
                found, reason = motion_rule.from_numbers(company.employee_count, float(revenue) if revenue is not None else None, float(row.funding_total_usd) if row and row.funding_total_usd is not None else None)
                if found is None:
                    return None, f"Motion left empty after accepting from {why}: {reason}"
                rule, motion = "its numbers", found
            change = await set_motion(session, company, workspaces.SALES, motion, by, f"{how} {why}: {rule}", machine=True, now=now)
            return (change if change.outcome == "set" else None), ""
    except Exception:  # noqa: BLE001 - a motion write must never block an accept
        return None, ""


def in_motions(company_id, motions: tuple[str, ...]):
    """A list filter on the account's own motion ("__empty__" for none), in the workspace being worked: the company's in Sales, its partner row's in Partnerships."""
    real = [m for m in motions if m != "__empty__"]
    if workspaces.current() == workspaces.PARTNER:
        row = (CompanyWorkspaceRecord.company_id == company_id) & (CompanyWorkspaceRecord.workspace == workspaces.PARTNER)
        has, none = exists().where(row, CompanyWorkspaceRecord.motion.in_(real or [""])), ~exists().where(row, CompanyWorkspaceRecord.motion.is_not(None), CompanyWorkspaceRecord.motion != "")
    else:
        has = company_id.in_(select(AccountRecord.id).where(AccountRecord.motion.in_(real or [""])))
        none = company_id.in_(select(AccountRecord.id).where(or_(AccountRecord.motion.is_(None), AccountRecord.motion == "")))
    return or_(has if real else false(), and_(company_id.is_not(None), none) if "__empty__" in motions else false())
