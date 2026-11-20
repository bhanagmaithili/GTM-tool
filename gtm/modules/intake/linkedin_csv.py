"""LinkedIn lead form CSV upload (item 24, 16 Nov 2026).

The leads stay in LinkedIn Campaign Manager (90 days) and are downloaded per form as a CSV whose columns depend on the form's questions. Whoever uploads names the
FORM: it is the campaign and, with the row's own id (else email + date), keys the import, so the same file twice adds nothing. Columns are matched by their
names, loosely; any other column (the form's own questions) is kept with the lead as ``form_answers``. A row that can't be taken is reported and never stops the
rest. Dry run first: it says what would be added and writes nothing. Nothing is sent: each row is a lead like any other, qualified and followed up by the usual flow.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import service
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.schemas import LeadIn
from gtm.platform.auth import Actor

MAX_ROWS = 2000
MAX_BYTES = 2_000_000
CHANNEL = "linkedin_ads"
_ALIASES: dict[str, tuple[str, ...]] = {
    "email": ("email", "workemail", "emailaddress", "businessemail", "email1"),
    "first_name": ("firstname", "first", "givenname"),
    "last_name": ("lastname", "last", "surname", "familyname"),
    "name": ("name", "fullname"),
    "company": ("company", "companyname", "organization", "organisation", "employer"),
    "website": ("website", "companywebsite", "websiteurl", "companyurl", "companydomain", "domain", "weburl", "webaddress", "site", "companysite", "url"),
    "title": ("jobtitle", "title", "jobrole", "role", "designation"),
    "phone": ("phone", "phonenumber", "workphone", "mobile", "mobilenumber"),
    "country": ("country", "countryregion", "countryorregion", "location"),
    "linkedin_url": ("linkedinprofile", "linkedinurl", "profileurl", "linkedinprofileurl"),
    "date": ("createdtime", "created", "date", "submittedat", "leadcreated", "timestamp", "submissiondate"),
    "id": ("leadid", "id", "rowid", "responseid", "submissionid"),
}
_BY_HEADER = {alias: field for field, aliases in _ALIASES.items() for alias in aliases}


class RowNote(BaseModel):
    row: int
    reason: str


class LinkedinCsvResult(BaseModel):
    form: str
    rows: int
    added: int = Field(0, description="Leads added to the inbox (on a dry run: that would be).")
    duplicates: int = Field(0, description="Rows already uploaded, repeated in the file, or the same person already waiting in the inbox.")
    bad: int = 0
    dry_run: bool = False
    matched: dict[str, str] = Field(default_factory=dict, description="Each lead field and the column it was read from.")
    kept_as_answers: list[str] = Field(default_factory=list, description="Columns kept with each lead as the form's own questions.")
    notes: list[RowNote] = Field(default_factory=list, description="The first rows that were refused, and why.")


def _key(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.lower())


def read_rows(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = content.decode("utf-8-sig", errors="replace")
    sample = text[:4096]
    delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    headers = [(h or "").strip() for h in next(reader, [])]
    rows = [{headers[i]: (cell or "").strip() for i, cell in enumerate(row) if i < len(headers) and headers[i]} for row in reader if any((c or "").strip() for c in row)]
    return headers, rows


def _row_id(form: str, fields: dict[str, str]) -> str:
    given = fields.get("id", "")
    basis = given or f"{fields.get('email', '').lower()}|{fields.get('date', '')}|{fields.get('company', '').lower()}"
    return f"li:{hashlib.sha1(f'{form.lower()}|{basis}'.encode()).hexdigest()[:24]}"  # noqa: S324  a fingerprint, not a secret


async def upload(session: AsyncSession, actor: Actor, content: bytes, form: str, *, dry_run: bool = False) -> LinkedinCsvResult:
    form = " ".join(form.split())
    if not form:
        raise ValueError("Say which LinkedIn form this is (its name in Campaign Manager).")
    headers, rows = read_rows(content)
    if not headers or not rows:
        raise ValueError("That file has no rows under its header.")
    return await ingest(session, actor.user_id, headers, rows, form, dry_run=dry_run)


async def ingest(session: AsyncSession, user_id: uuid.UUID | None, headers: list[str], rows: list[dict[str, str]], form: str, *, campaign: str | None = None, dry_run: bool = False, commit: bool = True) -> LinkedinCsvResult:
    """Rows already read (from a file or a pull) become leads. ``campaign`` is the campaign's name when it is not the form's. ``commit=False`` for a caller inside its own savepoint (the tool sync)."""
    form = " ".join(form.split())
    if len(rows) > MAX_ROWS:
        raise ValueError(f"At most {MAX_ROWS} rows in one upload.")
    columns: dict[str, str] = {}
    for header in headers:
        field = _BY_HEADER.get(_key(header))
        if field and field not in columns:
            columns[field] = header
    used = set(columns.values())
    answers = [h for h in headers if h and h not in used]
    result = LinkedinCsvResult(form=form, rows=len(rows), dry_run=dry_run, matched=columns, kept_as_answers=answers)
    channel = f"{CHANNEL}:{form}"
    since = datetime.now(UTC) - service.REPEAT_WINDOW
    seen: set[str] = set()
    todo: list[LeadIn] = []

    def refuse(number: int, reason: str) -> None:
        result.bad += 1
        if len(result.notes) < 20:
            result.notes.append(RowNote(row=number, reason=reason))

    for number, row in enumerate(rows, start=2):  # row 1 is the header
        fields = {field: row.get(header, "") for field, header in columns.items()}
        rid = _row_id(form, fields)
        email = fields.get("email", "").lower()
        if rid in seen or await session.scalar(select(Lead.id).where(Lead.raw["sheet_row_id"].astext == rid).limit(1)):
            result.duplicates += 1
            continue
        seen.add(rid)
        lead = LeadIn(
            email=email or None, first_name=fields.get("first_name") or None, last_name=fields.get("last_name") or None, name=fields.get("name") or None,
            company=fields.get("company") or None, website=fields.get("website") or None, title=fields.get("title") or None, phone=fields.get("phone") or None, country=fields.get("country") or None,
            linkedin_url=fields.get("linkedin_url") or None, form=form, channel=channel, lead_type="content_download", campaign=campaign or form,
            utm_source="linkedin", utm_medium="paid", sheet_row_id=rid,
            form_answers={h: row[h][:500] for h in answers if row.get(h)} or None, submitted_at=fields.get("date") or None,
        )  # fmt: skip
        tidy = service.clean(lead)
        if isinstance(tidy, str):
            refuse(number, tidy)
            continue
        if email and await session.scalar(select(Lead.id).where(func.lower(Lead.email) == email, Lead.is_test.is_(False), Lead.status == "pending", Lead.received_at >= since).limit(1)):
            result.duplicates += 1
            continue
        todo.append(lead)
    if dry_run:
        result.added = len(todo)
        return result
    if todo:
        done = await service.receive(session, todo, channel=channel, form=form, imported_by=user_id, commit=commit)
        result.added = done.pending + done.tests
        result.duplicates += done.duplicates
        for error in done.errors:
            refuse(error.index + 2, error.message)
    return result
