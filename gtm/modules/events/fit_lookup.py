"""F1: what the CRM knows about a list of company domains, for Studio's event fit research. Read only.

Studio's research agent finds who took part in past editions of an event, then asks the CRM how many of those companies are already known: existing, high intent,
customers, deals, set aside. One grouped read per table whatever the number of domains; a domain the CRM does not hold is simply ``in_crm: false``.
Nothing here creates an account, a deal or a task, and a field the CRM has no source for is ``null`` and named in ``missing`` (never guessed).
"""

from __future__ import annotations

import re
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
from gtm.platform.domains import OUR_DOMAINS
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import UtcDatetime

MAX_DOMAINS = 500
# Public suffixes of two labels (co.uk, com.au, ...): the registrable domain is one label more than these, so shop.acme.co.uk is acme.co.uk and a.co.uk and b.co.uk stay different companies.
# No public-suffix library is a dependency of the CRM, so these are the common ones, written out in full (a label like "co" or "id" is only a suffix under its own country).
TWO_LEVEL_SUFFIXES = frozenset(
    f"{label}.{tld}"
    for tld, labels in {
        "uk": "co org ac gov ltd plc sch me nhs net police",
        "au": "com net org edu gov asn id",
        "nz": "co org net ac govt school",
        "jp": "co or ne ac go ed gr ad lg",
        "kr": "co or ne go ac re",
        "cn": "com net org gov edu",
        "hk": "com org net edu gov",
        "tw": "com org net edu gov",
        "sg": "com org net edu gov",
        "in": "co net org ac gov firm gen ind",
        "br": "com net org gov edu",
        "ar": "com org net gob edu",
        "mx": "com org net gob edu",
        "za": "co org net gov ac",
        "il": "co org net ac gov",
        "tr": "com org net gov edu",
        "ph": "com org net gov edu",
        "my": "com org net gov edu",
        "id": "co or ac go web",
        "th": "co or ac go in",
        "vn": "com net org gov edu",
        "pk": "com org net gov edu",
        "ng": "com org gov edu",
        "ke": "co or ac go",
        "eg": "com org gov edu",
        "sa": "com org gov edu",
        "ae": "co net org gov ac",
        "co": "com org net",
        "pl": "com net org",
        "ua": "com org net",
        "ru": "com",
        "es": "com org nom gob edu",
        "pt": "com",
    }.items()
    for label in labels.split()
)
_HOST = re.compile(r"^(?:[a-z][a-z0-9+.-]*://)?(?:[^/@?#]*@)?([^/:?#\s]+)")
_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def registrable(value: object) -> str:
    """The registrable domain of a website or host: lower-case, no scheme, path, port or www/subdomains, aware of two-label public suffixes. "" when it is not a domain."""
    found = _HOST.match(str(value or "").strip().lower())
    labels = [part for part in (found.group(1) if found else "").strip(".").split(".") if part]
    if (
        len(labels) < 2
        or not labels[-1].isalpha()
        or len(labels[-1]) < 2
        or not all(_LABEL.match(part) for part in labels)
    ):
        return ""
    if ".".join(labels) in TWO_LEVEL_SUFFIXES:
        return ""  # co.uk on its own is a suffix, not a company
    keep = 3 if len(labels) >= 3 and ".".join(labels[-2:]) in TWO_LEVEL_SUFFIXES else 2
    return ".".join(labels[-keep:]) if len(labels) >= keep else ""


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
    abm_tier: str | None = Field(
        default=None, description="The account's ABM tier (for example Tier 1), as the CRM holds it."
    )
    deal_owner: str | None = Field(default=None, description="Name of whoever owns the open deal, when there is one.")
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
        d = registrable(raw)
        if not d:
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
        people = {a.assigned_to_id for a in accounts.values() if a.assigned_to_id} | {
            st.deal_owner_id for st in states.values() if st.deal_owner_id
        }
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
            do_not_target=(account.disposition or "").lower() == "do_not_target", abm_tier=account.abm_tier, deal_owner=owners.get(state.deal_owner_id) if state.deal_owner_id else None,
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
