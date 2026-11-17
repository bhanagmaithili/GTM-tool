"""Helpers shared by the CRM record readers (crm_readers, crm_more_readers): the window, the live-account rule, Tier 1 and the granted-permission count. Read-only."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import Boolean, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.advocacy.models import ClientPermissionRecord
from gtm.modules.marketing_plan.models import TileRecord
from gtm.platform.types import utc_now_naive

DEFAULT_WINDOW = 30
TIER_1 = "tier_1"  # marketing_abm's stored value
NAMING_KINDS = ("logo", "case_study")  # a granted logo or case-study permission is what lets us name a customer
_meetings = table("meetings", column("company_id", UUID), column("scheduled_at"), column("status", String), column("is_internal", Boolean), column("workspace", String))
_activities = table("activities", column("contact_id", UUID), column("source", String), column("created_at"), column("metadata", JSONB))
_contacts = table("contacts", column("id", UUID), column("company_id", UUID))
_SEEN = ("sales", "marketing")  # Partnerships rows are never read here


def _real(model=AccountRecord):
    """An account that is live and is not a ZZ TEST record."""
    return (model.deleted_at.is_(None), ~func.lower(model.name).like("zz test%"))


async def _tier1(session: AsyncSession) -> list:
    return list((await session.scalars(select(AccountRecord.id).where(AccountRecord.abm_tier == TIER_1, *_real()))).all())


def _window(tile: TileRecord) -> int:
    return tile.window_days or DEFAULT_WINDOW


def _since(tile: TileRecord) -> datetime:
    return utc_now_naive() - timedelta(days=_window(tile))


async def _distinct_accounts(session: AsyncSession, column_, *where) -> int:
    live = select(AccountRecord.id).where(*_real())
    return await session.scalar(select(func.count(func.distinct(column_))).where(column_.in_(live), *where)) or 0




async def _granted(session: AsyncSession, kinds: tuple[str, ...]) -> int:
    return await _distinct_accounts(session, ClientPermissionRecord.account_id, ClientPermissionRecord.kind.in_(kinds), ClientPermissionRecord.status == "granted",
                                    or_(ClientPermissionRecord.expires_on.is_(None), ClientPermissionRecord.expires_on >= utc_now_naive().date()))
