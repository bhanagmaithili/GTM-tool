"""Permission tasks (D37-3): 'Record permission' for the account owner when a customer goes Closed Won or live, and a quarterly review for the keeper. Tasks only: nothing is sent, no permission is written.

Off until an admin sets ``permission_tasks.on`` in the Marketing settings blob (no migration; Rakesh's word). A new customer is *due* for ``LOOKBACK_DAYS`` after the Closed Won deal or the go-live
milestone, so the first run on an old roster raises tasks only for customers that have just arrived and never floods the board with history. A customer that already has any permission record, or ever had
a 'Record permission' task (open or done), is left alone. The keeper (Harika) is whoever the admin names in ``permission_tasks.keeper_id``; nobody is built in. A review task is one per customer per quarter, only for
customers with a permission that is granted and in force today, and it never repeats inside the quarter.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import permissions
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.dealcycle.vocabulary import WON_STAGE
from gtm.modules.marketing.tables import companies
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive

KEY = "permission_tasks"  # in the Marketing settings blob: {"on": bool, "keeper_id": "<user id>"}
SLOT = "marketing.advocacy.permission_tasks"
RECORD_SOURCE, REVIEW_SOURCE = "permission", "permission_review"
LOOKBACK_DAYS = 30
_deals = workspace.table("deals", column("company_id", UUID(as_uuid=True)), column("stage", String), column("stage_entered_at"), column("deleted_at"))
_milestones = table("expansion_milestones", column("account_id", UUID(as_uuid=True)), column("kind", String), column("happened_on"))


async def config(session: AsyncSession) -> dict:
    return dict(((await load_settings(session)).event_sweeps or {}).get(KEY) or {})


def quarter(day: date) -> str:
    return f"{day.year}-Q{(day.month - 1) // 3 + 1}"


async def _arrived(session: AsyncSession, today: date) -> set[uuid.UUID]:
    """Customers whose Closed Won deal or go-live came in the last LOOKBACK_DAYS. Sales deals are only read."""
    since = today - timedelta(days=LOOKBACK_DAYS)
    before = workspace.current(session)
    workspace.scope(session, workspace.SALES)
    try:
        won = set(await session.scalars(select(_deals.c.company_id).where(_deals.c.stage == WON_STAGE, _deals.c.deleted_at.is_(None), func.date(_deals.c.stage_entered_at) >= since)))
    finally:
        workspace.scope(session, before)
    live = set(await session.scalars(select(_milestones.c.account_id).where(_milestones.c.kind == "go_live", _milestones.c.happened_on >= since)))
    return won | live


async def _names(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, tuple[str, uuid.UUID | None]]:
    rows = (await session.execute(select(companies.c.id, companies.c.name, companies.c.assigned_to_id).where(companies.c.id.in_(ids)))).all() if ids else []
    return {r.id: (r.name, r.assigned_to_id) for r in rows}


async def _make(session: AsyncSession, account_id: uuid.UUID, source: str, title: str, description: str, assignee: uuid.UUID | None) -> None:
    task_id, now = uuid.uuid4(), utc_now_naive()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=account_id, task_type="manual", title=title[:300], description=description[:5000], status="open", priority="medium", source=source,
        assigned_to_id=assignee, created_by_id=None, created_at=now, updated_at=now, workspace=workspace.MARKETING))  # fmt: skip


async def _has_task(session: AsyncSession, account_id: uuid.UUID, source: str, title: str | None = None) -> bool:
    query = select(tasks.c.id).where(tasks.c.source == source, tasks.c.entity_id == account_id)
    return await session.scalar((query if title is None else query.where(tasks.c.title == title)).limit(1)) is not None


async def record_tasks(session: AsyncSession, today: date) -> int:
    ids = await _arrived(session, today)
    customers = await permissions.customers_of(session, ids)
    have = set(await session.scalars(select(Permission.account_id).where(Permission.account_id.in_(customers)))) if customers else set()
    names, made = await _names(session, customers - have), 0
    for account_id, (name, owner) in names.items():
        if await _has_task(session, account_id, RECORD_SOURCE):
            continue
        who = "" if owner else " This account has no owner yet: ask an admin to set one so the right person records it."
        await _make(session, account_id, RECORD_SOURCE, f"Record permission: may we name {name}?",
                    f"{name} is a customer now. Ask whether we may use their name, logo or a case study, and record the answer under Customers > Permissions with the sign-off link.{who}", owner)
        made += 1
    return made


async def review_tasks(session: AsyncSession, today: date, keeper_id: uuid.UUID | None) -> int:
    rows = (await session.scalars(select(Permission).where(Permission.status == "granted"))).all()
    ids = {p.account_id for p in rows if permissions.effective(p, today) == "granted"}
    names, made = await _names(session, ids), 0
    for account_id in sorted(ids, key=str):
        name = names.get(account_id, ("An account", None))[0]
        title = f"Review permissions for {name} ({quarter(today)})"
        if await _has_task(session, account_id, REVIEW_SOURCE, title):
            continue
        await _make(session, account_id, REVIEW_SOURCE, title, f"Quarterly look: are the recorded permissions for {name} still right (who agreed, scope, end date, sign-off link)? Change them under Customers > Permissions.", keeper_id)
        made += 1
    return made


async def check(session: AsyncSession, today: date | None = None) -> tuple[int, int]:
    """(record tasks raised, review tasks raised). Writes only Marketing tasks; returns (0, 0) while the switch is off."""
    today = today or permissions.today()
    cfg = await config(session)
    if not cfg.get("on"):
        return 0, 0
    keeper = uuid.UUID(cfg["keeper_id"]) if cfg.get("keeper_id") else None
    return await record_tasks(session, today), await review_tasks(session, today, keeper)
