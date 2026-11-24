"""When a prospect's current AE or SDR was assigned, in the workspace being worked (feedback item 1).

Sales' people carry their own ``contacts.assigned_at``. In Partnerships a person's team is their company's partner AE and SDR (spec 46.4), so the date is the
partner row's (``company_workspace.assigned_at``): every prospect of one company shares it.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.platform import workspace


def in_partnerships() -> bool:
    return workspace.current() in (workspace.PARTNER,)


def _partner_row() -> Select:
    return select(W.assigned_at).where(W.company_id == P.company_id, W.workspace.in_([workspace.PARTNER])).scalar_subquery()


def assigned_expr() -> ColumnElement:
    """The date to filter and sort by, in the workspace being worked."""
    return _partner_row() if in_partnerships() else P.assigned_at


def since(stmt: Select, moment: datetime | None) -> Select:
    return stmt if moment is None else stmt.where(assigned_expr() >= moment)


async def partner_dates(session: AsyncSession, company_ids: set[uuid.UUID | None]) -> dict[uuid.UUID, datetime | None]:
    """The partner rows' dates for the companies on a page (empty outside Partnerships)."""
    ids = {c for c in company_ids if c}
    if not in_partnerships() or not ids:
        return {}
    rows = await session.execute(select(W.company_id, W.assigned_at).where(W.company_id.in_(ids), W.workspace.in_([workspace.PARTNER])))
    return {company: at for company, at in rows.all()}
