"""What the real rep sheets need before a row can go in (handoff log, 2026-10-31 15:00): accounts written once per block, tabs with no account column, and tabs that are only a list of accounts."""
from __future__ import annotations

import re
from typing import Any

from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.migration import existing_rows, journal, sheet_import
from gtm.modules.migration.existing_rows import ORIGIN, SOURCE, Book
from gtm.modules.migration.records import Companies, Company
from gtm.modules.migration.records import name_key as company_key


def fill_blocks(sheet: sheet_import.Sheet, rows: list[sheet_import.Row], numbers: list[int], *, has_company_column: bool) -> None:
    """A blank company is the row above's, until the next blank line or account. With no company column, someone with no work email of their own belongs with the rest of their block."""
    previous = None
    last = None
    for row, number in zip(rows, numbers, strict=True):
        if last is not None and number != last + 1:
            previous = None
        last = number
        existing_rows.fill_down(sheet, row, previous, has_company_column=has_company_column)
        if row.company or row.domain:
            previous = row
    if has_company_column:
        return
    following = None
    last = None
    for row, number in zip(reversed(rows), reversed(numbers), strict=True):
        if last is not None and number != last - 1:
            following = None
        last = number
        if row.domain:
            following = row
        elif following is not None and (row.first_name or row.last_name):
            row.domain = following.domain


def _like_a_known_domain(companies: Companies, name: str) -> Company | None:
    """Tyler Technologies is tylertech.com. One domain that starts the name is enough to link it, and more than one isn't."""
    plain = re.sub(r"[^a-z0-9]", "", company_key(name))
    if len(plain) < 4:
        return None
    found: dict[Any, Company] = {}
    for domain, company in companies.by_domain.items():
        label = re.sub(r"[^a-z0-9]", "", domain.split(".")[0])
        if len(label) >= 4 and plain.startswith(label):
            found[company.id] = company
    return next(iter(found.values())) if len(found) == 1 else None


def _placeholder(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", company_key(name)).strip("-") + UNRESOLVED_DOMAIN_SUFFIX


async def _note(sheet: sheet_import.Sheet, company: Company, row: sheet_import.Row) -> None:
    """A list's Status and other columns go on the account's log, where its notes are. The same one twice is one note."""
    parts = [*([f"Status: {row.status}"] if row.status else []), *([f"Notes: {row.notes}"] if row.notes else []), *(f"{header}: {value}" for header, value in (row.extra or {}).items())]
    current = await journal.read_row(sheet.session, "companies", {"id": str(company.id)}) if parts else None
    if current is None:
        return
    message = f"Imported from {sheet.source_detail}: {'; '.join(parts)}"
    cache = dict(current.get("enrichment_cache") or {})
    log = list(cache.get("activity_log") or []) if isinstance(cache.get("activity_log"), list) else []
    if any(isinstance(entry, dict) and entry.get("message") == message for entry in log):
        return
    log.append({"action": "note", "message": message, "actor_name": "Existing data import", "actor_email": None, "at": sheet.now.isoformat(), "metadata": {"type": SOURCE}})
    await journal.update_row(sheet.session, sheet.batch, "companies", {"id": str(company.id)}, {"enrichment_cache": {**cache, "activity_log": log}, "migration_batch_id": str(sheet.batch.id), "updated_at": sheet.now.isoformat()}, sheet.now)
    sheet.tally.notes += 1


async def take_account(sheet: sheet_import.Sheet, book: Book, row: sheet_import.Row, row_number: int | None) -> None:
    """A row from a list of accounts: its company, linked or created, and no contact. A name with no domain gets a placeholder for M8 to resolve, owned as the rep's sheet says."""
    row.origin = ORIGIN
    sheet.tally.rows += 1
    companies = sheet.companies
    company, reason = companies.match(domain=row.domain, page=row.company_page, name=row.company)
    if company is None and reason == "More than one company has that name":
        sheet_import.hold(sheet, row, reason, row_number)
        return
    company = company or (companies.similar(row.company) or _like_a_known_domain(companies, row.company) if row.company else None)
    company = company or await existing_rows.new_company(sheet, book, row, companies)
    if company is None and row.company.strip():
        company = await existing_rows.new_company(sheet, book, row, companies, domain=_placeholder(row.company))
    if company is None:
        sheet_import.hold(sheet, row, "There's no company on this row", row_number)
        return
    sheet.tally.accounts_only += 1
    await existing_rows.fill_company(sheet, book, row, company)
    existing_rows.touch(sheet, book, company)
    await _note(sheet, company, row)
