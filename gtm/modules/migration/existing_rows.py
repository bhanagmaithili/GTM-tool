"""One row of the existing-data folder (spec 31.16): its company, its contact and its deal. Blanks are filled, and nothing anyone has written is overwritten."""
from __future__ import annotations

import hashlib
import re
import uuid
from difflib import SequenceMatcher
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.migration import journal, sheet_import, sheets
from gtm.modules.migration.matching import email_key, slug_of
from gtm.modules.migration.records import Companies, Company
from gtm.modules.migration.records import name_key as company_key
from gtm.modules.sourcing.names import root_domain

SOURCE = "existing_import"
# Marks a held row as having come through the folder, so it goes back in the same way.
ORIGIN = "folder"
_OWNER_ROLES = frozenset({"ae", "sales_head", "admin", "superadmin"})
_DEALS = text("SELECT id, company_id, name, stage, value, close_date_est, next_step, assigned_to_id FROM deals WHERE company_id IS NOT NULL AND deleted_at IS NULL")
_USERS = text("SELECT id, name, email, role FROM users WHERE is_active")


@dataclass
class Tally(sheet_import.Tally):
    companies_created: int = 0
    companies_filled: int = 0
    deals_created: int = 0
    deals_filled: int = 0
    deals_linked: int = 0
    deal_stage_differs: int = 0
    deals_held: int = 0
    accounts_only: int = 0
    rows_failed: int = 0
    moved_flagged: int = 0


@dataclass
class Book:
    """What the whole import needs at hand, so each row doesn't read it again."""

    stages: dict[str, str]
    owners: dict[str, Any]
    deals: dict[uuid.UUID, list[dict[str, Any]]] = field(default_factory=dict)
    sourcing_batch_id: str | None = None
    # Which reps' sheets each account turned up in, for the overlap list.
    touched: dict[str, dict[str, Any]] = field(default_factory=dict)


def _plain(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


async def load_book(session: AsyncSession) -> Book:
    pipeline = await pipeline_settings.load(session)
    stages = {}
    for stage in pipeline.stages:
        stages[_plain(stage.id)] = stage.id
        stages[_plain(stage.label)] = stage.id
    owners = {}
    for user in (await session.execute(_USERS)).all():
        for key in (_plain(user.email), _plain(user.name)):
            if key:
                owners.setdefault(key, user)
    book = Book(stages=stages, owners=owners)
    for row in (await session.execute(_DEALS)).mappings().all():
        book.deals.setdefault(row["company_id"], []).append(dict(row))
    return book


def _money(value: str) -> Decimal | None:
    cleaned = re.sub(r"[^0-9.]", "", value)
    try:
        return Decimal(cleaned) if cleaned else None
    except InvalidOperation:
        return None


def _count(value: str) -> int | None:
    found = re.search(r"\d[\d,]*", value)
    return int(found.group(0).replace(",", "")) if found else None


def _when(value: str) -> date | None:
    found = sheets.when(value[:10] if re.match(r"\d{4}-\d{2}-\d{2}", value) else value)
    return found.date() if found else None


def _owner_of(user: Any) -> dict[str, str]:
    if user is None:
        return {}
    if user.role == "sdr":
        return {"sdr_id": str(user.id)}
    return {"assigned_to_id": str(user.id)} if user.role in _OWNER_ROLES else {}


def _owner_columns(row: sheet_import.Row, book: Book) -> dict[str, str]:
    """Who the row says owns this, for a company that has nobody yet. The CRM's own owner always stays."""
    return _owner_of(book.owners.get(_plain(row.owner)))


def _company_fields(row: sheet_import.Row) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    if row.company_industry:
        fields["industry"] = row.company_industry
    if row.company_employees and _count(row.company_employees) is not None:
        fields["employee_count"] = _count(row.company_employees)
    if row.company_hq:
        fields["headquarters"] = row.company_hq
    return fields


def _email_domain(row: sheet_import.Row) -> str | None:
    address = email_key(row.email)
    return root_domain(address.split("@", 1)[1]) if address else None


def names_agree(name: str | None, domain: str) -> bool:
    """Whether a domain looks like a company's: Powershool and powerschool.com do, Blackline and medallia.com don't."""
    label = re.sub(r"[^a-z0-9]", "", domain.split(".")[0].lower())
    plain = re.sub(r"[^a-z0-9]", "", company_key(name))
    if not label or not plain:
        return False
    return label in plain or plain in label or SequenceMatcher(None, plain, label).ratio() >= 0.7


def _domain_of(row: sheet_import.Row) -> str | None:
    """The row's domain column if it looks like the company the row names, or its work email's if that does. A website that names some other company isn't one to make a company from (PTC and chief.com)."""
    named = root_domain(row.domain)
    if named and (not row.company or names_agree(row.company, named)):
        return named
    domain = _email_domain(row)
    return domain if domain and row.company and names_agree(row.company, domain) else None


def _looks_moved(companies: Companies, company: Company, row: sheet_import.Row) -> str | None:
    """An email at another company may mean they've moved. That's for a person to say, so the row waits (handoff log, 2026-10-31)."""
    domain = _email_domain(row)
    if not domain or domain == root_domain(company.domain):
        return None
    holder = companies.by_domain.get(domain)
    if holder is not None and holder.id == company.id:
        return None
    if holder is None and names_agree(company.name, domain):
        return None
    return f"Their email is at {domain}, and the sheet has them at {company.name}. They may have moved."


def fill_down(sheet: sheet_import.Sheet, row: sheet_import.Row, previous: sheet_import.Row | None, *, has_company_column: bool = True) -> None:
    """A company column with merged cells only has the name on its first row. A blank takes the row above's, unless the row's own email names a company we know. With no company column at all, their own work email says where they belong."""
    if row.company or row.domain or not _names_someone(row):
        return
    domain = _email_domain(row)
    if domain and not has_company_column:
        row.domain = domain
        return
    if previous is None or (domain and domain in sheet.companies.by_domain):
        return
    row.company, row.domain, row.company_page = previous.company, previous.domain, previous.company_page


async def _sourcing_batch(sheet: sheet_import.Sheet, book: Book) -> str:
    """Every company belongs to a sourcing batch, and the database insists (migration 059). Undoing the import takes this one back too."""
    if book.sourcing_batch_id is None:
        now = sheet.now.isoformat()
        values = {"id": str(uuid.uuid4()), "filename": "Existing data folder", "status": "completed", "total_rows": 0, "processed_rows": 0, "created_companies": 0, "skipped_rows": 0, "failed_rows": 0, "meta": {"source": SOURCE}, "created_by_name": "Existing data import", "created_at": now, "updated_at": now}
        await journal.insert_row(sheet.session, sheet.batch, "sourcing_batches", values, now=sheet.now)
        book.sourcing_batch_id = values["id"]
    return book.sourcing_batch_id


async def _settle_placeholder(sheet: sheet_import.Sheet, companies: Companies, company: Company, row: sheet_import.Row) -> None:
    """A company an account list named with no domain gets its real one as soon as a row shows it, so M8 needn't spend on finding it."""
    domain = _domain_of(row)
    if not (company.domain or "").endswith(UNRESOLVED_DOMAIN_SUFFIX) or not domain or domain in companies.by_domain:
        return
    await journal.update_row(sheet.session, sheet.batch, "companies", {"id": str(company.id)}, {"domain": domain, "migration_batch_id": str(sheet.batch.id), "updated_at": sheet.now.isoformat()}, sheet.now)
    company.domain = domain
    companies.by_domain[domain] = company


def touch(sheet: sheet_import.Sheet, book: Book, company: Company) -> None:
    """Which reps' sheets an account turned up in, for the overlap list."""
    if sheet.rep_id:
        seen = book.touched.setdefault(str(company.id), {"company": company.name, "owner_id": str(company.assigned_to_id or company.sdr_id or ""), "reps": []})
        if sheet.rep_name not in seen["reps"]:
            seen["reps"].append(sheet.rep_name)


async def new_company(sheet: sheet_import.Sheet, book: Book, row: sheet_import.Row, companies: Companies, *, domain: str | None = None) -> Company | None:
    """Only with a domain to know it by, or one the caller gives it. A name alone waits for Annie, as two companies can share one and none may share a domain."""
    domain = domain or _domain_of(row)
    name = (row.company or "").strip() or (domain.split(".")[0].title() if domain else "")
    if not domain or not name:
        return None
    existing = companies.by_domain.get(domain)
    if existing is not None:
        return existing
    # A tab kept for tracking doesn't make anything prospectable, and with no owner a new company isn't. A rep's own sheet makes it theirs unless it says otherwise.
    owners = {} if sheet.role == "tracking" else _owner_columns(row, book) or (_owner_of(book.owners.get(_plain(sheet.rep_name))) if sheet.rep_id else {})
    values = {
        "id": str(uuid.uuid4()), "name": name, "domain": domain, "sourcing_batch_id": await _sourcing_batch(sheet, book), "created_by_name": "Existing data import", "events": [], "use_case": [], "migration_batch_id": str(sheet.batch.id), "enrichment_sources": {SOURCE: sheet.detail}, "created_at": sheet.now.isoformat(), "updated_at": sheet.now.isoformat(),
        **_company_fields(row), **owners,
    }  # fmt: skip
    await journal.insert_row(sheet.session, sheet.batch, "companies", values, now=sheet.now)
    owner = book.owners.get(_plain(row.owner)) or book.owners.get(_plain(sheet.rep_name))
    company = Company(id=uuid.UUID(values["id"]), name=name, domain=domain, assigned_to_id=uuid.UUID(owners["assigned_to_id"]) if "assigned_to_id" in owners else None, sdr_id=uuid.UUID(owners["sdr_id"]) if "sdr_id" in owners else None, ae_email=owner.email if owner and "assigned_to_id" in owners else None, sdr_name=owner.name if owner and "sdr_id" in owners else None)
    companies.add(company, domain)
    sheet.tally.companies_created += 1
    return company


async def fill_company(sheet: sheet_import.Sheet, book: Book, row: sheet_import.Row, company: Company) -> None:
    wanted = {**_company_fields(row), **_owner_columns(row, book)}
    if not wanted:
        return
    current = await journal.read_row(sheet.session, "companies", {"id": str(company.id)})
    changes = {name: value for name, value in wanted.items() if current is not None and current.get(name) in (None, "")}
    if not changes:
        return
    await journal.update_row(sheet.session, sheet.batch, "companies", {"id": str(company.id)}, {**changes, "migration_batch_id": str(sheet.batch.id), "updated_at": sheet.now.isoformat()}, sheet.now)
    company.assigned_to_id = uuid.UUID(changes["assigned_to_id"]) if "assigned_to_id" in changes else company.assigned_to_id
    company.sdr_id = uuid.UUID(changes["sdr_id"]) if "sdr_id" in changes else company.sdr_id
    sheet.tally.companies_filled += 1


def _deal_for(book: Book, row: sheet_import.Row, company: Company) -> dict[str, Any] | None:
    live = book.deals.get(company.id, [])
    if row.deal_name:
        wanted = _plain(row.deal_name)
        return next((deal for deal in live if _plain(deal["name"]) == wanted), None)
    return live[0] if len(live) == 1 else None


async def _create_deal(sheet: sheet_import.Sheet, book: Book, row: sheet_import.Row, company: Company, stage: str) -> dict[str, Any]:
    deal_id = uuid.uuid4()
    now = sheet.now.isoformat()
    key = hashlib.sha256(f"{company.id}|{_plain(row.deal_name)}|{stage}".encode()).hexdigest()
    amount = _money(row.deal_amount)
    close = _when(row.deal_close_date) if row.deal_close_date else None
    values = {
        "id": str(deal_id), "company_id": str(company.id), "name": (row.deal_name or f"{company.name} - Beacon").strip(), "pipeline_type": "deal", "stage": stage, "assigned_to_id": str(company.assigned_to_id) if company.assigned_to_id else None,
        "sdr_id": str(company.sdr_id) if company.sdr_id else None, "stage_entered_at": now, "days_in_stage": 0, "source": SOURCE, "external_source": SOURCE, "external_source_id": key, "email_cc_alias": f"deal-{deal_id.hex[:12]}", "tags": [], "use_case": [],
        "value": str(amount) if amount is not None else None, "close_date_est": close.isoformat() if close else None, "next_step": row.deal_next_step or None, "created_at": now, "updated_at": now,
    }  # fmt: skip
    await journal.insert_row(sheet.session, sheet.batch, "deals", values, now=sheet.now)
    await journal.insert_row(sheet.session, sheet.batch, "deal_stage_history", {"id": str(uuid.uuid4()), "deal_id": str(deal_id), "from_stage": None, "to_stage": stage, "changed_at": now, "reason": f"Imported from {sheet.detail}", "source": SOURCE}, now=sheet.now)
    sheet.tally.deals_created += 1
    found = {"id": deal_id, "company_id": company.id, "name": values["name"], "stage": stage, "value": amount, "close_date_est": close, "next_step": row.deal_next_step or None}
    book.deals.setdefault(company.id, []).append(found)
    return found


async def _fill_deal(sheet: sheet_import.Sheet, row: sheet_import.Row, deal: dict[str, Any], stage: str | None) -> None:
    """A deal already here keeps its stage. A rep or an agent put it there, and a sheet doesn't overrule that."""
    if stage and stage != deal["stage"]:
        sheet.tally.deal_stage_differs += 1
    changes: dict[str, Any] = {}
    amount = _money(row.deal_amount)
    if deal.get("value") is None and amount is not None:
        changes["value"] = str(amount)
    close = _when(row.deal_close_date) if row.deal_close_date else None
    if deal.get("close_date_est") is None and close is not None:
        changes["close_date_est"] = close.isoformat()
    if not deal.get("next_step") and row.deal_next_step:
        changes["next_step"] = row.deal_next_step
    if changes:
        await journal.update_row(sheet.session, sheet.batch, "deals", {"id": str(deal["id"])}, {**changes, "updated_at": sheet.now.isoformat()}, sheet.now)
        deal.update(value=amount if "value" in changes else deal.get("value"), close_date_est=close if "close_date_est" in changes else deal.get("close_date_est"), next_step=changes.get("next_step") or deal.get("next_step"))
        sheet.tally.deals_filled += 1


async def _link(sheet: sheet_import.Sheet, deal: dict[str, Any], contact_id: uuid.UUID) -> None:
    key = {"deal_id": str(deal["id"]), "contact_id": str(contact_id)}
    if await journal.read_row(sheet.session, "deal_contacts", key) is None:
        await journal.insert_row(sheet.session, sheet.batch, "deal_contacts", key, pk=("deal_id", "contact_id"), now=sheet.now)
        sheet.tally.deals_linked += 1


async def _take_deal(sheet: sheet_import.Sheet, book: Book, row: sheet_import.Row, company: Company, person_id: uuid.UUID | None, row_number: int | None) -> None:
    stage = book.stages.get(_plain(row.deal_stage)) if row.deal_stage else None
    if not row.deal_name and not stage:
        return
    deal = _deal_for(book, row, company)
    if deal is None and stage is None:
        # It names a deal, in a stage the pipeline doesn't have. Someone has to say which.
        sheet_import.hold(sheet, row, f'"{row.deal_stage or "No stage"}" isn\'t a stage in the pipeline, so its deal wasn\'t added', row_number)
        sheet.tally.deals_held += 1
        return
    if deal is None:
        if not row.deal_name and book.deals.get(company.id):
            # It has several, and the row doesn't say which.
            return
        deal = await _create_deal(sheet, book, row, company, stage)
    else:
        await _fill_deal(sheet, row, deal, stage)
    if person_id is not None:
        await _link(sheet, deal, person_id)


def _named_alike(companies: Companies, row: sheet_import.Row) -> Company | None:
    """The same company under a slightly different name, unless the row's own address says it's somewhere else."""
    domain = root_domain(row.domain) or _email_domain(row)
    company = companies.similar(row.company or (domain.split(".")[0] if domain else ""))
    address = _email_domain(row)
    if company is not None and address and address != root_domain(company.domain) and not names_agree(company.name, address):
        return None
    return company


def _names_someone(row: sheet_import.Row) -> bool:
    return bool(row.first_name or row.last_name or email_key(row.email) or slug_of(row.linkedin_url))


async def take_row(sheet: sheet_import.Sheet, book: Book, row: sheet_import.Row, row_number: int | None, *, company: Company | None = None) -> None:
    """A status that isn't a pipeline stage is just a status. A row with no person on it is still its company and its deal. ``company`` is someone's choice, which beats the rules."""
    row.origin = ORIGIN
    if row.deal_stage and not row.deal_name and _plain(row.deal_stage) not in book.stages:
        row.status, row.deal_stage = row.status or row.deal_stage, ""
    companies = sheet.companies
    chosen = company is not None
    if company is None:
        company, reason = companies.match(domain=row.domain, page=row.company_page, name=row.company)
        if company is None:
            # Names get misspelt and addresses don't: a work email at a company we know says where they are, whatever the sheet calls it.
            company = companies.by_domain.get(_email_domain(row) or "")
        if company is None:
            company = _named_alike(companies, row)
            chosen = company is not None
        if company is None and (row.domain or row.company):
            company = await new_company(sheet, book, row, companies)
        if company is None and row.company and _email_domain(row):
            sheet_import.hold(sheet, row, f"Their email is at {_email_domain(row)}, and the sheet has them at {row.company}, which isn't in the CRM. They may have moved.", row_number)
            sheet.tally.rows += 1
            sheet.tally.moved_flagged += 1
            return
        if company is None and row.company and not _domain_of(row) and not _names_someone(row):
            sheet_import.hold(sheet, row, reason or "No company in the CRM matches, and the row has no domain", row_number)
            sheet.tally.rows += 1
            return
    if company is not None:
        await fill_company(sheet, book, row, company)
        await _settle_placeholder(sheet, companies, company, row)
        touch(sheet, book, company)
    if company is not None and not chosen and _names_someone(row):
        moved = _looks_moved(companies, company, row)
        if moved and sheet.index.find(slug=slug_of(row.linkedin_url), email=email_key(row.email)) is None:
            sheet_import.hold(sheet, row, moved, row_number)
            sheet.tally.rows += 1
            sheet.tally.moved_flagged += 1
            return
    person_id = None
    if _names_someone(row):
        person = await sheet_import.take_row(sheet, row, row_number, company=company)
        person_id = person.id if person is not None else None
    else:
        sheet.tally.rows += 1
        sheet.tally.accounts_only += 1 if company is not None else 0
        if company is None:
            sheet_import.hold(sheet, row, "There's no company or person on this row", row_number)
    if company is not None:
        await _take_deal(sheet, book, row, company, person_id, row_number)

