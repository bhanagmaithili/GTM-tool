"""Who goes to Crustdata, and in what order (Rakesh's priority order, 24 Nov 2026: /data/handover/CRUSTDATA-CONTRACT-24NOV.md). Reads only; writes nothing.

ACCOUNTS (one company call each; research and intent signals come from the same answer). Each account lands in the FIRST tier that fits:
  A1 prospects in an ACTIVE or queued campaign   A2 a deal in a LIVE stage (a partner account: any open deal)   A5 NOT A FIT / do-not-contact (by status or deal), LAST
  A4 ON HOLD (a deal on hold)   A5 its only open deals are in a PARKED stage (cold, reprospect, backlog, nurture, churned)   A3 assigned to an AE or SDR   A4 everything else sourced (backlog, marketing leads, imports)
The tiers RUN in the order A1, A2, A3, A4, A5 (A1 to A4 in phase 1, A5 in phase 3). Inside a tier an account with no motion goes first.
TRACK F (find people): an account that is not do-not-contact and has 3 or fewer prospects is looked up for up to 5, in the same A-order, in phase 2.
PROSPECTS, first tier that fits: P1 in an active or queued sequence, P2 the account has an open deal, P6 the account is not a fit / do-not-contact / closed-lost only or the person is do-not-contact,
P3 owned by a rep, P4 everything else (P4 and P5 are one tier). RUN order: P1, P2, P3, P4, T, P6. T = the people Apollo answered 'none' for a LinkedIn address in the last 30 days (and still lack one): asked in their own
tier when that comes earlier, otherwise here, before P6; a person asked before is skipped by the RECHECK rule, so nobody is asked twice.
GAP-FILL ONLY (the key Rakesh entered returns profile data, not emails or phones): a person is sent only when the CRM lacks a LinkedIn address (found by a name and company search) or a title (person enrich, 1 credit). Seniority is NOT a gap (the CRM's title rule derives it), nor are past companies. Someone with both is never sent, and someone who only lacks
an email or phone is never sent. Someone asked of Crustdata inside RECHECK days is skipped, unless --force.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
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
# What this key pays per call (Rakesh's Test, 24 Nov: company data 2, company match 0.2, search 0.03, person data 1, person match 1). A people search that filters on the company and returns the experience group (title, seniority) is 0.1 + 0.1 more a result.
# ``set_prices`` replaces them from the account's own /account/endpoints when the tool can read it.
PRICES: dict[str, float] = {"company": 2.0, "technographics": 2.0, "enrich": 1.0, "identify": 1.0, "search_result": 0.23}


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
    title: str | None = None
    seniority: str | None = None
    account_open_deal: bool = False
    account_not_a_fit: bool = False
    partner: bool = False
    fetched: dict[str, bool] = field(default_factory=dict)  # field -> Crustdata was asked about it inside RECHECK
    apollo_none: set[str] = field(default_factory=set)  # fields Apollo answered 'none' for in the last 30 days

    def gaps(self) -> set[str]:
        """What the CRM lacks that Crustdata can give with this key: a LinkedIn address or a title. Seniority is not a gap (the CRM's title rule derives it), nor are past companies, nor an email or phone."""
        return {name for name in ("linkedin_url", "title") if not str(getattr(self, name) or "").strip()}


def person_tier(f: PersonFacts) -> str:
    if f.active_sequence:
        return "P1"
    if f.account_open_deal:
        return "P2"
    if f.account_not_a_fit or f.do_not_contact:
        return "P6"
    return "P3" if f.owned else "P4"


def person_cost(f: PersonFacts, wanted: set[str] | None = None) -> float:
    """The most this person can cost: person enrich (1), and first, when they have no LinkedIn address, a name search and (if an email is known) an identify."""
    find = 0.0 if (f.linkedin_url or "").strip() else PRICES["search_result"] + (PRICES["identify"] if (f.email or "").strip() else 0.0)
    return round(find + PRICES["enrich"], 2)


def set_prices(body: Any) -> dict[str, float]:
    """Take this account's real prices from the answer of /account/endpoints (base_credits per endpoint; a search adds its experience-filter charge)."""
    by_path = {e.get("path"): e for e in (body.get("endpoints") if isinstance(body, dict) else None) or [] if isinstance(e, dict) and e.get("status") == "enabled"}

    def base(path: str) -> float | None:
        value = (by_path.get(path) or {}).get("base_credits")
        return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None

    search = by_path.get("/person/search") or {}
    group = lambda key: next((float(x["credits"]) for x in search.get(key) or [] if isinstance(x, dict) and x.get("field") == "experience" and isinstance(x.get("credits"), int | float)), 0.1)  # noqa: E731
    extra = group("premium_filters") + group("premium_fields")  # filtering on the company's domain and receiving the title are each charged
    tech = next((float(x["credits"]) for x in (by_path.get("/company/enrich") or {}).get("premium_fields") or [] if isinstance(x, dict) and x.get("field") == "technographics" and isinstance(x.get("credits"), int | float)), None)
    if tech is not None:
        PRICES["technographics"] = tech
    for key, path in (("company", "/company/enrich"), ("enrich", "/person/enrich"), ("identify", "/person/identify")):
        if (value := base(path)) is not None:
            PRICES[key] = value
    if (value := base("/person/search")) is not None:
        PRICES["search_result"] = round(value + extra, 4)
    return dict(PRICES)


def _own_side(company: str) -> str:
    """Deals are workspace-scoped and raw SQL is not scoped by the listener, so the filter is explicit: a company's deals on ITS OWN side (the partner workspace's deals for a company with a partner row, Sales deals for the rest)."""
    return f"d.workspace = (CASE WHEN EXISTS (SELECT 1 FROM company_workspace w WHERE w.company_id = {company} AND w.workspace = 'partner') THEN 'partner' ELSE 'sales' END)"


own_c, own_p = _own_side("c.id"), _own_side("p.company_id")
_ACCOUNTS = f"""
SELECT c.id, c.name, c.domain, c.account_status, c.assigned_to_id IS NOT NULL AS assigned, c.motion,
  EXISTS (SELECT 1 FROM company_workspace w WHERE w.company_id = c.id AND w.workspace = 'partner') AS partner,
  (SELECT w.motion FROM company_workspace w WHERE w.company_id = c.id AND w.workspace = 'partner' LIMIT 1) AS partner_motion,
  EXISTS (SELECT 1 FROM enrollments e JOIN contacts p ON p.id = e.contact_id WHERE p.company_id = c.id AND e.status IN ('active', 'queued')) AS active_sequence,
  COALESCE((SELECT array_agg(d.stage) FROM deals d WHERE d.company_id = c.id AND d.deleted_at IS NULL AND {own_c}), '{{}}') AS stages,
  COALESCE((SELECT bool_or(d.do_not_target) FROM deals d WHERE d.company_id = c.id AND d.deleted_at IS NULL AND {own_c}), false) AS dnt,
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


_PEOPLE = f"""
SELECT p.id, p.company_id, trim(coalesce(p.first_name,'') || ' ' || coalesce(p.last_name,'')) AS name, p.email, p.email_status, p.phone, p.phone_status, p.linkedin_url, p.title, p.seniority, p.do_not_contact,
  EXISTS (SELECT 1 FROM enrollments e WHERE e.contact_id = p.id AND e.status IN ('active', 'queued')) AS active_sequence,
  p.assigned_to_id IS NOT NULL AS owned,
  EXISTS (SELECT 1 FROM deals d WHERE d.company_id = p.company_id AND d.deleted_at IS NULL AND {own_p} AND d.stage NOT IN ('closed_won', 'closed_lost', 'p_lost')) AS open_deal,
  (c.account_status IN ('not_a_fit', 'dnd') OR EXISTS (SELECT 1 FROM deals d WHERE d.company_id = p.company_id AND d.deleted_at IS NULL AND {own_p} AND (d.stage = 'not_a_fit' OR d.do_not_target))) AS not_a_fit,
  EXISTS (SELECT 1 FROM company_workspace w WHERE w.company_id = p.company_id AND w.workspace = 'partner') AS partner
FROM contacts p LEFT JOIN companies c ON c.id = p.company_id
"""


async def person_facts(session: AsyncSession, now: datetime) -> list[PersonFacts]:
    out: dict[uuid.UUID, PersonFacts] = {}
    for r in (await session.execute(text(_PEOPLE))).mappings().all():
        out[r["id"]] = PersonFacts(id=r["id"], company_id=r["company_id"], name=r["name"], email=r["email"], email_status=r["email_status"], phone=r["phone"], phone_status=r["phone_status"], linkedin_url=r["linkedin_url"], title=r["title"], seniority=r["seniority"],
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
    """People to ask by tier with the gaps each has. A person with no gap is not listed; one asked of Crustdata inside RECHECK days is skipped and counted. T takes the people P6 would otherwise hold whom
    Apollo answered 'none' for a LinkedIn address."""
    tiers: dict[str, list[tuple[PersonFacts, set[str]]]] = {name: [] for name in PROSPECT_RUN_ORDER}
    skipped: dict[str, int] = {name: 0 for name in PROSPECT_RUN_ORDER}
    for f in facts:
        wanted = f.gaps()
        if not wanted:
            continue
        tier = person_tier(f)
        if not force and (f.fetched.get("profile") or f.fetched.get("linkedin_url")):
            skipped[tier] += 1
            continue
        if tier == "P6" and "linkedin_url" in wanted and "linkedin_url" in f.apollo_none:
            tiers["T"].append((f, wanted))  # Apollo said none for the address: before the not-a-fit people
        else:
            tiers[tier].append((f, wanted))
    return tiers, skipped


def third_source_people(facts: list[PersonFacts], *, force: bool = False) -> list[tuple[PersonFacts, set[str]]]:
    """The T list read on its own: the people Apollo answered 'none' for a LinkedIn address in the last 30 days who still lack one, in any tier. (Email and phone cases are not asked: this key has no contact data.)"""
    out = []
    for f in facts:
        if "linkedin_url" in f.gaps() and "linkedin_url" in f.apollo_none and (force or not (f.fetched.get("profile") or f.fetched.get("linkedin_url"))):
            out.append((f, f.gaps()))
    out.sort(key=lambda item: PROSPECT_RUN_ORDER.index(person_tier(item[0])))
    return out


def summary_rows(tiers: dict[str, list[Any]], cost: Any) -> list[dict[str, Any]]:
    return [{"tier": name, "count": len(rows), "credits_worst_case": round(sum(cost(row) for row in rows), 2)} for name, rows in tiers.items()]


TARGET = 5
FIND_UP_TO = 3  # an account with this many prospects or fewer is looked up for more
FIND_LIMIT_FACTOR = 2  # results asked for per prospect still missing, so duplicates and wrong people can be dropped


MULTI_MATCH = 1.25  # a domain can return several companies and each is billed (notion.so returned 3 = 6 credits): the plan counts 2.5 an account, the ledger the real charge


def account_cost(technographics: bool = False) -> float:
    """What the plan counts for one company call: the record (2) times a multi-match allowance (2.5). Technographics (+2) needs a field grant this key lacks, so it is not asked unless a later key has it."""
    return round(PRICES["company"] * MULTI_MATCH + (PRICES["technographics"] if technographics else 0.0), 2)


def find_slots(f: AccountFacts) -> int:
    return max(0, TARGET - f.prospects)


def find_search_limit(f: AccountFacts) -> int:
    return min(25, max(find_slots(f), find_slots(f) * FIND_LIMIT_FACTOR))


def find_cost(f: AccountFacts) -> float:
    """The most one account's find can cost: the search results asked for, then a person enrich (1) for each person kept. No email or phone (this key has none)."""
    return round(find_search_limit(f) * PRICES["search_result"] + find_slots(f) * PRICES["enrich"], 2)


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
