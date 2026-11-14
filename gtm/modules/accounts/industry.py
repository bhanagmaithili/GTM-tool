"""Industry: the account's free-text industry, found and filtered like a job title (R14, 14 Nov 2026).

Case, spacing and punctuation don't matter. Picking one industry means exactly that text; a contains rule means every industry with those words.
"""
from __future__ import annotations

import re

from pydantic import BaseModel
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord

MAX_OPTIONS = 200
NONE_LABEL = "(No industry)"
_PUNCT = r"[\s,.;:/()&\-]+"


def fold(text: str) -> str:
    return re.sub(_PUNCT, " ", (text or "").lower()).strip()


def key(column: ColumnElement) -> ColumnElement:
    return func.trim(func.regexp_replace(func.lower(func.coalesce(column, "")), _PUNCT, " ", "g"))


def clause(column: ColumnElement, industries=(), contains: str | None = None) -> ColumnElement | None:
    """True for an industry that is one of these (any case; "(No industry)" means blank), or has all of these words; None when neither is given."""
    wanted = [fold(value) for value in industries if value and value.strip()]
    words = fold(contains or "")
    parts = []
    if any(value == fold(NONE_LABEL) for value in wanted):
        parts.append(key(column) == "")
    if exact := [value for value in wanted if value != fold(NONE_LABEL)]:
        parts.append(key(column).in_(exact))
    if words:
        parts.append(and_(*(key(column).like(f"%{word}%") for word in words.split())))
    return or_(*parts) if parts else None


class IndustryOption(BaseModel):
    industry: str
    accounts: int


async def options(session: AsyncSession, q: str | None, limit: int = MAX_OPTIONS) -> list[IndustryOption]:
    """Industries with how many live accounts have each, most first; blank is one row at the top when nothing is typed."""
    a = AccountRecord
    live = (a.deleted_at.is_(None), a.merged_into_id.is_(None))
    shown = key(a.industry)
    stmt = select(func.min(func.trim(a.industry)), func.count()).where(*live, shown != "")
    if q and fold(q):
        stmt = stmt.where(clause(a.industry, contains=q))
    rows = (await session.execute(stmt.group_by(shown).order_by(func.count().desc(), shown).limit(min(limit, MAX_OPTIONS)))).all()
    found = [IndustryOption(industry=name, accounts=count) for name, count in rows]
    if not (q and fold(q)):
        blank = int(await session.scalar(select(func.count()).where(*live, shown == "")) or 0)
        if blank:
            found.insert(0, IndustryOption(industry=NONE_LABEL, accounts=blank))
    return found
