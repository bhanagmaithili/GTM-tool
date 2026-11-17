"""What a mention calls its customer: the approved-facts rule (gtm.modules.client_facts), applied to call mentions.

- a customer with an approved, unexpired fact that is ANONYMISED goes out under that fact's stand-in words ("a UK payroll provider"), or "a customer" when it has none;
- a customer whose approved, unexpired facts are all NAMED goes out under its real name;
- a customer with no approved fact at all, or an account that is not a customer, goes out as "a customer", with no name.
When facts disagree the cautious one wins: one anonymised fact hides the name. Pure reads; nothing is sent or changed.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts import anonymise, service
from gtm.modules.client_facts.models import ClientFactRecord as Fact


async def labels(session: AsyncSession, accounts: dict[uuid.UUID, str | None]) -> dict[uuid.UUID, str]:
    """{account id: the words to use for it}, for each account in ``accounts`` (id -> its real name)."""
    if not accounts:
        return {}
    facts = [f for f in (await session.scalars(select(Fact).where(Fact.account_id.in_(list(accounts)), Fact.status == "approved"))).all() if service.usable(f)]
    named: dict[uuid.UUID, bool] = {}
    stands_in: dict[uuid.UUID, str] = {}
    for fact in facts:
        named[fact.account_id] = named.get(fact.account_id, True) and bool(fact.named)
        if not fact.named and fact.anonymised_name and fact.account_id not in stands_in:
            stands_in[fact.account_id] = fact.anonymised_name
    out: dict[uuid.UUID, str] = {}
    for account_id, real in accounts.items():
        if account_id in named and named[account_id] and real:
            out[account_id] = real
        else:
            out[account_id] = stands_in.get(account_id) or anonymise.GENERIC
    return out
