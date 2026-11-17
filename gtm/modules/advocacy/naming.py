"""Whether a customer may be named, read from Approved facts (D37-1): the permission record has no naming field of its own, so it can never disagree with them. Read-only; nothing is sent."""
from __future__ import annotations

import uuid

from sqlalchemy import Boolean, String, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

STAND_IN = "a customer"  # what the Brief uses when an anonymised fact has no stand-in name of its own
_facts = table("client_facts", column("account_id", UUID(as_uuid=True)), column("status", String), column("named", Boolean), column("anonymised_name", String))


def read_one(facts: list[tuple[bool, str | None]]) -> tuple[str, str | None]:
    """('named' | 'anonymised' | 'mixed' | 'unknown', the name that stands in for the customer when anonymised)."""
    if not facts:
        return "unknown", None
    if all(named for named, _ in facts):
        return "named", None
    if any(named for named, _ in facts):
        return "mixed", None  # facts disagree with each other: say so, never pick one
    stands = sorted({(name or "").strip() for _, name in facts if (name or "").strip()})
    return "anonymised", stands[0] if stands else STAND_IN


async def read(session: AsyncSession, account_ids: set[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str | None]]:
    """Per account, from its Approved facts that are not retired. An account with no facts reads 'unknown'."""
    if not account_ids:
        return {}
    rows = (await session.execute(select(_facts.c.account_id, _facts.c.named, _facts.c.anonymised_name).where(_facts.c.account_id.in_(account_ids), _facts.c.status != "retired"))).all()
    grouped: dict[uuid.UUID, list[tuple[bool, str | None]]] = {}
    for account_id, named, stand_in in rows:
        grouped.setdefault(account_id, []).append((bool(named), stand_in))
    return {account_id: read_one(grouped.get(account_id, [])) for account_id in account_ids}
