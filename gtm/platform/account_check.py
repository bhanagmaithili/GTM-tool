"""Does this person, meeting or email belong to this deal's account? The one answer every screen and sync asks.

Syncs follow a meeting or a thread to a deal and add the people on it, so one wrong person on a deal pulls the next
meeting and the next thread they are on to it, and nothing on the deal then says whose they are. Everything that
reads a deal or links to one asks here instead of deciding for itself. For a person, in this order:

1. A teammate (Beacon's own address) never belongs. Teammates sit on deals for collaboration.
2. A person someone added by hand always belongs, however their address looks: an advisor, a consultant.
3. An address on the account's domain or one of its other domains, a parent or subdomain of one (mortgagetech.ice.com and
   ice.com), or on a domain in use by two or more contacts filed under the account (an alias nobody wrote down: a renamed
   company, a parent's address), or the same name on another ending (reward360.co for reward360.ai), belongs.
4. An address on the domain of a different account in the CRM does not.
5. A contact filed under a different account does not.
6. Anyone else belongs: filed under this account, or nothing to judge them by. Losing a real buyer is worse than
   letting a partner stay visible.

A meeting belongs if a person hand-linked it, nobody outside is on it, or someone who belongs is. An email belongs if
its contact does, or one of its outside addresses does, or nobody outside is on it.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import String, and_, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform.domains import addresses, domain_of, is_ours
from gtm.platform import workspace

FREE_MAIL = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "live.com", "icloud.com",
    "aol.com", "proton.me", "protonmail.com", "rediffmail.com", "ymail.com", "msn.com",
})  # fmt: skip
UNRESOLVED_SUFFIX = ".unknown"  # the placeholder domain of an account whose website couldn't be found
IN_USE = 2  # contacts filed under an account that make a domain its alias
BATCH = 200
_TWO_PART_ENDINGS = frozenset({"co", "com", "org", "net", "gov", "ac", "edu"})  # acme.co.uk, esker.com.au

_deals = workspace.table("deals", column("id", UUID), column("company_id", UUID))
_companies = table("companies", column("id", UUID), column("domain", String), column("additional_domains", JSONB))
_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("email", String))
_stakeholders = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID), column("role", String), column("added_by_user_id", UUID))
# Added by hand: a person is recorded, or (rows from before that was kept) a role a person chose, which the account linker never sets.
_BY_HAND = or_(_stakeholders.c.added_by_user_id.is_not(None), and_(_stakeholders.c.role.is_not(None), _stakeholders.c.role != "auto_linked"))


def host(value: object) -> str:
    """The domain of an address ("Ana <ana@Acme.com>" gives acme.com), or of a bare domain; lowercase, no www."""
    text = str(value or "").strip().lower()
    found = domain_of(text) or (text if "@" not in text else "")
    return found.removeprefix("www.")


def is_work_domain(domain: str) -> bool:
    return bool(domain) and domain not in FREE_MAIL and not domain.endswith(UNRESOLVED_SUFFIX)


def real_domains(domain: object, aliases: object) -> frozenset[str]:
    """An account's own domains: its main one and its other ones, none for the placeholder an unresolved account carries."""
    found = {host(value) for value in (domain, *(aliases if isinstance(aliases, list) else []))}
    return frozenset(d for d in found if d and not d.endswith(UNRESOLVED_SUFFIX))


def registered(domain: str) -> str:
    """The part of a domain a company registers: ice.com for mortgagetech.ice.com, esker.com.au for fr.esker.com.au."""
    labels = domain.split(".")
    return ".".join(labels[-3:] if len(labels) >= 3 and labels[-2] in _TWO_PART_ENDINGS and len(labels[-1]) == 2 else labels[-2:])


def on_domain(address_host: str, domains: Iterable[str]) -> bool:
    """One of these domains, or a parent or subdomain of one: mortgagetech.ice.com and ice.com are one company."""
    found = registered(address_host)
    return any(registered(d) == found for d in domains)


def stem(domain: str) -> str:
    """The name in a domain, whatever its ending: reward360 for reward360.ai and reward360.co, esker for esker.com.au."""
    labels = domain.split(".")
    if len(labels) >= 3 and labels[-2] in _TWO_PART_ENDINGS:
        return labels[-3]
    return labels[-2] if len(labels) >= 2 else ""


def same_company(address_host: str, domains: Iterable[str]) -> bool:
    """On one of these domains, or the same distinctive name on another ending (reward360.co for reward360.ai)."""
    known = set(domains)
    return on_domain(address_host, known) or (len(stem(address_host)) >= 5 and stem(address_host) in {stem(d) for d in known})


def owner_of(address_host: str, owners: dict[str, uuid.UUID]) -> uuid.UUID | None:
    """The account whose domain this is, or a subdomain of."""
    labels = address_host.split(".")
    return next((owners[".".join(labels[i:])] for i in range(len(labels) - 1) if ".".join(labels[i:]) in owners), None)


@dataclass(frozen=True)
class Account:
    """What decides whether something belongs to one deal's account."""

    company_id: uuid.UUID | None = None
    domains: frozenset[str] = frozenset()  # the account's own
    learned: frozenset[str] = frozenset()  # in use by contacts filed under it
    by_person: frozenset[uuid.UUID] = frozenset()  # contacts a person put on the deal
    stakeholders: dict[uuid.UUID, str] = field(default_factory=dict)  # the contacts on the deal that belong, with their address
    owners: dict[str, uuid.UUID] = field(default_factory=dict, compare=False)  # every account's domain, to the account
    filed: frozenset[str] = field(default_factory=frozenset, compare=False)  # addresses of contacts filed under it that belong

    def judges(self) -> bool:
        return bool(self.domains or self.learned)

    def address_belongs(self, address: object) -> bool:
        """An outside address on the account's domains. Teammates and personal mailboxes aren't the account's."""
        found = host(address)
        if not found or is_ours(address) or not is_work_domain(found):
            return False
        return same_company(found, {*self.domains, *self.learned})

    def person_belongs(self, email: object, company_id: uuid.UUID | None, contact_id: uuid.UUID | None = None) -> bool:
        if email and is_ours(email):
            return False
        if contact_id is not None and contact_id in self.by_person:
            return True
        found = host(email)
        if is_work_domain(found):
            if self.address_belongs(email):
                return True
            owner = owner_of(found, self.owners)
            if owner is not None and owner != self.company_id:
                return False
        return company_id is None or self.company_id is None or company_id == self.company_id

    def mail_belongs(self, contact_id: uuid.UUID | None, *recipients: object) -> bool:
        """An email on the deal: its contact is the account's person, or one of its outside addresses is, or none is outside."""
        outside = [a for value in recipients for a in addresses(value) if not is_ours(a)]
        if contact_id is not None and contact_id in self.stakeholders:
            return True
        if not outside or not self.judges():
            return True
        return any(self.address_belongs(a) or a in self.stakeholders.values() or a in self.filed for a in outside)

    def meeting_belongs(self, attendees: Any, manually_linked: object = False) -> bool:
        """A meeting linked to the deal: linked by hand, or someone from the account is on it, or nobody outside is."""
        if manually_linked or not self.judges():
            return True
        ids = {str(contact_id) for contact_id in self.stakeholders}
        known = {email.lower() for email in self.stakeholders.values() if email}
        outside = False
        for attendee in attendees if isinstance(attendees, list) else []:
            if not isinstance(attendee, dict):
                continue
            email = str(attendee.get("email") or "").strip().lower()
            if str(attendee.get("contact_id") or "") in ids:
                return True
            if "@" in email and not is_ours(email):
                outside = True
                if email in known or email in self.filed or self.address_belongs(email):
                    return True
        return not outside


async def first_kept(session: AsyncSession, query: Any, need: int, keep: Any) -> list[Any]:
    """The first ``need`` rows of an ordered query that pass ``keep``, reading on past the ones that don't, so a page of a
    deal's history is short only when the history is."""
    kept: list[Any] = []
    offset = 0
    while len(kept) < need:
        batch = (await session.execute(query.limit(BATCH).offset(offset))).all()
        kept += [row for row in batch if keep(row)]
        if len(batch) < BATCH:
            break
        offset += BATCH
    return kept[:need]


async def load_company(session: AsyncSession, company_id: uuid.UUID) -> Account:
    """The account as a whole, for what is read per account rather than per deal: its domains, and everyone any of its deals
    has as one of its people."""
    deal_ids = [row[0] for row in (await session.execute(select(_deals.c.id).where(_deals.c.company_id == company_id))).all()]
    accounts = list((await load(session, deal_ids)).values())
    if not accounts:
        found = (await session.execute(select(_companies.c.domain, _companies.c.additional_domains).where(_companies.c.id == company_id))).first()
        return Account(company_id=company_id, domains=real_domains(*found) if found else frozenset())
    first = accounts[0]
    return Account(company_id, first.domains, first.learned, frozenset().union(*(a.by_person for a in accounts)),
                   {person: email for a in accounts for person, email in a.stakeholders.items()}, first.owners, first.filed)  # fmt: skip


async def load(session: AsyncSession, deal_ids: list[uuid.UUID]) -> dict[uuid.UUID, Account]:
    """Each deal's account check, in four reads however many deals: their accounts, the domains in use under them, and
    the people on each deal that belong."""
    if not deal_ids:
        return {}
    company_of = dict((await session.execute(select(_deals.c.id, _deals.c.company_id).where(_deals.c.id.in_(deal_ids)))).all())
    companies = {c for c in company_of.values() if c}
    own: dict[uuid.UUID, frozenset[str]] = {}
    learned: dict[uuid.UUID, set[str]] = {}
    owners: dict[str, uuid.UUID] = {}
    if companies:
        for company_id, domain, aliases in (await session.execute(select(_companies.c.id, _companies.c.domain, _companies.c.additional_domains))).all():
            for found in real_domains(domain, aliases):
                owners.setdefault(found, company_id)
            if company_id in companies:
                own[company_id] = real_domains(domain, aliases)
        domain_of_contact = func.split_part(func.lower(_contacts.c.email), "@", 2)
        in_use = (await session.execute(
            select(_contacts.c.company_id, domain_of_contact).where(_contacts.c.company_id.in_(companies), _contacts.c.email.like("%@%"))
            .group_by(_contacts.c.company_id, domain_of_contact).having(func.count() >= IN_USE)
        )).all()  # fmt: skip
        for company_id, found in in_use:
            if is_work_domain(found) and not is_ours(f"x@{found}"):  # even if it is another account's: Dayforce's people are on ceridian.com
                learned.setdefault(company_id, set()).add(found)
    accounts = {deal_id: Account(company_id=company_of.get(deal_id), domains=own.get(company_of.get(deal_id), frozenset()),
                                 learned=frozenset(learned.get(company_of.get(deal_id), set())), owners=owners) for deal_id in deal_ids}  # fmt: skip
    filed: dict[uuid.UUID, frozenset[str]] = {}
    if companies:  # the contacts filed under each account whose address belongs: the lone ones on a domain nobody wrote down
        by_company: dict[uuid.UUID, set[str]] = {}
        for company_id, found in (await session.execute(
            select(_contacts.c.company_id, func.lower(_contacts.c.email)).where(_contacts.c.company_id.in_(companies), _contacts.c.email.like("%@%"))
        )).all():  # fmt: skip
            by_company.setdefault(company_id, set()).add(found.strip())
        for company_id, found in by_company.items():
            probe = next(a for a in accounts.values() if a.company_id == company_id)
            filed[company_id] = frozenset(e for e in found if probe.person_belongs(e, company_id))
    rows = (await session.execute(
        select(_stakeholders.c.deal_id, _stakeholders.c.contact_id, _BY_HAND.label("by_person"), _contacts.c.email, _contacts.c.company_id)
        .join(_contacts, _contacts.c.id == _stakeholders.c.contact_id).where(_stakeholders.c.deal_id.in_(deal_ids))
    )).all()  # fmt: skip
    on_deal: dict[uuid.UUID, list[Any]] = {}
    for row in rows:
        on_deal.setdefault(row.deal_id, []).append(row)
    result = {}
    for deal_id, account in accounts.items():
        mine = on_deal.get(deal_id, [])
        base = Account(account.company_id, account.domains, account.learned, frozenset(r.contact_id for r in mine if r.by_person), owners=owners)
        people = {r.contact_id: (r.email or "").strip().lower() for r in mine if base.person_belongs(r.email, r.company_id, r.contact_id)}
        result[deal_id] = Account(base.company_id, base.domains, base.learned, base.by_person, people, owners, filed.get(base.company_id, frozenset()))
    return result
