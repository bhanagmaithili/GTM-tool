"""D39-2: which customers a case study may be written about. Only a customer whose case-study permission is in force (granted, not expired, with the sign-off on record) is offered. Read only; nothing is sent."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import permissions as rules
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.marketing.tables import companies

CAP = 25


async def names(session: AsyncSession, limit: int = CAP) -> list[str]:
    """The names of the customers with a case-study permission in force, A to Z. Where an admin turned the sign-off rule off, a granted permission counts without its sign-off link."""
    needs_signoff = (await rules.settings(session)).case_study_needs_signoff
    rows = (await session.scalars(select(Permission).where(Permission.kind == "case_study", Permission.status == "granted"))).all()
    ids = {p.account_id for p in rows if rules.effective(p) == "granted" and (p.evidence_url or not needs_signoff)}
    if not ids:
        return []
    found = (await session.execute(select(companies.c.name).where(companies.c.id.in_(ids)))).scalars().all()
    return sorted({n for n in found if n}, key=str.lower)[:limit]


def sentence(offered: list[str]) -> str:
    """What the theme task says: the customers it may be about, or that none has a permission yet."""
    if not offered:
        return "Customers you may write a case study about: none yet. No customer has a case-study permission in force, so a case study can't be approved until one is recorded."
    return "Customers you may write a case study about (a case-study permission is in force): " + ", ".join(offered) + "."
