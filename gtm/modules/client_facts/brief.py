"""The facts the Brief agent receives for a run: the piece account's own usable facts, else those of the customer the run's words name, else all usable facts (newest first, at most 40).
Only approved, unexpired facts; an anonymised fact never carries its customer's name. Reads only: nothing is sent or changed."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts import anonymise, service
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.client_facts.schemas import StudioFact
from gtm.modules.marketing.tables import companies

CAP = 40
NO_MATCH = "no customer matched: all approved facts sent"


@dataclass
class BriefFacts:
    facts: list[StudioFact] = field(default_factory=list)
    truncated: bool = False
    note: str | None = None  # said in the run's note when every fact was sent because no customer matched
    hidden: dict[str, str] = field(default_factory=dict)  # each way of writing (lower case) a customer whose facts here are all anonymised, and what replaces it in every text sent
    accounts: dict[uuid.UUID, str] = field(default_factory=dict)  # the CRM accounts the facts are about (id to name): their client permissions in force go with them
    owners: dict[uuid.UUID, uuid.UUID | None] = field(default_factory=dict)  # each fact sent (id) to the CRM account it is about, None for a fact about a typed customer name


async def for_brief(session: AsyncSession, account_id: uuid.UUID | None, words: str, cap: int = CAP) -> BriefFacts:
    """``words`` is what the run says (theme, notes, title): a customer named in it picks that customer's facts."""
    rows = [f for f in (await session.scalars(select(Fact).where(Fact.status == "approved").order_by(Fact.updated_at.desc(), Fact.id))).all() if service.usable(f)]
    if not rows:
        return BriefFacts()
    accounts = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_({f.account_id for f in rows if f.account_id})))).all()}

    def names(fact: Fact) -> list[str]:
        return anonymise.names_for(accounts.get(fact.account_id), fact.customer_name)

    chosen = [f for f in rows if account_id is not None and f.account_id == account_id]
    note = None
    if not chosen:
        chosen = [f for f in rows if anonymise.mentions(words, names(f))]
        if not chosen:
            chosen, note = rows, NO_MATCH
    truncated = len(chosen) > cap
    chosen = chosen[:cap]
    customers: dict[str, list[Fact]] = {}
    for f in chosen:
        customers.setdefault(str(f.account_id) if f.account_id else (f.customer_name or "").strip().lower(), []).append(f)
    shown = await service.studio_facts(session, chosen, True)
    stands_in = {s.id: s.customer for s in shown}
    hidden: dict[str, str] = {}
    for group in customers.values():
        if not any(f.named for f in group):
            said = {stands_in[f.id] for f in group}
            replacement = said.pop() if len(said) == 1 else anonymise.GENERIC
            hidden.update({n.lower(): replacement for n in names(group[0])})
    return BriefFacts(facts=shown, truncated=truncated, note=note, hidden=hidden, accounts={f.account_id: accounts[f.account_id] for f in chosen if f.account_id}, owners={f.id: f.account_id for f in chosen})
