"""What each name in a pasted list found (Rakesh, 10 Nov): the people it brought in and whether any account has that name at all, so a name that found
nothing is flagged instead of hiding in a long list. Reads only."""
from __future__ import annotations

from dataclasses import replace

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.prospects import repo
from gtm.modules.prospects.search import account_named, terms_of
from gtm.modules.accounts.partner_only import in_this_workspace


class TermFound(BaseModel):
    term: str
    accounts: int = Field(description="Accounts with exactly this name or domain.")
    people: int = Field(description="People this name brings into the list, before any other filter.")


async def found(session: AsyncSession, q: str, base: repo.ProspectFilters) -> list[TermFound]:
    terms = terms_of(q)
    if len(terms) < 2:
        return []
    out = []
    for term in terms:
        accounts = await session.scalar(select(func.count()).select_from(A).where(account_named(term), A.deleted_at.is_(None), in_this_workspace(A.id)))
        only = replace(repo.ProspectFilters(viewer=base.viewer), q=term, exact=True)
        people = await session.scalar(select(func.count()).select_from(repo.visible(only).order_by(None).subquery()))
        out.append(TermFound(term=term, accounts=accounts or 0, people=people or 0))
    return out
