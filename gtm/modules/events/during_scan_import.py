"""Organiser scan-file import on the event's Leads tab (E48-2 and E48-5, 17 Nov 2026).

A badge-scan export (CSV or tab-separated) from the organiser becomes event leads, one per row, through the same ``during_capture.capture`` the phone uses, so each
lead is tagged with the event (its ``event_lead_details`` row, source ``scan``, and the ``events:<name>`` channel). That tag is what puts it under 'Scanned badges' and
'Booth conversations' and, with no account match, in 'Scans not in the CRM' on the event's Results. Nothing is sent, and no account, prospect or deal is made.

Dry run first: it counts and lists what an import would do and writes nothing. A person already captured at this event (same email) is counted, never added twice.
A scan carries no rating, so a lead the file doesn't rate is 'cold' until a person rates it. Test leads follow the usual test-lead rules (service.receive).
"""
from __future__ import annotations

import re

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import during_capture as capture
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.events.during_schemas import CaptureIn
from gtm.modules.events.models import EventRecord
from gtm.modules.intake import linkedin_csv
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.platform.auth import Actor

MAX_ROWS = 2000
MAX_BYTES = 2 * 1024 * 1024
HEADERS: dict[str, tuple[str, ...]] = {
    "email": ("email", "emailaddress", "workemail"),
    "first_name": ("firstname", "first", "givenname"),
    "last_name": ("lastname", "last", "surname", "familyname"),
    "name": ("name", "fullname", "attendeename", "badgename"),
    "company": ("company", "companyname", "organization", "organisation", "employer"),
    "title": ("title", "jobtitle", "role", "position"),
    "phone": ("phone", "phonenumber", "mobile", "telephone"),
    "website": ("website", "companywebsite", "domain", "url"),
    "rating": ("rating", "interest", "leadrating", "score"),
    "note": ("note", "notes", "comments", "comment", "remarks"),
}
_BY_HEADER = {alias: field for field, names in HEADERS.items() for alias in names}
RATINGS = {"hot": "hot", "warm": "warm", "cold": "cold", "high": "hot", "medium": "warm", "low": "cold", "3": "hot", "2": "warm", "1": "cold"}
SHOW = 50


class ScanRow(BaseModel):
    row: int
    person: str
    company: str | None = None
    email: str | None = None


class ScanRowNote(BaseModel):
    row: int
    reason: str


class ScanImportResult(BaseModel):
    event: str
    dry_run: bool
    rows: int
    new: int = Field(0, description="Scans that would be (or were) added to the event's leads.")
    already_here: int = Field(0, description="People already captured at this event: left alone.")
    in_file_twice: int = 0
    bad: int = 0
    matched: int = Field(0, description="New scans whose company is already an account in the CRM.")
    not_in_crm: int = Field(0, description="New scans whose company is not an account yet: they appear under 'Scans not in the CRM'.")
    not_in_crm_rows: list[ScanRow] = []
    notes: list[ScanRowNote] = []
    columns_read: dict[str, str] = {}
    kept_out: list[str] = Field([], description="Columns of the file this import did not use.")


def _key(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.lower())


def _person(fields: dict[str, str]) -> str:
    return fields.get("name") or " ".join(x for x in (fields.get("first_name"), fields.get("last_name")) if x)


async def _here(session: AsyncSession, event: EventRecord, email: str) -> bool:
    return bool(await session.scalar(select(Lead.id).join(EventLeadDetailRecord, EventLeadDetailRecord.lead_id == Lead.id)
                                     .where(func.lower(Lead.email) == email, EventLeadDetailRecord.event_id == event.id).limit(1)))  # fmt: skip


async def run(session: AsyncSession, actor: Actor, event: EventRecord, content: bytes, *, dry_run: bool) -> ScanImportResult:
    headers, rows = linkedin_csv.read_rows(content)
    if not headers or not rows:
        raise ValueError("That file has no rows under its header.")
    if len(rows) > MAX_ROWS:
        raise ValueError(f"At most {MAX_ROWS} rows in one upload.")
    columns: dict[str, str] = {}
    for header in headers:
        field = _BY_HEADER.get(_key(header))
        if field and field not in columns:
            columns[field] = header
    if not ({"name", "first_name", "email"} & set(columns)):
        raise ValueError("I can't find a name or an email column in that file.")
    result = ScanImportResult(event=event.name, dry_run=dry_run, rows=len(rows), columns_read=columns, kept_out=[h for h in headers if h and h not in columns.values()])
    seen: set[str] = set()
    for number, row in enumerate(rows, start=2):  # row 1 is the header
        fields = {field: row.get(header, "").strip() for field, header in columns.items()}
        person, email = _person(fields), fields.get("email", "").lower()
        if not person and not email:
            result.bad += 1
            result.notes.append(ScanRowNote(row=number, reason="No name and no email."))
            continue
        person = person or email
        if email and email in seen:
            result.in_file_twice += 1
            continue
        if email:
            seen.add(email)
            if await _here(session, event, email):
                result.already_here += 1
                continue
        account = await capture.match_account(session, fields.get("company"), (fields.get("website") or "").lower() or None)
        result.new += 1
        if account is not None:
            result.matched += 1
        else:
            result.not_in_crm += 1
            if len(result.not_in_crm_rows) < SHOW:
                result.not_in_crm_rows.append(ScanRow(row=number, person=person, company=fields.get("company") or None, email=email or None))
        if dry_run:
            continue
        try:
            await capture.capture(session, actor, event, CaptureIn(name=person[:240], company=fields.get("company") or None, website=fields.get("website") or None, email=email or None, title=fields.get("title") or None,
                                                                    phone=fields.get("phone") or None, rating=RATINGS.get(fields.get("rating", "").lower(), "cold"), note=fields.get("note") or None, source="scan"))  # fmt: skip
        except Exception as error:  # noqa: BLE001  one bad row never stops the file
            await session.rollback()
            result.new -= 1
            result.matched, result.not_in_crm = result.matched - (account is not None), result.not_in_crm - (account is None)
            result.bad += 1
            result.notes.append(ScanRowNote(row=number, reason=str(getattr(error, "detail", None) or error)[:200]))
    return result
