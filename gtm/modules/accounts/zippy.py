"""The account's Zippy ID: CC zippy+<id>@beacon.li on an email and it lands on the account.

Created lazily, when the account is first opened (most accounts predate the
field), the way the classic account read did it. It is written before the
account is read, so the version the page edits against already counts it.
"""
from __future__ import annotations

import re
import uuid

from sqlalchemy import String, column, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

_companies = table("companies", column("id", UUID), column("name", String), column("email_cc_alias", String), column("deleted_at"))


def slug(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-") or "account"


async def ensure_alias(session: AsyncSession, account_id: uuid.UUID, *, create: bool = True) -> str | None:
    """The account's Zippy ID, created (and committed) if it has none unless ``create`` is off; None when the account doesn't exist."""
    c = _companies.c
    found = (await session.execute(select(c.name, c.email_cc_alias).where(c.id == account_id, c.deleted_at.is_(None)))).first()
    if found is None or found.email_cc_alias or not create:
        return found.email_cc_alias if found else None
    base = candidate = slug(found.name)
    suffix = 2
    while await session.scalar(select(c.id).where(c.email_cc_alias == candidate)):
        candidate, suffix = f"{base}-{suffix}", suffix + 1
    try:
        await session.execute(update(_companies).where(c.id == account_id, c.email_cc_alias.is_(None)).values(email_cc_alias=candidate))
        await session.commit()
    except IntegrityError:
        # Someone opened the account, or a namesake, at the same moment.
        await session.rollback()
    return await session.scalar(select(c.email_cc_alias).where(c.id == account_id)) or candidate
