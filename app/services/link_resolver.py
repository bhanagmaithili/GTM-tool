"""Which account, and which deal, a meeting belongs to: the one place the calendar, tl;dv and the nightly relink decide.

They used to decide separately, each with its own idea of a match, and a teammate or another account's contact already on
a deal pulled whatever they attended to it. The rules here are the account check's (``gtm.platform.account_check``):

- Only the people outside Beacon on the invite are looked at, and the account is the one they belong to: their address is
  on its domain or one of its other domains, or on a domain in use by two or more contacts filed under it, or they are a
  contact filed under it (unless their address is another account's).
- An invite with outside people from three or more companies is an event, not an account meeting, and is linked to none.
  A customer with an advisor (two domains) still links when the customer is on it.
- If more than one account fits (the customer, and an advisor that is an account too), only an account with an open deal
  can be it, and only if exactly one has.
- The deal is chosen only if the account has exactly one open deal; otherwise the meeting is linked to the account alone.
  There is no guessing a deal from the most recently active one.
- A title that strongly names a different company than the one found drops the link rather than trust the attendees.
- Its deals are both workspaces' (spec 46.7). A company Sales and Partnerships both work goes to the side with an open deal
  the people are on, else the side whose owner is on it, else Sales (``gtm.modules.partner_accounts.attach``).

A meeting someone linked by hand is never run through this again; callers check ``manually_linked``.
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import array

from app.models.company import Company
from app.models.contact import Contact
from app.models.deal import Deal
from app.repositories.visibility import unscoped_for_background_job
from app.services.internal_domains import get_vendor_domains
from gtm.modules.partner_accounts import attach
from gtm.platform import workspace
from gtm.platform.account_check import is_work_domain, owner_of, real_domains
from gtm.platform.domains import domain_of, is_ours, is_test_prospect

logger = logging.getLogger(__name__)

# A meeting whose external attendees span this many distinct company domains is a multi-party event — a board review, a
# webinar, an accelerator session — not a call with one account, and it must never be auto-attributed to a deal.
#
# Prod ran without this and put four of Beacon's OWN board/MIS reviews onto a client deal (IQVIA 2), which then dragged 103
# unrelated emails onto it, including the company's Series A correspondence — visible to every user, because the pipeline
# is workspace-wide. Threshold measured against all 1,443 prod meetings: 1,294 carry exactly one external domain and 63
# carry two (a customer plus their advisor, investor or note-taker — EQT on the Peak3 deal, Treelife on the Zellis MSA),
# all legitimate. Only 8 meetings ever reached three, and every one of those that had been auto-linked was part of this
# bug. Three is where real meetings stop and multi-party events begin.
MULTI_PARTY_DOMAIN_THRESHOLD = 3
# A deal in one of these stages isn't being worked: a meeting is never linked to it on its own.
CLOSED_STAGES = frozenset({"closed_won", "closed_lost", "not_a_fit", "cold", "on_hold", "nurture", "churned", "closed", "p_not_a_fit", "p_on_hold", "p_lost", "p_dormant"})
IN_USE = 2


def is_multi_party_event(external_domains: list[str]) -> bool:
    """True when attendee domains say 'event', not 'account meeting'."""
    return len(external_domains) >= MULTI_PARTY_DOMAIN_THRESHOLD


def is_open_stage(stage: str | None) -> bool:
    return (stage or "").strip().lower() not in CLOSED_STAGES


@dataclass(frozen=True)
class Link:
    company_id: uuid.UUID | None = None
    deal_id: uuid.UUID | None = None
    workspace: str = "sales"


def _name_key(value: str | None) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", " ", (value or "").strip().lower())
    return " ".join(cleaned.split())


async def company_name_candidates(session) -> list[tuple[str, uuid.UUID, str]]:
    """Every account's name, normalised and longest first, for the title check; load once for a batch."""
    rows = (await session.execute(select(Company.id, Company.name))).all()
    found = [(key, row.id, row.name) for row in rows if len(key := _name_key(row.name)) >= 4]
    return sorted(found, key=lambda item: len(item[0]), reverse=True)


def title_company_match(title: str, candidates: list[tuple[str, uuid.UUID, str]]) -> uuid.UUID | None:
    """The account a title strongly names: a whole-token match of a name of at least four characters, the longest wins, and
    two equally long that disagree name nobody. Returns None on ambiguity — we never guess."""
    padded = f" {_name_key(title)} "
    if not padded.strip():
        return None
    matches = [(key, company_id) for key, company_id, _ in candidates if f" {key} " in padded]
    if not matches:
        return None
    longest = max(len(key) for key, _ in matches)
    top = {company_id for key, company_id in matches if len(key) == longest}
    return next(iter(top)) if len(top) == 1 else None


async def _accounts_for(session, emails: list[str], domains: list[str]) -> set[uuid.UUID]:
    """The accounts the outside people on an invite could belong to."""
    found: set[uuid.UUID] = set()
    owners: dict[str, uuid.UUID] = {}
    wanted = list({".".join(labels[i:]) for d in domains for labels in [d.split(".")] for i in range(len(labels) - 1)})  # each domain and its parents
    if wanted:
        query = select(Company.id, Company.domain, Company.additional_domains).where(or_(func.lower(Company.domain).in_(wanted), Company.additional_domains.has_any(array(wanted))))
        for company_id, domain, aliases in (await session.execute(query)).all():
            for own in real_domains(domain, aliases):
                owners.setdefault(own, company_id)
    found.update(owner for d in domains if (owner := owner_of(d, owners)) is not None)
    if domains:  # a domain two or more contacts filed under an account share, that no other account owns
        host = func.split_part(func.lower(Contact.email), "@", 2)
        rows = (await session.execute(
            select(Contact.company_id, host).where(Contact.company_id.is_not(None), host.in_(domains)).group_by(Contact.company_id, host).having(func.count() >= IN_USE)
        )).all()  # fmt: skip
        found.update(company_id for company_id, d in rows if owner_of(d, owners) in (None, company_id))  # a domain someone owns links to its owner
    if emails:  # a contact we know, filed under an account, unless their address is another account's
        for company_id, email in (await session.execute(
            select(Contact.company_id, func.lower(Contact.email)).where(Contact.company_id.is_not(None), func.lower(Contact.email).in_(emails))
        )).all():  # fmt: skip
            if owner_of(domain_of(email), owners) in (None, company_id):
                found.add(company_id)
    return found


async def _open_deals(session, company_id: uuid.UUID) -> list[Deal]:
    """Its open deals in both workspaces."""
    query = unscoped_for_background_job(Deal, "link resolver system work").where(Deal.company_id == company_id).execution_options(**workspace.ALL_WORKSPACES)
    rows = (await session.execute(query)).scalars().all()
    return [deal for deal in rows if is_open_stage(deal.stage) and getattr(deal, "deleted_at", None) is None]


async def resolve(session, outside_emails: list[str], *, title: str | None = None, name_candidates: list[tuple[str, uuid.UUID, str]] | None = None, owner_id: uuid.UUID | None = None) -> Link:
    """The account, its workspace, and its deal there if it has exactly one open, for a meeting with these outside people
    on it. ``owner_id`` is whose mailbox or calendar it's in."""
    # A vendor, lawyer or advisor on the invite (Settings) is never the account: a Beeline legal call with a Treelife lawyer was
    # linked to Treelife, our own legal firm, because it was the only account among the guests.
    vendors = await get_vendor_domains(session)
    emails = list(dict.fromkeys(e.strip().lower() for e in outside_emails if e and "@" in e and not is_ours(e) and domain_of(e.strip().lower()).removeprefix("www.") not in vendors))
    domains = list(dict.fromkeys(d for e in emails if not is_test_prospect(e) and is_work_domain(d := domain_of(e).removeprefix("www."))))
    if not emails:
        return Link()
    if is_multi_party_event(domains):
        logger.info("link_resolver: %d outside companies on one invite — left unlinked (multi-party)", len(domains))
        return Link()
    candidates = await _accounts_for(session, emails, domains)
    if len(candidates) > 1:  # the customer and an advisor that is an account too: only the one with a deal can be it
        with_deals = [company_id for company_id in candidates if await _open_deals(session, company_id)]
        candidates = set(with_deals) if len(with_deals) == 1 else set()
    if len(candidates) != 1:
        return Link()
    company_id = next(iter(candidates))
    if title:
        named = title_company_match(title, name_candidates if name_candidates is not None else await company_name_candidates(session))
        if named is not None and named != company_id:
            logger.info("link_resolver: the title names a different account than the attendees — left unlinked")
            return Link()
    deals = await _open_deals(session, company_id)
    side = await attach.side_for(session, company_id, deals, emails, owner_id)
    here = [deal.id for deal in deals if (deal.workspace or workspace.SALES) == side]
    return Link(company_id, here[0] if len(here) == 1 else None, side)
