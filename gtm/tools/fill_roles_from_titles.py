"""Give people with a title but no buying role the role their title says, by the migration's own rule. Costs no credits.
Shows what it would do unless told to apply, and never replaces a role someone already has.

    python -m gtm.tools.fill_roles_from_titles            # what would happen, changing nothing
    python -m gtm.tools.fill_roles_from_titles --apply    # do it
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration import titles
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive


async def fill(session: AsyncSession, *, apply: bool, now: datetime) -> Counter[str]:
    """How many people get each role. Only commits with ``apply``."""
    people = (await session.scalars(select(P).where(or_(P.buying_role.is_(None), P.buying_role == ""), func.trim(func.coalesce(P.title, "")) != ""))).all()
    filled: Counter[str] = Counter()
    for person in people:
        match, role = titles.read(person.title)
        filled[role] += 1
        if apply:
            person.buying_role = role
            person.persona_match = person.persona_match or match
            person.updated_at = now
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
