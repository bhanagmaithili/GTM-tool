"""F1: what the CRM knows about a list of company domains, for Studio's event fit research. Read only.

Studio's research agent finds who took part in past editions of an event, then asks the CRM how many of those companies are already known: existing, high intent,
customers, deals, set aside. One grouped read per table whatever the number of domains; a domain the CRM does not hold is simply ``in_crm: false``.
Nothing here creates an account, a deal or a task, and a field the CRM has no source for is ``null`` and named in ``missing`` (never guessed).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.engagement import last_touch_subquery
from gtm.modules.accounts.intent import intent_score_subquery
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.repo import find_by_domains
from gtm.modules.accounts.vocabulary import engagement_of
from gtm.modules.events import accounts_match as match
from gtm.modules.events import accounts_vocab as v
from gtm.modules.sourcing.names import root_domain
from gtm.platform.domains import OUR_DOMAINS
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import UtcDatetime

MAX_DOMAINS = 500
# Fields the CRM has no source for on main: returned as null, and named here so the caller knows it is "no source", not "no".
MISSING = ["competitor"]


class FitLookupBody(BaseModel):
    domains: list[str] = Field(
        min_length=1,
        max_length=MAX_DOMAINS,
        description="Company websites or domains, up to 500; a URL is reduced to its registrable domain.",
    )


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str | None = None


class DomainFact(BaseModel):
    domain: str
    in_crm: bool = False
    account_id: uuid.UUID | None = None
    name: str | None = None
    icp_tier: str | None = None
    icp_verdict: str | None = None
    motion: str | None = None
    customer: bool | None = None
    open_deal: bool | None = None
    deal_stage: str | None = None
    do_not_contact: bool | None = None
    not_a_fit: bool | None = None
    do_not_target: bool | None = None
    competitor: bool | None = Field(default=None, description="No source in the CRM yet: always null (see missing).")
    owner: PersonOut | None = None
    recotap_tier: str | None = Field(
        default=None,
        description="hot, warm or cold from the best Recotap score; null when Recotap has not scored the account.",
    )
    recotap_score: int | None = None
    last_touch: UtcDatetime | None = None


class FitLookup(BaseModel):
    facts: list[DomainFact]
    missing: list[str] = Field(description="Fields the CRM has no source for yet; they are null on every row.")
    left_out: list[str] = Field(
        default_factory=list,
        description="Domains of our own mail or outreach (never an account to research), not looked up.",
    )
    counts: dict[str, int] = Field(
        description="How many of the domains are in the CRM, customers, open deals, hot or warm on Recotap, set aside (not a fit, do not contact, do not target)."
    )


def normalise(domains: list[str]) -> tuple[list[str], list[str]]:
    """Registrable domains in the order given, deduplicated; the second list is those that are our own domains (left out)."""
    seen: dict[str, None] = {}
    ours: dict[str, None] = {}
    for raw in domains:
        d = root_domain(raw)
        if not d or "." not in d:
            continue
        (ours if d in OUR_DOMAINS else seen).setdefault(d, None)
    return list(seen), list(ours)


async def lookup(session: AsyncSession, domains: list[str]) -> FitLookup:
    wanted, ours = normalise(domains)
    by_domain = await find_by_domains(
        session, wanted
    )  # primary and alias domains, live accounts only, one or two reads
    ids = sorted(set(by_domain.values()), key=str)
    accounts: dict[uuid.UUID, AccountRecord] = {}
    states: dict[uuid.UUID, match.State] = {}
    scores: dict[uuid.UUID, int | None] = {}
    touched: dict[uuid.UUID, datetime | None] = {}
    owners: dict[uuid.UUID, str] = {}
    if ids:
        accounts = {
            a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(ids)))).all()
        }
        states = await match.states_of(session, ids)
        scores = dict(
            (
                await session.execute(
                    select(AccountRecord.id, intent_score_subquery(AccountRecord.id)).where(AccountRecord.id.in_(ids))
                )
            )
            .tuples()
            .all()
        )
        touched = dict(
            (
                await session.execute(
                    select(AccountRecord.id, last_touch_subquery(AccountRecord.id)).where(AccountRecord.id.in_(ids))
                )
            )
            .tuples()
            .all()
        )
        people = {a.assigned_to_id for a in accounts.values() if a.assigned_to_id}
        owners = (
            dict(
                (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(people))))
                .tuples()
                .all()
            )
            if people
            else {}
        )
    facts: list[DomainFact] = []
    for domain in wanted:
        account_id = by_domain.get(domain)
        account = accounts.get(account_id) if account_id else None
        if account is None:
            facts.append(DomainFact(domain=domain))
            continue
        state = states.get(account.id) or match.State(v.NEW)
        status = (state.status or account.account_status or "").lower()
        score = scores.get(account.id)
        facts.append(DomainFact(
            domain=domain, in_crm=True, account_id=account.id, name=account.name, icp_tier=account.icp_tier, icp_verdict=account.icp_verdict, motion=account.motion or account.icp_motion,
            customer=state.group == v.CUSTOMER, open_deal=state.deal_id is not None, deal_stage=state.deal_stage, do_not_contact=status == "dnd", not_a_fit=status == "not_a_fit",
            do_not_target=(account.disposition or "").lower() == "do_not_target",
            owner=PersonOut(id=account.assigned_to_id, name=owners.get(account.assigned_to_id)) if account.assigned_to_id else None,
            recotap_tier=engagement_of(score), recotap_score=score if score and score > 0 else None, last_touch=touched.get(account.id),
        ))  # fmt: skip
    return FitLookup(facts=facts, missing=list(MISSING), left_out=ours, counts=_counts(facts))


def _counts(facts: list[DomainFact]) -> dict[str, int]:
    found = [f for f in facts if f.in_crm]
    out: dict[str, Any] = {
        "domains": len(facts),
        "in_crm": len(found),
        "customers": sum(bool(f.customer) for f in found),
        "open_deals": sum(bool(f.open_deal) for f in found),
        "recotap_hot_or_warm": sum(f.recotap_tier in ("hot", "warm") for f in found),
        "set_aside": sum(bool(f.not_a_fit or f.do_not_contact or f.do_not_target) for f in found),
    }
    return out
