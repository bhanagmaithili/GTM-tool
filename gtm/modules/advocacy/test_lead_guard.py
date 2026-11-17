"""Nothing in the advocacy programs ever goes to, or is aimed at, a test lead: an internal address playing a customer (the send guard of the test-leads work).

A contact is a test lead when a prospect with that address is marked one (``is_test_lead``), when the address is a marked test address
(``marketing+zztest-...@beacon.li``), or when the account is a ZZ TEST account. Review asks, the expansion hand-over email and reference contacts all ask this.
"""
from __future__ import annotations

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.outbound import is_test_lead

_MARKED = re.compile(r"^marketing\+zztest-[a-z0-9._-]+@beacon\.li$")  # the same narrow shape intake/test_identity.py accepts
ZZ_TEST = "zz test"


def marked_address(email: str | None) -> bool:
    return bool(_MARKED.match((email or "").strip().lower()))


def marked_account(name: str | None) -> bool:
    return (name or "").strip().lower().startswith(ZZ_TEST)


async def prospect_at(session: AsyncSession, email: str | None) -> ProspectRecord | None:
    """A prospect with this address, preferring one that is a marked test lead (so a real and a test record on one address count as the test)."""
    cleaned = (email or "").strip().lower()
    if not cleaned:
        return None
    rows = (await session.scalars(select(ProspectRecord).where(func.lower(ProspectRecord.email) == cleaned))).all()
    return next((row for row in rows if is_test_lead(row)), rows[0] if rows else None)


async def email_is_test_lead(session: AsyncSession, email: str | None) -> bool:
    """Whether this address belongs to a test lead: a marked address, or a prospect with it that is marked."""
    return marked_address(email) or is_test_lead(await prospect_at(session, email))


async def account_is_test(session: AsyncSession, account_id: uuid.UUID) -> bool:
    from gtm.modules.marketing.tables import companies  # noqa: PLC0415  (kept local: the table lives with Marketing)

    return marked_account((await session.execute(select(companies.c.name).where(companies.c.id == account_id))).scalar())


