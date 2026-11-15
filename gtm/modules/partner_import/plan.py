"""The dry run (spec 46.17): what the import would create or update, and every row it would refuse. It reads and never writes."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.accounts.partner_vocabulary import ENTITY
from gtm.modules.dealcycle.closed import closed_stages
from gtm.modules.deals import partner_stages
from gtm.modules.deals.models import DealRecord as D
from gtm.modules.partner_import import parse
from gtm.modules.partner_import.schemas import MergeLine, PartnerImportDryRun, RowIssue, TabDryRun
from gtm.modules.partner_import.template import ACTIVITY_TYPES, ROLES, TABS, norm
from gtm.modules.prospecting.sources import normalize_domain
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.platform import picklists, workspace
from gtm.platform.identity import UserRecord

_TAG_FIELDS = {"partner_types": "partner_type", "platforms": "platforms", "tier": "tier", "motion": "motion", "source": "source"}
_ALL = workspace.ALL_WORKSPACES
# The sheet's words for what the CRM's lists call differently.
TAG_ALIASES = {
    "partner_types": {"gsi global si": "GSI", "bsi boutique si": "BSI"},
    "platforms": {"microsoft dynamics": "Dynamics", "dynamics 365": "Dynamics"},
    "motion": {"m3 si partner suite": "M3", "m5 agent studio via si": "M5"},
}
ACTIVITY_TYPE_OF = {"document shared": "note"}
_ACTIVITY_TYPE = {"document shared": "note"}  # the team's sheet type, kept as a note


@dataclass
class Tally:
    tab: str
    sheet: parse.Sheet
    create: int = 0
    update: int = 0
    issues: list[RowIssue] = field(default_factory=list)

    def error(self, row: parse.Row, message: str) -> None:
        self.issues.append(RowIssue(row=row.number, kind="error", message=message))

    def result(self) -> TabDryRun:
        missing = [RowIssue(row=1, kind="error", message=f"The column {label} is missing.") for label in self.sheet.missing_columns]
        return TabDryRun(tab=self.tab, found=self.sheet.found, rows=len(self.sheet.rows), create=self.create, update=self.update, skipped=self.sheet.skipped, issues=[*missing, *self.issues])


def _day(value: str) -> bool:
    for parse_ in (date.fromisoformat, lambda v: datetime.strptime(v, "%d/%m/%Y"), lambda v: datetime.strptime(v, "%m/%d/%Y")):
        try:
            parse_(value)
            return True
        except ValueError:
            continue
    return False


def _number(value: str) -> bool:
    try:
        float(value.replace(",", "").replace("$", ""))
        return True
    except ValueError:
        return False


def _linkedin(value: str) -> str:
    return value.strip().lower().split("?")[0].rstrip("/").removeprefix("https://").removeprefix("http://").removeprefix("www.")


class Directory:
    """Who and what already exists, loaded once."""

    def __init__(self) -> None:
        self.people: dict[str, UserRecord] = {}
        self.team: set[uuid.UUID] = set()
        self.stages: dict[str, str] = {}
        self.partners: dict[str, tuple[uuid.UUID, uuid.UUID | None]] = {}  # domain -> company id, partner AE
        self.companies: dict[str, uuid.UUID] = {}
        self.prospects: set[str] = set()
        self.partner_deals: set[tuple[uuid.UUID, str]] = set()
        self.sales_deals: dict[str, list[uuid.UUID]] = {}
        self.sales_by_domain: dict[str, list[uuid.UUID]] = {}
        self.tags: dict[str, set[str]] = {}
        self.user_names: dict[uuid.UUID, str] = {}
        self.company_names: dict[str, str] = {}  # domain -> account name
        self.partner_info: dict[str, dict] = {}  # domain -> the Partnerships row's fields
        self.prospect_info: dict[str, dict] = {}  # e:/l: key -> that person's fields
        self.prospects_by_name: dict[tuple[str, str], list[dict]] = {}  # (company id, "first last") -> people
        self.deal_info: dict[tuple[uuid.UUID, str], dict] = {}  # (company id, lowered name) -> a Partnerships deal's fields
        self.deals_by_company: dict[uuid.UUID, list[str]] = {}

    @classmethod
    async def load(cls, session: AsyncSession) -> Directory:
        d = cls()
        for user in (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)))).all():
            d.people[norm(user.name)] = d.people[norm(user.email)] = user
            d.user_names[user.id] = user.name
        d.team = await workspace.partnerships_team(session)
        saved, _ = await partner_stages.stored(session)
        for row in saved if isinstance(saved, list) and saved else partner_stages.DEFAULT_STAGES:
            d.stages[norm(row["id"])] = d.stages[norm(row["id"]).removeprefix("p ")] = d.stages[norm(row["label"])] = str(row["id"])
        for company in (await session.execute(select(A.id, A.domain, A.name))).all():
            d.companies[normalize_domain(company.domain)] = company.id
            d.company_names[normalize_domain(company.domain)] = company.name or ""
        for row in (await session.execute(select(A.domain, W.company_id, W.ae_id, W.sdr_id, W.tier, W.motion, W.source, W.partner_types, W.platforms).join(W, W.company_id == A.id).where(W.workspace == workspace.PARTNER))).all():
            d.partners[normalize_domain(row.domain)] = (row.company_id, row.ae_id)
            d.partner_info[normalize_domain(row.domain)] = {"owner": row.ae_id, "sdr": row.sdr_id, "tier": row.tier, "motion": row.motion, "source": row.source, "partner_types": row.partner_types or [], "platforms": row.platforms or []}
        for prospect in (await session.execute(select(P.email, P.linkedin_url, P.first_name, P.last_name, P.title, P.phone, P.company_id))).all():
            keys = {key for key in (f"e:{(prospect.email or '').strip().lower()}", f"l:{_linkedin(prospect.linkedin_url or '')}") if key[2:]}
            d.prospects |= keys
            info = {"name": f"{prospect.first_name or ''} {prospect.last_name or ''}".strip(), "title": prospect.title, "phone": prospect.phone, "email": prospect.email, "linkedin": prospect.linkedin_url}
            for key in keys:
                d.prospect_info[key] = info
            d.prospects_by_name.setdefault((str(prospect.company_id), norm(info["name"])), []).append(info)
        shut = set(await closed_stages(session))
        for deal in (await session.execute(select(D.id, D.name, D.company_id, D.workspace, D.stage, D.value, D.assigned_to_id).where(D.deleted_at.is_(None)).execution_options(**_ALL))).all():
            if deal.workspace == workspace.PARTNER:
                d.partner_deals.add((deal.company_id, deal.name.strip().lower()))
                d.deal_info[(deal.company_id, deal.name.strip().lower())] = {"stage": deal.stage, "value": deal.value, "owner": deal.assigned_to_id, "name": deal.name}
                if deal.stage not in shut:  # one deal per account counts open deals only: a Lost or Dormant one is history
                    d.deals_by_company.setdefault(deal.company_id, []).append(deal.name)
            else:
                d.sales_deals.setdefault(deal.name.strip().lower(), []).append(deal.id)
                d.sales_by_domain.setdefault(str(deal.company_id), []).append(deal.id)
        for sheet_key, field_name in _TAG_FIELDS.items():
            d.tags[sheet_key] = {norm(v) for option in await picklists.options(session, ENTITY, field_name) for v in (option.value, option.label)}
        return d


def _person(d: Directory, name: str, tally: Tally, row: parse.Row, what: str) -> UserRecord | None:
    user = d.people.get(norm(name)) if name else None
    if name and user is None:
        tally.error(row, f"{what} {name} isn't a person in the CRM.")
    elif user is not None and user.id not in d.team:
        tally.error(row, f"{user.name} doesn't work in Partnerships, so can't be the {what.lower()}.")
        return None
    return user


def _owners(d: Directory, row: parse.Row, tally: Tally) -> tuple[UserRecord | None, UserRecord | None]:
    owner, sdr = _person(d, row.get("owner"), tally, row, "Owner"), _person(d, row.get("sdr"), tally, row, "SDR")
    if owner is not None and owner.role == "sdr":
        tally.error(row, f"{owner.name} is an SDR, and an SDR can't be the owner.")
    return owner, sdr


def _need(row: parse.Row, tab_name: str, tally: Tally) -> bool:
    tab = next(t for t in TABS if t.name == tab_name)
    missing = [c.label for c in tab.columns if c.required and not row.get(c.key)]
    if missing:
        tally.error(row, f"Missing {', '.join(missing)}.")
    return not missing


def _compare(row: parse.Row, existing: dict[str, object], keys: tuple[tuple[str, str], ...]) -> tuple[list[str], list[str]]:
    """The fields the sheet would fill (empty on the existing record) and the ones where it differs and the existing value stays."""
    fills, keeps = [], []
    for key, label in keys:
        theirs = row.many(key) if key in ("partner_types", "platforms") else ([row.get(key)] if row.get(key) else [])
        have = existing.get(key)
        have = [str(x) for x in have] if isinstance(have, list) else ([str(have)] if have not in (None, "") else [])
        if theirs and not have:
            fills.append(f"{label}: {'; '.join(theirs)}")
        elif theirs and {norm(x) for x in theirs} - {norm(x) for x in have}:
            keeps.append(f"{label}: stays {'; '.join(have)} (sheet: {'; '.join(theirs)})")
    return fills, keeps


def canonical(sheets: dict[str, parse.Sheet]) -> None:
    """The sheet's tag words in the CRM's own (GSI (global SI) is GSI, M3 SI Partner Suite is M3), on every tab that has them."""
    for sheet in sheets.values():
        for row in sheet.rows:
            for key, aliases in TAG_ALIASES.items():
                if not row.get(key):
                    continue
                parts = [aliases.get(norm(part), part) for part in row.many(key)] if key != "motion" else [aliases.get(norm(row.get(key)), row.get(key))]
                row.values[key] = "; ".join(dict.fromkeys(parts))


def run(sheets: dict[str, parse.Sheet], d: Directory) -> PartnerImportDryRun:
    canonical(sheets)
    partners, contacts, deals, activities, sourced = (Tally(t.name, sheets[t.name]) for t in TABS)
    sheet_owner: dict[str, uuid.UUID | None] = {}
    new_tags: dict[str, set[str]] = {key: set() for key in _TAG_FIELDS}
    merges: list[MergeLine] = []
    seen: dict[str, parse.Row] = {}
    pkeys = (("partner_types", "Partner types"), ("platforms", "Platforms"), ("tier", "Tier"), ("motion", "Motion"), ("source", "Source"))
    for row in partners.sheet.rows:
        if not _need(row, "Partners", partners):
            continue
        domain = normalize_domain(row.get("domain"))
        if domain in seen:
            first = seen[domain]
            fills = [f"{k}: {row.get(k)}" for k in row.values if row.get(k) and not first.get(k)]
            differs = [f"{k}: stays {first.get(k)} (this row: {row.get(k)})" for k in row.values if row.get(k) and first.get(k) and norm(row.get(k)) != norm(first.get(k))]
            for k in row.values:
                if not first.get(k):
                    first.values[k] = row.get(k)
            unsure = "The two rows name different owners. Which one is right?" if norm(row.get("owner")) != norm(first.get("owner")) else ""
            merges.append(MergeLine(tab="Partners", row=row.number, what=row.get("name"), into=f"Partners row {first.number}", basis="same domain", fills=fills, keeps=differs, unsure=unsure))
            continue
        seen[domain] = row
        owner, _sdr = _owners(d, row, partners)
        sheet_owner[domain] = owner.id if owner else None
        for key in _TAG_FIELDS:
            values = row.many(key) if key in ("partner_types", "platforms") else ([row.get(key)] if row.get(key) else [])
            new_tags[key] |= {v for v in values if norm(v) not in d.tags[key]}
        if domain in d.partners:
            partners.update += 1
            info = d.partner_info.get(domain, {})
            fills, keeps = _compare(row, info, pkeys)
            unsure = []
            for key, label in (("owner", "owner"), ("sdr", "SDR")):
                theirs = d.people.get(norm(row.get(key))) if row.get(key) else None
                if theirs is not None and info.get(key) is None:
                    fills.append(f"{label}: {theirs.name}")
                elif theirs is not None and info.get(key) != theirs.id:
                    keeps.append(f"{label}: stays {d.user_names.get(info.get(key), '?')} (sheet: {theirs.name})")
                    unsure.append(f"The {label} in the sheet differs from the CRM. The CRM's stays; confirm that's right.")
            if norm(d.company_names.get(domain, "")) != norm(row.get("name")):
                keeps.append(f"Name: stays {d.company_names.get(domain, '')} (sheet: {row.get('name')})")
            merges.append(MergeLine(tab="Partners", row=row.number, what=f"{row.get('name')} ({domain})", into=f"Partnerships record {d.company_names.get(domain, domain)}", basis="same domain", fills=fills, keeps=keeps, unsure=" ".join(unsure)))
        else:
            partners.create += 1
            if domain in d.companies:
                merges.append(MergeLine(tab="Partners", row=row.number, what=f"{row.get('name')} ({domain})", into=f"Sales account {d.company_names.get(domain, domain)}", basis="same domain", fills=["A Partnerships view of the same account, with its own owners"], keeps=["The Sales fields, deals and history are not touched"], unsure="This company is already a Sales account. Is it also a partner (one account, two views), as the sheet says?"))
            else:
                near = [n for dom, n in d.company_names.items() if dom != domain and norm(n) == norm(row.get("name"))]
                if near:
                    merges.append(MergeLine(tab="Partners", row=row.number, what=f"{row.get('name')} ({domain})", into="Existing account with the same name, another domain", basis="same name", unsure="Same name as an existing account with a different domain. A new partner, or the same company?"))
    known = set(seen) | set(d.partners)

    def partner_owner(domain: str) -> uuid.UUID | None:
        return sheet_owner[domain] if domain in sheet_owner else (d.partners.get(domain) or (None, None))[1]

    keys: set[str] = set()
    for row in contacts.sheet.rows:
        if not _need(row, "Contacts", contacts):
            continue
        domain = normalize_domain(row.get("domain"))
        if domain not in known:
            contacts.error(row, f"{domain} isn't in the Partners tab or already a partner.")
            continue
        found = [k for k in (f"l:{_linkedin(row.get('linkedin_url'))}" if row.get("linkedin_url") else "", f"e:{row.get('email').lower()}" if row.get("email") else "") if k]
        who = f"{row.get('first_name')} {row.get('last_name')}".strip()
        if any(k in keys for k in found):
            merges.append(MergeLine(tab="Contacts", row=row.number, what=f"{who} ({domain})", into="an earlier Contacts row", basis="same email or LinkedIn", keeps=["The earlier row's values"]))
            continue
        keys |= set(found)
        company = str(d.companies.get(domain))
        by_name = d.prospects_by_name.get((company, norm(who)), [])
        existing = next((d.prospect_info[k] for k in found if k in d.prospects), None) or (by_name[0] if by_name else None)
        if existing is not None:
            contacts.update += 1
            fills = [f"{label}: {row.get(key)}" for key, label in (("title", "Title"), ("phone", "Phone"), ("email", "Email"), ("linkedin_url", "LinkedIn")) if row.get(key) and not existing.get({"linkedin_url": "linkedin"}.get(key, key))]
            keeps = [f"{label}: stays {existing.get(k2)} (sheet: {row.get(key)})" for key, k2, label in (("title", "title", "Title"), ("phone", "phone", "Phone")) if row.get(key) and existing.get(k2) and norm(row.get(key)) != norm(existing.get(k2))]
            same_person = any(k in d.prospects for k in found)
            unsure = "" if same_person else ("Same name at this partner but no matching email or LinkedIn. Same person?" if row.get("email") and existing.get("email") and row.get("email").lower() != existing["email"].lower() else "")
            merges.append(MergeLine(tab="Contacts", row=row.number, what=f"{who} ({domain})", into=f"Existing contact {existing.get('name')}", basis="email or LinkedIn" if same_person else "same name at the partner", fills=fills, keeps=keeps, unsure=unsure))
        else:
            contacts.create += 1
            if not found:
                merges.append(MergeLine(tab="Contacts", row=row.number, what=f"{who} ({domain})", into="(new contact)", basis="no email or LinkedIn", unsure="Imported without an email or LinkedIn. A re-import matches them by name at the partner only."))
    deal_keys: set[tuple[str, str]] = set()
    deal_names: dict[str, list[str]] = {}
    for row in deals.sheet.rows:
        if not _need(row, "Deals", deals):
            continue
        domain, name = normalize_domain(row.get("domain")), row.get("deal_name")
        problems = len(deals.issues)
        if domain not in known:
            deals.error(row, f"{domain} isn't in the Partners tab or already a partner.")
        if norm(row.get("stage")) not in d.stages and norm(row.get("stage")).removeprefix("p ") not in d.stages:
            deals.error(row, f"{row.get('stage')} isn't a partner stage.")
        owner, _sdr = _owners(d, row, deals)
        expected = partner_owner(domain) if domain in known else None
        if owner is not None and expected is not None and owner.id != expected:
            deals.error(row, "The deal's owner and the partner's owner must be the same person.")
        if row.get("value") and not _number(row.get("value")):
            deals.error(row, f"The value {row.get('value')} isn't a number.")
        for key in ("close_date", "next_step_due"):
            if row.get(key) and not _day(row.get(key)):
                deals.error(row, f"{row.get(key)} isn't a date for {key.replace('_', ' ')}.")
        if (domain, name.lower()) in deal_keys:
            merges.append(MergeLine(tab="Deals", row=row.number, what=f"{name} ({domain})", into="an earlier Deals row", basis="same partner and deal name", keeps=["The earlier row's values"], unsure="Two rows, one deal name. Same deal?"))
            continue
        deal_keys.add((domain, name.lower()))
        deal_names.setdefault(domain, []).append(name)
        if len(deals.issues) == problems:
            company = d.companies.get(domain)
            if (company, name.lower()) in d.partner_deals:
                deals.update += 1
                info = d.deal_info.get((company, name.lower()), {})
                owner = d.people.get(norm(row.get("owner")))
                fills = [f"Value: {row.get('value')}"] if row.get("value") and not info.get("value") else []
                keeps = [f"Stage: stays {info.get('stage')} (sheet: {row.get('stage')})"] if info.get("stage") and norm(info["stage"]) != norm(row.get("stage")) and norm(info["stage"]).removeprefix("p ") != norm(row.get("stage")) else []
                if owner is not None and info.get("owner") and info["owner"] != owner.id:
                    keeps.append(f"Owner: stays {d.user_names.get(info['owner'], '?')} (sheet: {owner.name})")
                merges.append(MergeLine(tab="Deals", row=row.number, what=f"{name} ({domain})", into=f"Existing deal {info.get('name', name)}", basis="same partner and deal name", fills=fills, keeps=keeps, unsure="The stage in the sheet differs from the CRM; the CRM's stays (the rep's decision)." if keeps and keeps[0].startswith("Stage") else ""))
            else:
                deals.create += 1
                others = [n for n in d.deals_by_company.get(company, [])] if company else []
                earlier = [n for n in deal_names.get(domain, []) if n != name]
                if others or earlier:
                    merges.append(MergeLine(tab="Deals", row=row.number, what=f"{name} ({domain})", into="a deal already on this partner: " + "; ".join([*others, *earlier][:3]), basis="one deal per account (partner deals only: a Sales deal doesn't count)", unsure="This partner already has an open deal, or the sheet has another for it. One deal per account: add to it, or keep it as a separate deal (a different piece of work). Decide before the real import."))
    deal_domain = {name.lower(): dom for dom, name in deal_keys}
    for row in activities.sheet.rows:
        if not _need(row, "Activities", activities):
            continue
        name = row.get("deal_name")
        # The "Deal name or partner domain" column: a deal in the Deals tab gives its partner; otherwise the cell is read as the partner's domain.
        domain = normalize_domain(row.get("domain")) if row.get("domain") else deal_domain.get(name.lower()) or normalize_domain(name)
        if not row.get("domain") and name.lower() not in deal_domain:
            name = ""
        if not (row.get("domain") or row.get("deal_name")):
            activities.error(row, "Needs a deal name or a partner domain.")
            continue
        if domain not in known:
            activities.error(row, f"{domain} isn't in the Partners tab or already a partner.")
        elif name and (domain, name.lower()) not in deal_keys and (d.companies.get(domain), name.lower()) not in d.partner_deals:
            activities.error(row, f"No deal called {name} for {domain}, in the Deals tab or already in Partnerships.")
        if not _day(row.get("date")):
            activities.error(row, f"{row.get('date')} isn't a date.")
        if _ACTIVITY_TYPE.get(row.get("type").lower(), row.get("type").lower()) not in ACTIVITY_TYPES:
            activities.error(row, f"{row.get('type')} isn't an activity type ({', '.join(ACTIVITY_TYPES)}).")
        if row.get("commitment_due") and not _day(row.get("commitment_due")):
            activities.error(row, f"{row.get('commitment_due')} isn't a date for the commitment.")
        activities.create += 1
    for row in sourced.sheet.rows:
        if not _need(row, "Partner-sourced sales deals", sourced):
            continue
        partner = normalize_domain(row.get("partner_domain"))
        if partner not in known:
            sourced.error(row, f"{partner} isn't in the Partners tab or already a partner.")
        if row.get("role").lower() not in ROLES:
            sourced.error(row, f"{row.get('role')} isn't a partner role ({', '.join(ROLES)}).")
        if not row.get("sales_deal") and not row.get("sales_domain"):
            sourced.error(row, "Needs the sales deal's name or its account's domain.")
            continue
        by_name = d.sales_deals.get(row.get("sales_deal").lower(), []) if row.get("sales_deal") else []
        by_domain = d.sales_by_domain.get(str(d.companies.get(normalize_domain(row.get("sales_domain")))), []) if row.get("sales_domain") else []
        matches = by_name or by_domain
        if not matches:
            sourced.issues.append(RowIssue(row=row.number, kind="unmatched", message="No sales deal matches. It is listed here and never created as a sales deal."))
        elif len(matches) > 1:
            sourced.error(row, f"{len(matches)} sales deals match. Give the exact deal name.")
        else:
            sourced.update += 1
    tabs = [t.result() for t in (partners, contacts, deals, activities, sourced)]
    errors = sum(1 for t in tabs for i in t.issues if i.kind == "error")
    return PartnerImportDryRun(
        ready=errors == 0 and any(t.rows for t in tabs), tabs=tabs, new_tags={k: sorted(v) for k, v in new_tags.items() if v}, errors=errors,
        unmatched=sum(1 for t in tabs for i in t.issues if i.kind == "unmatched"), merges=merges,
    )


async def dry_run(session: AsyncSession, content: bytes) -> PartnerImportDryRun:
    return run(parse.read(content), await Directory.load(session))
