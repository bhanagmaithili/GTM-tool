"""Who goes to Crustdata, and in what order (Rakesh's priority order, 24 Nov 2026: /data/handover/CRUSTDATA-CONTRACT-24NOV.md). Reads only; writes nothing.

ACCOUNTS (one company call each; research and intent signals come from the same answer). Each account lands in the FIRST tier that fits:
  A1 prospects in an ACTIVE or queued campaign   A2 a deal in a LIVE stage (a partner account: any open deal)   A5 NOT A FIT / do-not-contact (by status or deal), LAST
  A4 ON HOLD (a deal on hold)   A5 its only open deals are in a PARKED stage (cold, reprospect, backlog, nurture, churned)   A3 assigned to an AE or SDR   A4 everything else sourced (backlog, marketing leads, imports)
The tiers RUN in the order A1, A2, A3, A4, A5 (A1 to A4 in phase 1, A5 in phase 3). Inside a tier an account with no motion goes first.
TRACK F (find people): an account that is not do-not-contact and has 3 or fewer prospects is looked up for up to 5, in the same A-order, in phase 2.
PROSPECTS, first tier that fits: P1 in an active or queued sequence, P2 the account has an open deal, P6 the account is not a fit / do-not-contact / closed-lost only or the person is do-not-contact,
P3 owned by a rep, P4 everything else (P4 and P5 are one tier). RUN order: P1, P2, P3, P4, T, P6. T = people Apollo answered 'none' for in the last 30 days (still missing that field): asked in their own tier
when that comes earlier, otherwise here, before P6; a person asked before is skipped by the RECHECK rule, so nobody is asked twice.
A person is asked for the fields they lack (email or a bounced one, LinkedIn, phone). Someone asked of Crustdata inside RECHECK days is skipped, unless --force.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.enrichment import providers
from gtm.modules.intent.vocabulary import ACTIVE_STAGES as LIVE_STAGES

ACCOUNT_RUN_ORDER = ("A1", "A2", "A3", "A4", "A5")
PROSPECT_RUN_ORDER = ("P1", "P2", "P3", "P4", "T", "P6")
CLOSED = frozenset({"closed_won", "closed_lost", "p_lost"})
PARKED = frozenset({"cold", "reprospect", "backlog", "nurture", "churned"})
ACCOUNT_PRICE = 2.0  # credits per matched company (worst case: every one matches)
SEARCH_PRICE, EMAIL_PRICE, PHONE_PRICE = 0.13, 1.0, 2.0  # worst case per person: a name search, a business email, a phone


@dataclass
class AccountFacts:
    id: uuid.UUID
    domain: str
    partner: bool
    active_sequence: bool
    stages: list[str]
    do_not_target: bool
    account_status: str | None
    assigned: bool
    motion: str | None
    fetched_at: str | None  # when Crustdata was last asked about it (enrichment_sources["crustdata"].fetched_at)
    name: str = ""
    prospects: int = 0  # contacts of the account
    personas: Any = None  # the account's own research personas (sourcing_accounts.research["personas"])
    found_at: str | None = None  # when people were last looked for (enrichment_sources["crustdata_find"].fetched_at)

    def open_stages(self) -> list[str]:
        return [stage for stage in self.stages if stage not in CLOSED]


def account_tier(f: AccountFacts) -> str:
    live = bool(f.open_stages()) if f.partner else any(stage in LIVE_STAGES for stage in f.open_stages())
    if f.active_sequence:
        return "A1"
    if live:
        return "A2"
    if f.account_status in ("not_a_fit", "dnd") or f.do_not_target or "not_a_fit" in f.stages:
        return "A5"  # not a fit and do-not-contact accounts go last
    if "on_hold" in f.stages:
        return "A4"
    if f.open_stages() and all(stage in PARKED for stage in f.open_stages()):
        return "A5"
    return "A3" if f.assigned else "A4"


@dataclass
class PersonFacts:
    id: uuid.UUID
    company_id: uuid.UUID | None
    name: str
    email: str | None
    email_status: str | None
    phone: str | None
    phone_status: str | None
    linkedin_url: str | None
    do_not_contact: bool
    active_sequence: bool
    owned: bool
    account_open_deal: bool
    account_not_a_fit: bool
    partner: bool = False
    fetched: dict[str, bool] = field(default_factory=dict)  # field -> Crustdata was asked about it inside RECHECK
    apollo_none: set[str] = field(default_factory=set)  # fields Apollo answered 'none' for in the last 30 days

    def blank(self) -> set[str]:
        """What the person lacks, by the test the Apollo step uses (email or a bounced one, LinkedIn, a phone or one known wrong)."""
        return providers.blank_fields(SimpleNamespace(email=self.email, email_status=self.email_status, linkedin_url=self.linkedin_url, phone=self.phone, phone_status=self.phone_status), phone=True)


def person_tier(f: PersonFacts) -> str:
    if f.active_sequence:
        return "P1"
    if f.account_open_deal:
        return "P2"
    if f.account_not_a_fit or f.do_not_contact:
        return "P6"
    return "P3" if f.owned else "P4"


def person_cost(f: PersonFacts, wanted: set[str]) -> float:
    """The most this person can cost: a name search when there is no LinkedIn address to start from, a business email, a phone (each only when found)."""
    return (SEARCH_PRICE if not f.linkedin_url else 0.0) + (EMAIL_PRICE if "email" in wanted else 0.0) + (PHONE_PRICE if "phone" in wanted else 0.0)


_ACCOUNTS = """
SELECT c.id, c.name, c.domain, c.account_status, c.assigned_to_id IS NOT NULL AS assigned, c.motion,
  EXISTS (SELECT 1 FROM company_workspace w WHERE w.company_id = c.id AND w.workspace = 'partner') AS partner,
  (SELECT w.motion FROM company_workspace w WHERE w.company_id = c.id AND w.workspace = 'partner' LIMIT 1) AS partner_motion,
  EXISTS (SELECT 1 FROM enrollments e JOIN contacts p ON p.id = e.contact_id WHERE p.company_id = c.id AND e.status IN ('active', 'queued')) AS active_sequence,
  COALESCE((SELECT array_agg(d.stage) FROM deals d WHERE d.company_id = c.id AND d.deleted_at IS NULL), '{}') AS stages,
  COALESCE((SELECT bool_or(d.do_not_target) FROM deals d WHERE d.company_id = c.id AND d.deleted_at IS NULL), false) AS dnt,
  c.enrichment_sources -> 'crustdata' ->> 'fetched_at' AS fetched_at, c.enrichment_sources -> 'crustdata_find' ->> 'fetched_at' AS found_at,
  (SELECT count(*) FROM contacts p WHERE p.company_id = c.id) AS prospect_count,
  (SELECT s.research -> 'personas' FROM sourcing_accounts s WHERE s.company_id = c.id AND s.is_test IS NOT TRUE ORDER BY s.updated_at DESC LIMIT 1) AS personas
FROM companies c WHERE c.deleted_at IS NULL AND c.merged_into_id IS NULL AND c.domain NOT LIKE :unresolved
"""


async def account_facts(session: AsyncSession) -> list[AccountFacts]:
    rows = (await session.execute(text(_ACCOUNTS), {"unresolved": f"%{UNRESOLVED_DOMAIN_SUFFIX}"})).mappings().all()
    return [
        AccountFacts(id=r["id"], name=r["name"], domain=r["domain"], partner=r["partner"], active_sequence=r["active_sequence"], stages=list(r["stages"] or []), do_not_target=bool(r["dnt"]),
                     account_status=r["account_status"], assigned=r["assigned"], motion=(r["partner_motion"] if r["partner"] and not r["motion"] else r["motion"]), fetched_at=r["fetched_at"],
                     prospects=int(r["prospect_count"] or 0), personas=r["personas"], found_at=r["found_at"])
        for r in rows
        if (r["domain"] or "").strip()
    ]  # fmt: skip


def rechecked(fetched_at: str | None, now: datetime) -> bool:
    """Asked inside RECHECK days (an unreadable stamp counts as not asked)."""
    try:
        return bool(fetched_at) and datetime.fromisoformat(str(fetched_at).rstrip("Z")) >= now - providers.RECHECK
    except ValueError:
        return False


def plan_accounts(facts: list[AccountFacts], now: datetime, *, force: bool = False) -> dict[str, list[AccountFacts]]:
    """Accounts to ask, by tier, no-motion first; the ones asked inside RECHECK days are left out (counted by the caller from ``skipped``)."""
    tiers: dict[str, list[AccountFacts]] = {name: [] for name in ACCOUNT_RUN_ORDER}
    for f in facts:
        if force or not rechecked(f.fetched_at, now):
            tiers[account_tier(f)].append(f)
    for rows in tiers.values():
        rows.sort(key=lambda f: (bool((f.motion or "").strip()), f.name.lower()))
    return tiers


_PEOPLE = """
SELECT p.id, p.company_id, trim(coalesce(p.first_name,'') || ' ' || coalesce(p.last_name,'')) AS name, p.email, p.email_status, p.phone, p.phone_status, p.linkedin_url, p.do_not_contact,
  EXISTS (SELECT 1 FROM enrollments e WHERE e.contact_id = p.id AND e.status IN ('active', 'queued')) AS active_sequence,
  p.assigned_to_id IS NOT NULL AS owned,
  EXISTS (SELECT 1 FROM deals d WHERE d.company_id = p.company_id AND d.deleted_at IS NULL AND d.stage NOT IN ('closed_won', 'closed_lost', 'p_lost')) AS open_deal,
  (c.account_status IN ('not_a_fit', 'dnd') OR EXISTS (SELECT 1 FROM deals d WHERE d.company_id = p.company_id AND d.deleted_at IS NULL AND (d.stage = 'not_a_fit' OR d.do_not_target))) AS not_a_fit,
  EXISTS (SELECT 1 FROM company_workspace w WHERE w.company_id = p.company_id AND w.workspace = 'partner') AS partner
FROM contacts p LEFT JOIN companies c ON c.id = p.company_id
"""


async def person_facts(session: AsyncSession, now: datetime) -> list[PersonFacts]:
    out: dict[uuid.UUID, PersonFacts] = {}
    for r in (await session.execute(text(_PEOPLE))).mappings().all():
        out[r["id"]] = PersonFacts(id=r["id"], company_id=r["company_id"], name=r["name"], email=r["email"], email_status=r["email_status"], phone=r["phone"], phone_status=r["phone_status"], linkedin_url=r["linkedin_url"],
                                   do_not_contact=bool(r["do_not_contact"]), active_sequence=r["active_sequence"], owned=r["owned"], account_open_deal=r["open_deal"], account_not_a_fit=bool(r["not_a_fit"]), partner=r["partner"])  # fmt: skip
    since = now - providers.RECHECK
    for kind, rows in (
        ("fetched", await session.execute(text("SELECT contact_id, field FROM enrichment_provider_calls WHERE provider = 'crustdata' AND contact_id IS NOT NULL AND at >= :since AND outcome IN ('found','none','mismatch','kept')"), {"since": since})),
        ("none", await session.execute(text("SELECT DISTINCT contact_id, field FROM enrichment_provider_calls WHERE provider = 'apollo' AND outcome = 'none' AND contact_id IS NOT NULL AND at >= :since"), {"since": since})),
    ):
        for contact_id, field_name in rows.all():
            if contact_id in out:
                (out[contact_id].fetched.__setitem__(field_name, True) if kind == "fetched" else out[contact_id].apollo_none.add(field_name))
    return list(out.values())


def plan_people(facts: list[PersonFacts], *, force: bool = False) -> tuple[dict[str, list[tuple[PersonFacts, set[str]]]], dict[str, int]]:
    """People to ask by tier with the fields each lacks; a field asked of Crustdata inside RECHECK days is dropped (skipped counted per tier). T takes those P6 would otherwise hold only when nothing earlier did."""
    tiers: dict[str, list[tuple[PersonFacts, set[str]]]] = {name: [] for name in PROSPECT_RUN_ORDER}
    skipped: dict[str, int] = {name: 0 for name in PROSPECT_RUN_ORDER}
    for f in facts:
        lacking = f.blank()
        if not lacking:
            continue
        wanted = {name for name in lacking if force or not f.fetched.get(name)}
        tier = person_tier(f)
        if not wanted:
            skipped[tier] += 1
            continue
        if tier == "P6" and wanted & f.apollo_none:
            tiers["T"].append((f, wanted))  # Apollo said none: before the not-a-fit people
        else:
            tiers[tier].append((f, wanted))
    return tiers, skipped


def third_source_people(facts: list[PersonFacts], *, force: bool = False) -> list[tuple[PersonFacts, set[str]]]:
    """The T list read on its own (the third-source subcommand): everyone Apollo answered 'none' for in the last 30 days who still lacks that field, in any tier."""
    out = []
    for f in facts:
        wanted = {name for name in f.blank() & f.apollo_none if force or not f.fetched.get(name)}
        if wanted:
            out.append((f, wanted))
    out.sort(key=lambda item: PROSPECT_RUN_ORDER.index(person_tier(item[0])))
    return out


def summary_rows(tiers: dict[str, list[Any]], cost: Any) -> list[dict[str, Any]]:
    return [{"tier": name, "count": len(rows), "credits_worst_case": round(sum(cost(row) for row in rows), 2)} for name, rows in tiers.items()]


TARGET = 5
FIND_UP_TO = 3  # an account with this many prospects or fewer is looked up for more
SEARCH_RESULT_PRICE = 0.23  # a search result with the experience filter and field (0.03 + 0.1 + 0.1)
FIND_LIMIT_FACTOR = 3  # results asked for per prospect still missing, so duplicates and wrong people can be dropped


def find_slots(f: AccountFacts) -> int:
    return max(0, TARGET - f.prospects)


def find_search_limit(f: AccountFacts) -> int:
    return min(25, find_slots(f) * FIND_LIMIT_FACTOR)


def find_cost(f: AccountFacts, with_phone: bool = False) -> float:
    """The most one account's find can cost: the search results asked for, then a business email (and a phone if asked) for each person kept."""
    return round(find_search_limit(f) * SEARCH_RESULT_PRICE + find_slots(f) * (EMAIL_PRICE + (PHONE_PRICE if with_phone else 0.0)), 2)


def plan_find(facts: list[AccountFacts], now: datetime, *, force: bool = False) -> dict[str, list[AccountFacts]]:
    """Track F: accounts (not do-not-contact) with 3 or fewer prospects, by the account tier order, no motion first. One looked up inside RECHECK days is left out."""
    tiers: dict[str, list[AccountFacts]] = {name: [] for name in ACCOUNT_RUN_ORDER}
    for f in facts:
        if f.account_status == "dnd" or f.prospects > FIND_UP_TO or not find_slots(f):
            continue
        if force or not rechecked(f.found_at, now):
            tiers[account_tier(f)].append(f)
    for rows in tiers.values():
        rows.sort(key=lambda f: (bool((f.motion or "").strip()), f.name.lower()))
    return tiers
