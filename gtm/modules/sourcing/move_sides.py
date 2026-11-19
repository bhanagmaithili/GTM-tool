"""An account moving between Sales and Partnerships, only when a person confirms it (Rakesh, 15 Nov: A9b).

Picking a Sales AE on a partner backlog row takes the account into Sales; picking a Partnerships person on a Sales row takes it into
Partnerships. Never by accident: the server moves nothing without ``confirm_move``, and the confirmation (``preview``) names what moves.
After a move the account lives on ONE side: the sourcing row's section and motion change, a partner row is closed ("Moved to Sales", kept as
history) or the Sales owners are cleared, and the old side's open campaigns and drafts are stopped with a reason, never deleted. A deal never
changes workspace by itself: the open ones stay where they are and are listed in the confirmation. Analytics need nothing from here: they
read the current side each time (accounts/partner_only.py), so a past week's counts follow the account (see DONE-a9b).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.lifecycle import NOT_OPEN
from gtm.modules.accounts.models import AccountRecord, AccountStatusChange
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.accounts.partner_vocabulary import MOVED_LABEL, MOVED_TO_SALES
from gtm.modules.deals import partner_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.outreach.models import OutreachDraftRecord as Draft
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.outreach.vocabulary import OPEN_DRAFT, START_ACTION
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.move_schemas import MoveDeal, MovePreview
from gtm.modules.sourcing.vocabulary import MOTION_LABELS
from gtm.platform import workspace
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

STOP_REASON = "moved_side"
SIDE_MOTIONS: dict[str, tuple[str, ...]] = {"sales": ("M1", "M2", "M4"), "partner": ("M3", "M5")}
DEFAULT_MOTION = {"sales": "M1", "partner": "M3"}
SIDE_LABEL = {"sales": "Sales", "partner": "Partnerships"}
LEADS = ("shahrukh", "anandraj")
BELL_KIND = "account_moved_side"


def target_side(row: SourcingAccountRecord, ae: UserRecord, partner_ae: bool, team: set[uuid.UUID]) -> str | None:
    """The side this pick would take the row to, or None when it stays where it is. Someone who works both (an admin or a sales lead
    with Partnerships) never moves a row by being picked: only a Sales AE on a partner row, or a Partnerships-team member on a Sales row."""
    if row.section == "partner" and not partner_ae:
        return "sales"
    if row.section == "sales" and ae.id in team:
        return "partner"
    return None


def motion_for(side: str, chosen: str | None) -> str:
    motion = chosen or DEFAULT_MOTION[side]
    if motion not in SIDE_MOTIONS[side]:
        raise Unprocessable(f"{SIDE_LABEL[side]} takes {', '.join(SIDE_MOTIONS[side])}; {motion} isn't one of them.")
    return motion


def sentence(name: str, side: str) -> str:
    gone = "Partnerships" if side == "sales" else "Sales"
    return f"{name} will move to {SIDE_LABEL[side]} (it leaves {gone}). Continue?"


async def _open_deals(session: AsyncSession, company_id: uuid.UUID) -> list[DealRecord]:
    partner_closed = [stage["id"] for stage in partner_stages.DEFAULT_STAGES if stage.get("group") != "active"]
    found = (await session.scalars(select(DealRecord).where(DealRecord.company_id == company_id, DealRecord.deleted_at.is_(None)).execution_options(**workspace.ALL_WORKSPACES))).all()
    return [deal for deal in found if deal.stage not in (partner_closed if deal.workspace == workspace.PARTNER else NOT_OPEN)]


async def _open_enrollments(session: AsyncSession, company_id: uuid.UUID, side: str) -> list[EnrollmentRecord]:
    return list((await session.scalars(
        select(EnrollmentRecord).join(ProspectRecord, ProspectRecord.id == EnrollmentRecord.contact_id)
        .where(ProspectRecord.company_id == company_id, EnrollmentRecord.workspace == side, EnrollmentRecord.status.in_(OPEN_ENROLLMENT)).with_for_update(of=EnrollmentRecord)
    )).all())  # fmt: skip


async def _open_drafts(session: AsyncSession, company_id: uuid.UUID, side: str) -> int:
    return int(await session.scalar(select(func.count()).select_from(Draft).where(Draft.account_company_id == company_id, Draft.workspace == side, Draft.status.in_(OPEN_DRAFT))) or 0)


async def preview(session: AsyncSession, row: SourcingAccountRecord, side: str) -> MovePreview:
    """What the confirmation says moves: the account, its people, the old side's open campaigns and drafts, and the open deals that stay."""
    old = "partner" if side == "sales" else "sales"
    company_id = row.company_id
    people = int(await session.scalar(select(func.count()).select_from(ProspectRecord).where(ProspectRecord.company_id == company_id)) or 0) if company_id else 0
    campaigns = len(await _open_enrollments(session, company_id, old)) if company_id else 0
    drafts = await _open_drafts(session, company_id, old) if company_id else 0
    deals = [MoveDeal(id=deal.id, name=deal.name, stage=deal.stage, side=deal.workspace) for deal in await _open_deals(session, company_id)] if company_id else []
    return MovePreview(
        id=row.id, company_name=row.company_name, to_side=side, from_side=old, message=sentence(row.company_name, side), motions=list(SIDE_MOTIONS[side]), default_motion=DEFAULT_MOTION[side], current_motion=row.motion,
        people=people, open_campaigns=campaigns, open_drafts=drafts, open_deals=deals,
        note=("Open campaigns and drafts here are stopped with the reason, not deleted. Open deals stay in their own workspace: move them yourself if you want them to follow." if (campaigns or drafts or deals) else None),
    )  # fmt: skip


async def _stop_old_side(session: AsyncSession, company_id: uuid.UUID, old: str, now: datetime) -> tuple[int, int]:
    enrollments = await _open_enrollments(session, company_id, old)
    for enrollment in enrollments:
        await engine.end(session, enrollment, STOP_REASON, now=now)
    # Drafts that sit outside a campaign's own end (a signal touch) are closed with the reason shown on them; nothing is deleted.
    left = (await session.scalars(select(Draft).where(Draft.account_company_id == company_id, Draft.workspace == old, Draft.status.in_(OPEN_DRAFT)))).all()
    for draft in left:
        draft.status, draft.hold_reason, draft.updated_at = "discarded", f"Stopped: the account moved to {SIDE_LABEL['sales' if old == 'partner' else 'partner']}.", now
    # The old side's "start a campaign" card for the account goes too: the new side's owner gets their own.
    await session.execute(
        update(tasks).where(tasks.c.entity_id == company_id, tasks.c.recommended_action == START_ACTION, tasks.c.status == "open", tasks.c.workspace == old).values(status="dismissed", completed_at=now, updated_at=now)
    )
    return len(enrollments), len(left)


async def _leads(session: AsyncSession) -> list[uuid.UUID]:
    """Shahrukh and Anandraj by name (the names are on their users); with neither found, every active admin who works in Partnerships, so
    the alert never reaches nobody."""
    people = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)))).all()
    named = [person.id for person in people if any(lead in (person.name or "").lower() or lead in (person.email or "").lower() for lead in LEADS)]
    if named:
        return named
    from gtm.platform.identity import ADMIN_ROLES

    return [person.id for person in people if person.role in ADMIN_ROLES]


async def move(session: AsyncSession, actor_name: str, actor_id: uuid.UUID, row: SourcingAccountRecord, side: str, motion: str, now: datetime) -> dict[str, Any]:
    """Moves the account to ``side``. The row's AE and the rest of an ordinary assignment follow in ``backlog.assign``."""
    old = "partner" if side == "sales" else "sales"
    company_id = row.company_id
    assert company_id is not None
    was = row.motion
    stopped, drafts = await _stop_old_side(session, company_id, old, now)
    if side == "sales":
        closed = await session.scalar(select(W).where(W.company_id == company_id, W.workspace == workspace.PARTNER).with_for_update())
        if closed is not None:
            names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_([who for who in (closed.ae_id, closed.sdr_id) if who])))).tuples().all())
            before = ", ".join(f"{label} {names.get(who, 'someone')}" for label, who in (("AE", closed.ae_id), ("SDR", closed.sdr_id)) if who)
            closed.status, closed.ae_id, closed.sdr_id, closed.updated_at = MOVED_TO_SALES, None, None, now
            closed.status_reason = f"{MOVED_LABEL} by {actor_name} on {now:%d %b %Y}" + (f" (was {before})" if before else "")
        row.assigned_sdr_id = None  # Partnerships' SDR doesn't carry over: Sales picks its own
    else:
        company = await session.get(AccountRecord, company_id)
        if company is not None:
            company.assigned_to_id, company.sdr_id, company.updated_at = None, None, now
        await session.execute(update(ProspectRecord).where(ProspectRecord.company_id == company_id).values(assigned_to_id=None, sdr_id=None, updated_at=now))
        row.assigned_sdr_id = None
    row.section, row.motion = side, motion
    session.add(AccountStatusChange(
        id=uuid.uuid4(), company_id=company_id, from_status=SIDE_LABEL[old], to_status=SIDE_LABEL[side], changed_by_id=actor_id, changed_at=now,
        reason=f"Moved to {SIDE_LABEL[side]} by {actor_name} on {now:%d %b %Y}, was {was or 'no motion'} ({MOTION_LABELS.get(was or '', 'no motion')}); now {motion}. Campaigns stopped: {stopped}, drafts: {drafts}.",
    ))  # fmt: skip
    await _set_motion(session, company_id, side, motion, was, actor_id, now)
    if old == "partner":
        await _tell_leads(session, row, actor_name, was, motion, now)
    return {"stopped": stopped, "drafts": drafts}


async def _set_motion(session: AsyncSession, company_id: uuid.UUID, side: str, motion: str, was: str | None, actor_id: uuid.UUID, now: datetime) -> None:
    """The account's own Motion follows the move as the confirming person's value (history: who, from what to what). Never blocks the move."""
    from gtm.modules.accounts import motion as account_motion

    reason = f"Moved to {SIDE_LABEL[side]}, was {was or 'no motion'}"
    try:
        async with session.begin_nested():
            company = await session.get(AccountRecord, company_id)
            if company is None:
                return
            if side == "sales":
                await account_motion.set_motion(session, company, workspace.SALES, motion, actor_id, reason, machine=False, now=now)
                return
            await account_motion.set_motion(session, company, workspace.SALES, None, actor_id, reason, machine=False, now=now)
            if await session.scalar(select(W.id).where(W.company_id == company_id, W.workspace == workspace.PARTNER)) is not None:
                await account_motion.set_motion(session, company, workspace.PARTNER, motion, actor_id, reason, machine=False, now=now)
    except Exception:  # noqa: BLE001 - a motion write never blocks a confirmed move
        return


async def _tell_leads(session: AsyncSession, row: SourcingAccountRecord, actor_name: str, was: str | None, motion: str, now: datetime) -> None:
    """Something left Partnerships: Shahrukh and Anandraj hear it on their bell (their own Partnerships bell), once per account and day."""
    from gtm.modules.dealcycle import tell

    body = f"{row.company_name} moved to Sales by {actor_name} on {now:%d %b %Y}. It was {was or 'a partner account'}; it's now {motion} in Sales. Its Partnerships campaigns were stopped."
    for user_id in await _leads(session):
        await tell.bell(session, user_id, BELL_KIND, f"{row.company_name} left Partnerships", body, None, now, dedupe=f"account-left-partnerships:{row.company_id}:{user_id}:{now:%Y-%m-%d}", side=workspace.PARTNER, url=f"/accounts/{row.company_id}")
