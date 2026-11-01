"""M2 (spec 31.4): rows from a rep's sheet become contacts on companies already in the CRM. A row whose company isn't there waits for Annie. M2b goes through here for its contacts (spec 31.16)."""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration import journal, sheets, titles
from gtm.modules.migration.dedupe import CONFLICTS_KEY
from gtm.modules.migration.matching import Index, Person, email_key, load_people, name_key, slug_of
from gtm.modules.migration.models import MigrationBatchRecord, MigrationUnmatchedRowRecord
from gtm.modules.migration.records import Companies, Company, load_companies, new_contact
from gtm.modules.sourcing.names import root_domain

SOURCE = "rep_sheet"
_COMMIT_EVERY = 200
_u = MigrationUnmatchedRowRecord


@dataclass
class Tally:
    rows: int = 0
    created: int = 0
    matched: int = 0
    filled: int = 0
    unmatched: int = 0
    no_name: int = 0
    notes: int = 0
    conflicts: int = 0
    different_company: int = 0


@dataclass
class Row:
    """A row read through its mapping."""

    first_name: str = ""
    last_name: str = ""
    title: str = ""
    company: str = ""
    domain: str = ""
    company_page: str = ""
    email: str = ""
    phone: str = ""
    mobile: str = ""
    linkedin_url: str = ""
    status: str = ""
    notes: str = ""
    last_contacted: str = ""
    email_status: str = ""
    extra: dict[str, str] | None = None
    phone_2: str = ""
    phone_source: str = ""
    # What only the existing-data folder holds.
    owner: str = ""
    deal_name: str = ""
    deal_stage: str = ""
    deal_amount: str = ""
    deal_close_date: str = ""
    deal_next_step: str = ""
    company_industry: str = ""
    company_employees: str = ""
    company_hq: str = ""
    origin: str = ""


def read_row(headers: list[str], values: list[Any], mapping: dict[str, str | None]) -> Row:
    row = Row(extra={})
    for header, value in zip(headers, values, strict=False):
        text = sheets.cell_text(value)
        if not text:
            continue
        field = mapping.get(header)
        if field == "full_name":
            first, _, last = text.partition(" ")
            row.first_name, row.last_name = row.first_name or first, row.last_name or last.strip()
        elif field == "linkedin_company_url":
            row.company_page = text
        elif field and field != "location" and hasattr(row, field):
            setattr(row, field, text)
            if field == "mobile" and "prospeo" in header.lower():
                row.phone_source = "prospeo"
        else:
            row.extra[header] = text
    address = email_key(row.email)
    if address and address.split("@", 1)[1] in sheets.PERSONAL_MAIL:
        # Kept, but out of the field anything sends to.
        row.extra["personal_email"], row.email = address, ""
    return row


@dataclass
class Sheet:
    session: AsyncSession
    batch: MigrationBatchRecord
    rep_id: uuid.UUID | None
    rep_name: str
    file_name: str
    tab: str
    companies: Companies
    index: Index
    tally: Tally
    now: datetime
    source: str = SOURCE
    # Where it came from, for source_detail. A rep's sheet says whose.
    detail: str | None = None
    # A folder tab's job: plain import, "fill" (prospecting only finds what's missing), "tracking" or "accounts" (companies, no contacts) (spec 31.16, handoff log).
    role: str = "import"

    @property
    def source_detail(self) -> str:
        return self.detail or f"{self.rep_name}/{self.file_name}"


def _person_from(values: dict[str, Any], company: Company) -> Person:
    return Person(id=uuid.UUID(values["id"]), company_id=company.id, first_name=values["first_name"], last_name=values["last_name"], email=values.get("email"), linkedin_url=values.get("linkedin_url"), created_at=None, updated_at=None, domain=company.domain)


def _phone_fields(row: Row, source: str) -> dict[str, Any]:
    """The best number goes in phone, and any others beside it. A mobile beats anything else, and a number's own mark beats its column's name."""
    numbers = []
    for raw, kind in ((row.mobile, "mobile"), (row.phone, "direct"), (row.phone_2, "direct")):
        if raw:
            number, marked = sheets.phone_number(raw)
            numbers.append((number, marked or kind))
    numbers.sort(key=lambda item: item[1] != "mobile")
    if not numbers:
        return {}
    used = row.phone_source or source
    others = [{"number": number, "label": kind} for number, kind in dict(numbers[1:]).items() if number != numbers[0][0]]
    return {"phone": numbers[0][0], "phone_source": used, "phone_type": numbers[0][1], **({"additional_phones": others} if others else {})}


def _email_fields(address: str, row: Row, source: str) -> dict[str, Any]:
    """An email keeps the status its sheet gives it. With none it's a B, which can be sent to (spec 31.4, 31.16)."""
    status, grade = sheets.email_verdict(row.email_status)
    return {"email": address, "email_source": source, "email_grade": grade, **({"email_status": status} if status else {})}


async def _create(sheet: Sheet, row: Row, company: Company) -> Person:
    address = email_key(row.email)
    taken = bool(address and sheet.index.by_email.get(address))
    persona_match, role = titles.read(row.title)
    extra = {**(row.extra or {}), **({"email_on_another_contact": address} if taken else {})}
    values = new_contact(
        company, sheet.batch, sheet.now, first_name=row.first_name, last_name=row.last_name, source=sheet.source, source_detail=sheet.source_detail, title=row.title or None,
        linkedin_url=row.linkedin_url or None, persona_match=persona_match, buying_role=role, prospect_status=titles.status_for(persona_match), enrichment_data={"source": sheet.source, **({"sheet_extra": extra} if extra else {}), **({"migration_role": sheet.role} if sheet.role != "import" else {})},
        **(_email_fields(address, row, sheet.source) if address and not taken else {}), **_phone_fields(row, sheet.source),
    )  # fmt: skip
    await journal.insert_row(sheet.session, sheet.batch, "contacts", values, now=sheet.now)
    person = _person_from(values, company)
    sheet.index.add(person)
    sheet.tally.created += 1
    return person


async def _fill(sheet: Sheet, person: Person, row: Row, company: Company) -> None:
    """Blanks only. What differs is written down rather than overwritten (spec 31.1)."""
    current = await journal.read_row(sheet.session, "contacts", {"id": str(person.id)})
    if current is None:
        return
    changes: dict[str, Any] = {}
    data = dict(current.get("enrichment_data") or {})
    conflicts = list(data.get(CONFLICTS_KEY) or [])

    def disagree(field: str, value: str) -> None:
        conflicts.append({"field": field, "value": value, "from": f"{sheet.rep_name}/{sheet.file_name}", "at": sheet.now.isoformat()})

    address = email_key(row.email)
    holder = sheet.index.by_email.get(address) if address else None
    if address and (holder is None or holder.id == person.id):
        if not current.get("email"):
            changes.update(_email_fields(address, row, sheet.source))
            changes["email_grade"] = current.get("email_grade") or changes["email_grade"]
        elif email_key(current["email"]) != address:
            disagree("email", address)
        elif sheets.email_verdict(row.email_status)[0] and current.get("email_status") in (None, "", "unknown"):
            changes["email_status"] = sheets.email_verdict(row.email_status)[0]
    elif address:
        disagree("email", address)
    for field, value in (("title", row.title), ("first_name", row.first_name), ("last_name", row.last_name)):
        if value and not current.get(field):
            changes[field] = value
        elif value and str(current.get(field)).strip().lower() != value.lower():
            disagree(field, value)
    if row.linkedin_url and not current.get("linkedin_url"):
        changes["linkedin_url"] = row.linkedin_url
    elif row.linkedin_url and slug_of(current.get("linkedin_url")) != slug_of(row.linkedin_url):
        disagree("linkedin_url", row.linkedin_url)
    phones = _phone_fields(row, sheet.source)
    if phones and not current.get("phone"):
        changes.update(phones)
    elif phones and "".join(filter(str.isdigit, str(current.get("phone")))) != "".join(filter(str.isdigit, phones["phone"])):
        disagree("phone", phones["phone"])
    if not current.get("company_id"):
        changes["company_id"] = str(company.id)
    elif str(current.get("company_id")) != str(company.id):
        disagree("company", company.name)
        sheet.tally.different_company += 1
    if row.extra:
        data["sheet_extra"] = {**row.extra, **(data.get("sheet_extra") or {})}
    if sheet.role == "fill":
        data["migration_role"] = "fill"
    if conflicts != list(data.get(CONFLICTS_KEY) or []):
        sheet.tally.conflicts += len(conflicts) - len(data.get(CONFLICTS_KEY) or [])
        data[CONFLICTS_KEY] = conflicts
    if data != (current.get("enrichment_data") or {}):
        changes["enrichment_data"] = data
    if changes:
        changes.update(updated_at=sheet.now.isoformat(), migration_batch_id=str(sheet.batch.id), version=(current.get("version") or 0) + 1)
        await journal.update_row(sheet.session, sheet.batch, "contacts", {"id": str(person.id)}, changes, sheet.now)
        sheet.tally.filled += 1
    sheet.tally.matched += 1


async def _note(sheet: Sheet, person: Person, row: Row) -> None:
    """Status and notes become one activity on the contact, so the history can be read (spec 31.4)."""
    if not row.status and not row.notes:
        return
    lines = [f"Imported from {sheet.detail}" if sheet.detail else f"Imported from {sheet.rep_name}'s sheet", *([f"Status: {row.status}"] if row.status else []), *([f"Notes: {row.notes}"] if row.notes else []), *([f"Last contacted: {row.last_contacted}"] if row.last_contacted else [])]
    content = "\n".join(lines)
    key = hashlib.sha256(f"{person.id}|{content}".encode()).hexdigest()
    if await sheet.session.scalar(text("SELECT 1 FROM activities WHERE external_source = :source AND external_source_id = :key LIMIT 1"), {"source": sheet.source, "key": key}):
        return
    await journal.insert_row(sheet.session, sheet.batch, "activities", {
        "id": str(uuid.uuid4()), "type": "note", "source": sheet.source, "contact_id": str(person.id), "content": content, "external_source": sheet.source, "external_source_id": key,
        "created_by_id": str(sheet.rep_id) if sheet.rep_id else None, "migration_batch_id": str(sheet.batch.id), "created_at": (sheets.when(row.last_contacted) or sheet.now).isoformat(),
    }, now=sheet.now)  # fmt: skip
    sheet.tally.notes += 1


def not_undone() -> Any:
    """Held rows that still count: Undo takes a batch's rows back, and they mustn't stop the same rows going in again."""
    return _u.batch_id.not_in(select(MigrationBatchRecord.id).where(MigrationBatchRecord.status == "undone"))


def hold(sheet: Sheet, row: Row, reason: str, row_number: int | None) -> None:
    sheet.session.add(_u(id=uuid.uuid4(), batch_id=sheet.batch.id, rep_id=sheet.rep_id, file_name=sheet.file_name, tab=sheet.tab, row_number=row_number, data=asdict(row), reason=reason, status="open", created_at=sheet.now))
    sheet.tally.unmatched += 1


async def take_row(sheet: Sheet, row: Row, row_number: int | None, *, company: Company | None = None) -> Person | None:
    """One row: find its company, then its person, then fill in or add. ``company`` is someone's mapping of it, which beats the rules."""
    sheet.tally.rows += 1
    reason = None
    if company is None:
        company, reason = sheet.companies.match(domain=row.domain, page=row.company_page, name=row.company)
    if company is None:
        # A row with no company column can still say where it belongs through the address.
        if not row.company and not row.domain and email_key(row.email):
            company, reason = sheet.companies.match(domain=email_key(row.email).split("@", 1)[1])
    if company is None:
        hold(sheet, row, reason or "No company in the CRM matches", row_number)
        return None
    person = sheet.index.find(slug=slug_of(row.linkedin_url), email=email_key(row.email), name=name_key(row.first_name, row.last_name), place=_place(company))
    if person is None and not row.first_name:
        hold(sheet, row, "No name", row_number)
        sheet.tally.no_name += 1
        return None
    if person is None:
        person = await _create(sheet, row, company)
    else:
        await _fill(sheet, person, row, company)
    await _note(sheet, person, row)
    return person


def _place(company: Company) -> str:
    return root_domain(company.domain) or str(company.id)


async def import_tabs(session: AsyncSession, batch: MigrationBatchRecord, rep_id: uuid.UUID | None, rep_name: str, file_name: str, tabs: list[sheets.Tab], mappings: dict[str, dict[str, str | None]], now: datetime) -> Tally:
    """Commits as it goes, so a big sheet doesn't hold one long transaction open. Importing the same sheet twice changes nothing more."""
    tally = Tally()
    companies = await load_companies(session)
    index = Index(await load_people(session))
    done = set((await session.execute(select(_u.tab, _u.row_number).where(_u.file_name == file_name, _u.rep_id == rep_id, not_undone()))).all())
    for tab in tabs:
        mapping = mappings.get(tab.name)
        if mapping is None:
            continue
        sheet = Sheet(session, batch, rep_id, rep_name, file_name, tab.name, companies, index, tally, now)
        for position, values in enumerate(tab.rows):
            row_number = tab.number_of(position)
            if (tab.name, row_number) in done:
                continue
            await take_row(sheet, read_row(tab.headers, list(values), mapping), row_number)
            if tally.rows % _COMMIT_EVERY == 0:
                await session.commit()
    batch.counts = asdict(tally)
    await session.commit()
    return tally
