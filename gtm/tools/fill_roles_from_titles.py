"""Give people on the default Sales list who have a title but no buying role the role their title says, by the migration's own rule.
Costs no credits. Shows what it would do unless told to apply, never replaces a role someone already has, and marks each as a
guess, so prospecting's answer can replace it later.

    python -m gtm.tools.fill_roles_from_titles            # what would happen, changing nothing
    python -m gtm.tools.fill_roles_from_titles --apply    # do it
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime

from sqlalchemy import func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration import titles
from gtm.modules.prospects import repo
from gtm.modules.prospects.commands import TITLE_RULE, mark_provenance
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def fill(session: AsyncSession, *, apply: bool, now: datetime) -> Counter[str]:
    """How many people get each role. Only commits with ``apply``."""
    stmt = repo.visible(repo.ProspectFilters()).where(or_(P.buying_role.is_(None), P.buying_role == ""), func.trim(func.coalesce(P.title, "")) != "").order_by(None)
    filled: Counter[str] = Counter()
    for person in (await session.scalars(stmt)).all():
        match, role = titles.read(person.title)
        filled[role] += 1
        if apply:
            person.buying_role = role
            person.persona_match = person.persona_match or match
            person.updated_at = now
            mark_provenance(person, ["buying_role", "persona_match"], TITLE_RULE)
    if apply:
        await session.commit()
    return filled


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        filled = await fill(session, apply=apply, now=utc_now_naive())
    print("Applied:" if apply else "Dry run, nothing changed:")
    for role, count in sorted(filled.items()):
        print(f"  {role}: {count}")
    print(f"  total: {sum(filled.values())}")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args().apply))
