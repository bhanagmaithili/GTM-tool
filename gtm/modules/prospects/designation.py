"""Designation: a person's job title, found and filtered the same way everywhere (14 Nov 2026).

Titles are free text. For finding them, VP, SVP, EVP and AVP all read as "vice president", and case, spacing and commas don't matter.
Picking one title means exactly that title (any case); a contains rule means every title that has those words.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterable

from pydantic import BaseModel
from sqlalchemy import ColumnElement, Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.partner_only import in_this_workspace
from gtm.modules.prospects.models import ProspectRecord

MAX_OPTIONS = 200
_VP = re.compile(r"\b[sea]?vp\b")


def fold(text: str) -> str:
    """The words of a title for finding it: lower case, VP-family as vice president, punctuation and runs of spaces as one space."""
    return re.sub(r"[\s,.;:/()\-]+", " ", _VP.sub("vice president", (text or "").lower())).strip()


def key(column: ColumnElement) -> ColumnElement:
    """The same fold, done in the database."""
    lowered = func.lower(func.coalesce(column, ""))
    return func.trim(func.regexp_replace(func.regexp_replace(lowered, r"\m[sea]?vp\M", "vice president", "g"), r"[\s,.;:/()\-]+", " ", "g"))


def clause(column: ColumnElement, titles: Iterable[str] = (), contains: str | None = None) -> ColumnElement | None:
    """True for a title that is one of these (any case), or has all of these words; None when neither is given."""
    exact = [title.strip().lower() for title in titles if title and title.strip()]
    words = fold(contains or "")
    parts = [func.lower(func.trim(column)).in_(exact)] if exact else []
    if words:
        parts.append(and_(*(key(column).like(f"%{word}%") for word in words.split())))
    return or_(*parts) if parts else None


class DesignationOption(BaseModel):
    title: str
    people: int


async def options(session: AsyncSession, q: str | None, sequence_id: uuid.UUID | None = None, limit: int = MAX_OPTIONS) -> list[DesignationOption]:
    """Titles with how many people have each, most people first. A title is one however it is cased or spaced; shown as most people write it."""
    from gtm.modules.sequences.models import EnrollmentRecord

    p = ProspectRecord
    shown = func.lower(func.trim(p.title))
    stmt: Select = select(func.min(func.trim(p.title)), func.count()).where(p.title.is_not(None), func.trim(p.title) != "", in_this_workspace(p.company_id, nullable=True))
    if q and fold(q):
        stmt = stmt.where(clause(p.title, contains=q))
    if sequence_id:
        stmt = stmt.where(exists().where(EnrollmentRecord.contact_id == p.id, EnrollmentRecord.sequence_id == sequence_id))
    rows = (await session.execute(stmt.group_by(shown).order_by(func.count().desc(), shown).limit(min(limit, MAX_OPTIONS)))).all()
    return [DesignationOption(title=title, people=count) for title, count in rows]
