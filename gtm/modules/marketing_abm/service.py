"""The ABM tier and the Tier 1 hunt list (G-04). Marketing roles and admins write; the check lives here so a new route can't skip it.

Nothing is sent. Setting Tier 1 makes Marketing tasks (once per account); the export is a file the person downloads and every run is logged.
"""
from __future__ import annotations

import csv
import io
import uuid

from sqlalchemy import DateTime, String, column, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.marketing_abm.models import AbmLogRecord
from gtm.modules.marketing_abm.schemas import HuntList, HuntRow, LogLine, SetupResult
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import MARKETING_ROLES, OWNER_ROLES, UserRecord
from gtm.platform.types import utc_now_naive

TIERS = {"tier_1": "Tier 1", "tier_2": "Tier 2", "tier_3": "Tier 3"}
SETUP_TASKS = (
    "Name the play for this account",
    "Draft the account page",
    "Check three persona contacts are on the account",
    "Check the account is on the ad list",
)
_deals = workspace.table("deals", column("company_id", UUID), column("stage", String), column("deleted_at", DateTime))
STATUS_REASONS = {"not_a_fit": "Not a fit", "dnd": "Do not disturb"}


def require_marketing(actor: Actor) -> None:
    if not (actor.is_admin or actor.role in MARKETING_ROLES):
        raise Forbidden("The ABM hunt list is for the marketing team and admins.")


CAPABILITY = "tier1_approve"
FIRST_LIST = 40  # until this many accounts are Tier 1 only an admin who holds the permission approves (the owner reviews the first forty himself)


def holds(actor: Actor) -> bool:
    """The CEO by role; everyone else, admins included, only by a personal grant made by name in Settings."""
    return actor.role == "ceo" or CAPABILITY in actor.capabilities


async def tier1_count(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.count()).select_from(AccountRecord).where(AccountRecord.abm_tier == "tier_1", AccountRecord.deleted_at.is_(None))) or 0)


async def need_approver(session: AsyncSession, actor: Actor) -> None:
    """The ONE rule for Tier 1: setting or clearing it, approving the hunt list, and deciding a suggestion all ask this."""
    if not holds(actor):
        raise Forbidden("Only people named as Tier 1 approvers in Settings (and the CEO) set, clear or approve Tier 1.")
    if actor.role not in OWNER_ROLES and await tier1_count(session) < FIRST_LIST:  # the owner reviews the first forty himself: not the Head of Sales or another admin role, even with the grant
        raise Forbidden(f"The first {FIRST_LIST} Tier 1 accounts are approved by the owner.")


def _not_partner(session: AsyncSession) -> None:
    # Partner side is held: no tier is set or shown there.
    if workspace.current(session) == workspace.PARTNER:
        raise Forbidden("The ABM tier is not part of the Partnerships workspace yet.")


async def _account(session: AsyncSession, account_id: uuid.UUID) -> AccountRecord:
    account = await session.scalar(select(AccountRecord).where(AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None)).with_for_update())
    if account is None:
        raise NotFound("That account doesn't exist.")
    return account


def _log(session: AsyncSession, actor: Actor, company_id: uuid.UUID | None, kind: str, before: str | None, after: str | None, reason: str | None) -> None:
    session.add(AbmLogRecord(company_id=company_id, kind=kind, from_value=before, to_value=after, reason=(reason or "").strip() or None, by_id=actor.user_id, at=utc_now_naive()))


async def _setup_tasks(session: AsyncSession, actor: Actor, account: AccountRecord, assignee: uuid.UUID | None = None) -> int:
    """Four Marketing tasks on the account, once: a re-tier never duplicates them."""
    made_before = await session.scalar(select(func.count()).select_from(AbmLogRecord).where(AbmLogRecord.company_id == account.id, AbmLogRecord.kind == "setup"))
    if made_before:
        return 0
    now = utc_now_naive()
    for title in SETUP_TASKS:
        task_id = uuid.uuid4()
        await session.execute(tasks.insert().values(
            id=task_id, entity_type="company", entity_id=account.id, task_type="manual", title=f"{title}: {account.name}", status="open", priority="medium", source="manual",
            assigned_to_id=assignee or actor.user_id, created_by_id=actor.user_id, created_at=now, updated_at=now, workspace=workspace.MARKETING,
        ))  # fmt: skip
    _log(session, actor, account.id, "setup", None, str(len(SETUP_TASKS)), "Setup tasks created for Tier 1")
    return len(SETUP_TASKS)


async def set_tier(session: AsyncSession, actor: Actor, account_id: uuid.UUID, tier: str | None, reason: str) -> SetupResult:
    _not_partner(session)
    reason = reason.strip()
    if tier == "tier_1" or (await _account(session, account_id)).abm_tier == "tier_1":  # to or from Tier 1 is the approver's call (whatever their role); Tier 2 and 3 stay open to Marketing
        await need_approver(session, actor)
    else:
        require_marketing(actor)
    if not reason:
        raise Unprocessable("Say why: the tier log keeps the reason.")
    return await apply_tier(session, actor, account_id, tier, reason)


async def apply_tier(session: AsyncSession, actor: Actor, account_id: uuid.UUID, tier: str | None, reason: str, *, commit: bool = True, assignee: uuid.UUID | None = None) -> SetupResult:
    """The tier change itself, for a caller that has already checked who may do it (an approved suggestion). ``commit=False`` leaves the commit to the caller, so two changes land together."""
    _not_partner(session)
    reason = reason.strip()
    account = await _account(session, account_id)
    before, made = account.abm_tier, 0
    if before != tier:
        account.abm_tier = tier
        if tier != "tier_1":
            account.abm_approved_by_id, account.abm_approved_at = None, None
        _log(session, actor, account.id, "tier", before, tier, reason)
        if tier == "tier_1":
            made = await _setup_tasks(session, actor, account, assignee)
        account.updated_at = utc_now_naive()
    if commit:
        await session.commit()
    else:
        await session.flush()
    return SetupResult(tier=tier, tasks_created=made)


async def approve(session: AsyncSession, actor: Actor, account_id: uuid.UUID) -> None:
    await need_approver(session, actor)
    _not_partner(session)
    account = await _account(session, account_id)
    if account.abm_tier != "tier_1":
        raise Unprocessable("Only a Tier 1 account is approved.")
    account.abm_approved_by_id, account.abm_approved_at = actor.user_id, utc_now_naive()
    _log(session, actor, account.id, "approval", None, "approved", None)
    await session.commit()


async def exclude(session: AsyncSession, actor: Actor, account_id: uuid.UUID, reason: str | None) -> None:
    require_marketing(actor)
    _not_partner(session)
    account = await _account(session, account_id)
    new = (reason or "").strip() or None
    before = account.abm_excluded_reason
    if before != new:
        account.abm_excluded_reason = new
        _log(session, actor, account.id, "exclusion", before, new, new or "Put back on the list")
    await session.commit()


async def _derived(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    """What the CRM already knows that rules an account out: a won deal (customer), an open deal."""
    reasons: dict[uuid.UUID, list[str]] = {}
    if not ids:
        return reasons
    rows = await session.execute(
        select(_deals.c.company_id, _deals.c.stage).where(_deals.c.company_id.in_(ids), _deals.c.deleted_at.is_(None))
    )
    for company_id, stage in rows:
        label = "Customer" if stage == "closed_won" else None if str(stage).startswith("closed") else "Open deal"
        if label and label not in reasons.setdefault(company_id, []):
            reasons[company_id].append(label)
    return reasons


def _words(row: AbmLogRecord, names: dict[uuid.UUID, str]) -> str:
    return {
        "tier": f"Tier changed from {TIERS.get(row.from_value or '', 'none')} to {TIERS.get(row.to_value or '', 'none')}" + (f": {row.reason}" if row.reason else ""),
        "approval": "Approved",
        "exclusion": f"Left out: {row.reason}" if row.to_value else "Put back on the list",
        "setup": "Setup tasks created",
        "export": f"Exported for LinkedIn ({row.reason})",
    }.get(row.kind, row.kind)


async def hunt_list(session: AsyncSession, actor: Actor) -> HuntList:
    require_marketing(actor)
    accounts = (await session.scalars(select(AccountRecord).where(AccountRecord.abm_tier == "tier_1", AccountRecord.deleted_at.is_(None)).order_by(func.lower(AccountRecord.name)))).all()
    ids = [a.id for a in accounts]
    derived = await _derived(session, ids)
    people = {u.id: u.name for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_([i for a in accounts for i in (a.abm_approved_by_id, a.assigned_to_id) if i])))}
    latest: dict[uuid.UUID, str] = {}
    for line in await session.scalars(select(AbmLogRecord).where(AbmLogRecord.company_id.in_(ids), AbmLogRecord.kind.in_(("tier", "approval", "exclusion"))).order_by(AbmLogRecord.at.asc())):
        latest[line.company_id] = _words(line, people)
    rows = []
    for a in accounts:
        reasons = ([a.abm_excluded_reason] if a.abm_excluded_reason else []) + ([STATUS_REASONS[a.account_status]] if a.account_status in STATUS_REASONS else []) + derived.get(a.id, [])
        rows.append(HuntRow(account_id=a.id, name=a.name, domain=a.domain, tier="tier_1", owner_name=people.get(a.assigned_to_id), approved_by=people.get(a.abm_approved_by_id), approved_at=a.abm_approved_at,
                            excluded=bool(reasons), excluded_reasons=reasons, last_change=latest.get(a.id)))  # fmt: skip
    return HuntList(rows=rows, tier_1_total=len(rows), approved=sum(1 for r in rows if r.approved_at), excluded=sum(1 for r in rows if r.excluded))


async def log_for(session: AsyncSession, actor: Actor, account_id: uuid.UUID) -> list[LogLine]:
    require_marketing(actor)
    lines = (await session.execute(select(AbmLogRecord, UserRecord.name).outerjoin(UserRecord, UserRecord.id == AbmLogRecord.by_id).where(AbmLogRecord.company_id == account_id).order_by(AbmLogRecord.at.desc()))).all()
    return [LogLine(kind=row.kind, text=_words(row, {}), by_name=name, at=row.at) for row, name in lines]


async def export_linkedin(session: AsyncSession, actor: Actor) -> tuple[str, int]:
    """The Tier 1 accounts that are not left out, as a LinkedIn Matched Audiences company list. Logged."""
    require_marketing(actor)
    hunt = await hunt_list(session, actor)
    kept = [r for r in hunt.rows if not r.excluded]
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["companyname", "companywebsite", "companydomain"])
    for r in kept:
        writer.writerow([_safe(r.name), f"https://{r.domain}", _safe(r.domain)])
    _log(session, actor, None, "export", None, str(len(kept)), f"{len(kept)} accounts, {hunt.excluded} left out")
    await session.commit()
    return out.getvalue(), len(kept)


def _safe(value: str) -> str:
    return "'" + value if value[:1] in "=+-@" else value
