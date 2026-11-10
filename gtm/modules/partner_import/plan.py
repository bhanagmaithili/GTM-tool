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
from gtm.modules.deals import partner_stages
from gtm.modules.deals.models import DealRecord as D
from gtm.modules.partner_import import parse
from gtm.modules.partner_import.schemas import PartnerImportDryRun, RowIssue, TabDryRun
from gtm.modules.partner_import.template import ACTIVITY_TYPES, ROLES, TABS, norm
from gtm.modules.prospecting.sources import normalize_domain
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.platform import picklists, workspace
from gtm.platform.identity import UserRecord

_TAG_FIELDS = {"partner_types": "partner_type", "platforms": "platforms", "tier": "tier", "motion": "motion", "source": "source"}
_ALL = workspace.ALL_WORKSPACES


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

    @classmethod
    async def load(cls, session: AsyncSession) -> Directory:
        d = cls()
        for user in (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)))).all():
            d.people[norm(user.name)] = d.people[norm(user.email)] = user
        d.team = await workspace.partnerships_team(session)
        saved, _ = await partner_stages.stored(session)
        for row in saved if isinstance(saved, list) and saved else partner_stages.DEFAULT_STAGES:
            d.stages[norm(row["id"])] = d.stages[norm(row["id"]).removeprefix("p ")] = d.stages[norm(row["label"])] = str(row["id"])
        for company in (await session.execute(select(A.id, A.domain))).all():
            d.companies[normalize_domain(company.domain)] = company.id
        for row in (await session.execute(select(A.domain, W.company_id, W.ae_id).join(W, W.company_id == A.id).where(W.workspace == workspace.PARTNER))).all():
            d.partners[normalize_domain(row.domain)] = (row.company_id, row.ae_id)
        for prospect in (await session.execute(select(P.email, P.linkedin_url))).all():
            d.prospects |= {key for key in (f"e:{(prospect.email or '').strip().lower()}", f"l:{_linkedin(prospect.linkedin_url or '')}") if key[2:]}
        for deal in (await session.execute(select(D.id, D.name, D.company_id, D.workspace).where(D.deleted_at.is_(None)).execution_options(**_ALL))).all():
            if deal.workspace == workspace.PARTNER:
                d.partner_deals.add((deal.company_id, deal.name.strip().lower()))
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
    if owner is not None and sdr is not None and owner.id == sdr.id:
        tally.error(row, f"{owner.name} is both the owner and the SDR. Pick someone else for one of them.")
    return owner, sdr


def _need(row: parse.Row, tab_name: str, tally: Tally) -> bool:
    tab = next(t for t in TABS if t.name == tab_name)
    missing = [c.label for c in tab.columns if c.required and not row.get(c.key)]
    if missing:
        tally.error(row, f"Missing {', '.join(missing)}.")
    return not missing


def run(sheets: dict[str, parse.Sheet], d: Directory) -> PartnerImportDryRun:
    partners, contacts, deals, activities, sourced = (Tally(t.name, sheets[t.name]) for t in TABS)
    sheet_owner: dict[str, uuid.UUID | None] = {}
    new_tags: dict[str, set[str]] = {key: set() for key in _TAG_FIELDS}
    seen: set[str] = set()
    for row in partners.sheet.rows:
        if not _need(row, "Partners", partners):
            continue
        domain = normalize_domain(row.get("domain"))
        if domain in seen:
            partners.error(row, f"{domain} is in the Partners tab twice.")
            continue
        seen.add(domain)
        owner, _sdr = _owners(d, row, partners)
        sheet_owner[domain] = owner.id if owner else None
        for key in _TAG_FIELDS:
            values = row.many(key) if key in ("partner_types", "platforms") else ([row.get(key)] if row.get(key) else [])
            new_tags[key] |= {v for v in values if norm(v) not in d.tags[key]}
        if domain in d.partners:
            partners.update += 1
        else:
            partners.create += 1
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
        if any(k in keys for k in found):
            contacts.error(row, "This person is in the Contacts tab twice (same LinkedIn address or email).")
            continue
        keys |= set(found)
        if not found:
            contacts.error(row, "Needs a LinkedIn URL or an email, so a re-import finds them again.")
        elif any(k in d.prospects for k in found):
            contacts.update += 1
        else:
            contacts.create += 1
    deal_keys: set[tuple[str, str]] = set()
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
            deals.error(row, f"{name} is in the Deals tab twice for {domain}.")
        deal_keys.add((domain, name.lower()))
        if len(deals.issues) == problems:
            if (d.companies.get(domain), name.lower()) in d.partner_deals:
                deals.update += 1
            else:
                deals.create += 1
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
        if row.get("type").lower() not in ACTIVITY_TYPES:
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
        unmatched=sum(1 for t in tabs for i in t.issues if i.kind == "unmatched"),
    )


async def dry_run(session: AsyncSession, content: bytes) -> PartnerImportDryRun:
    return run(parse.read(content), await Directory.load(session))
