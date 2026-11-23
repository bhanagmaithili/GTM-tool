"""CSV upload on the booth capture screen (feedback item 6, Abhinav, approved 24 Nov 2026).

Booth capture has no lead scanning, so the team scans with a free tool and uploads its CSV. A dry run reads the file and says, per row, what would happen and writes
nothing; the commit then adds the new rows as event leads through the same ``during_capture.capture`` the phone uses (source 'CSV import', the event, nothing sent).
A person already an event lead is skipped, never created twice. A row whose company is an existing account, or whose person is an existing contact, gets a tag named
after the event (the rep-tags mechanism: one shared tag, put on the account and on the contact; nothing is copied onto people). No account, contact or deal is made.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import accounts_import as table
from gtm.modules.events import during_capture as capture
from gtm.modules.events import during_scan_import as scan
from gtm.modules.events.during_csv_schemas import CsvLine, CsvUploadResult, Outcome
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.events.during_schemas import CaptureIn
from gtm.modules.events.models import EventRecord
from gtm.modules.intake import activity, service
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.schemas import LeadIn
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.rep_tags.models import TagLinkRecord, TagRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor

MAX_ROWS = 20000  # generous on purpose: a show's scan export can be thousands of people
MAX_BYTES = 10 * 1024 * 1024
SHOW = 500
CHUNK = 1000
TAG_MAX = 40  # rep_tags.name
SAMPLE_DOMAIN = "example.com"
FIELDS = ("email", "first_name", "last_name", "name", "company", "title", "phone", "note")
TEMPLATE = (
    "First name,Last name,Email,Company,Title,Phone,Notes\r\n"
    f"Jane,Doe,jane.doe@{SAMPLE_DOMAIN},Example Corp,VP Customer Success,+1 555 0100,Asked about onboarding\r\n"
    f"Sam,Lee,sam.lee@{SAMPLE_DOMAIN},Sample Ltd,Head of Operations,,Wants a demo next week\r\n"
)
TEMPLATE_NAME = "event-leads-template.csv"


@dataclass
class Row:
    number: int
    fields: dict[str, str]
    outcome: Outcome = "new"
    note: str | None = None
    account_id: uuid.UUID | None = None  # plain values: a failed row rolls the session back and expires every loaded record
    account_name: str | None = None
    contact_id: uuid.UUID | None = None
    contact_name: str | None = None

    @property
    def email(self) -> str:
        return self.fields.get("email", "").lower()

    @property
    def person(self) -> str:
        f = self.fields
        return f.get("name") or " ".join(x for x in (f.get("first_name"), f.get("last_name")) if x)


def _chunks(items: list[str]):
    for at in range(0, len(items), CHUNK):
        yield items[at : at + CHUNK]


def read(content: bytes) -> tuple[list[Row], dict[str, str], list[str]]:
    """The file's rows, the columns that were read (field to header) and the columns that were not. Raises ValueError for a file that can't be used."""
    numbered = table.read_numbered(content.decode("utf-8-sig", errors="replace"))
    grid = [cells for _, cells in numbered]
    if len(grid) < 2:
        raise ValueError("That file has no rows under its header.")
    if len(grid) - 1 > MAX_ROWS:
        raise ValueError(f"At most {MAX_ROWS} rows in one upload; this file has {len(grid) - 1}.")
    columns: dict[str, int] = {}
    for at, header in enumerate(grid[0]):
        field = scan._BY_HEADER.get(scan._key(header))  # noqa: SLF001  the same header names the organiser scan import knows
        if field in FIELDS and field not in columns:
            columns[field] = at
    if not ({"name", "first_name", "last_name", "email"} & set(columns)):
        raise ValueError("I can't find a name or an email column in that file. Download the sample template to see the columns.")
    read_at = set(columns.values())
    ignored = [h for at, h in enumerate(grid[0]) if h and at not in read_at]
    rows = [Row(number, {f: (cells[at] if at < len(cells) else "") for f, at in columns.items()}) for number, cells in numbered[1:]]  # the line each row is on in the file, so a note points at it
    return rows, {f: grid[0][at] for f, at in columns.items()}, ignored


async def _accounts(session: AsyncSession, rows: list[Row]) -> tuple[dict[str, AccountRecord], dict[str, AccountRecord]]:
    """Existing accounts by domain, and by name where exactly one account has it (the rule of ``capture.match_account``), read in batches."""
    domains = sorted({d for r in rows if (d := _domain(r))})
    names = sorted({n for r in rows if (n := _name(r.fields.get("company")))})
    a, live = AccountRecord, (AccountRecord.deleted_at.is_(None), AccountRecord.merged_into_id.is_(None))
    by_domain: dict[str, AccountRecord] = {}
    by_name: dict[str, list[AccountRecord]] = {}
    for part in _chunks(domains):
        for found in (await session.scalars(select(a).where(a.domain.in_(part), *live).order_by(a.created_at))).all():
            by_domain.setdefault(found.domain, found)
    for part in _chunks(names):
        for found in (await session.scalars(select(a).where(func.lower(a.name).in_(part), *live))).all():
            by_name.setdefault(_name(found.name), []).append(found)
    return by_domain, {k: v[0] for k, v in by_name.items() if len(v) == 1}


def _name(company: str | None) -> str:
    return " ".join((company or "").split()).lower()


def _domain(row: Row) -> str | None:
    cleaned = service.clean(LeadIn(name=row.person or None, email=row.email or None, company=row.fields.get("company") or None))
    return None if isinstance(cleaned, str) else cleaned["domain"]


def _no_email_key(row: Row) -> tuple[str, str]:
    return (" ".join(row.person.lower().split()), _name(row.fields.get("company")))


async def analyse(session: AsyncSession, event: EventRecord, rows: list[Row]) -> None:
    """Set each row's outcome, and the account and contact it matches. Reads only."""
    here = (await session.execute(select(Lead.email, Lead.first_name, Lead.last_name, Lead.company_name).join(EventLeadDetailRecord, EventLeadDetailRecord.lead_id == Lead.id).where(EventLeadDetailRecord.event_id == event.id))).all()
    here_email = {(e or "").lower() for e, *_ in here if e}
    here_plain = {(" ".join(f"{f or ''} {ln or ''}".lower().split()), _name(c)) for e, f, ln, c in here if not e}
    emails = sorted({r.email for r in rows if r.email})
    elsewhere: dict[str, str] = {}
    contacts: dict[str, ProspectRecord] = {}
    for part in _chunks(emails):
        for email, name in (await session.execute(select(func.lower(Lead.email), EventRecord.name).join(EventLeadDetailRecord, EventLeadDetailRecord.lead_id == Lead.id).join(EventRecord, EventRecord.id == EventLeadDetailRecord.event_id)
                                                   .where(func.lower(Lead.email).in_(part), EventLeadDetailRecord.event_id != event.id))).all():
            elsewhere.setdefault(email, name)
        for found in (await session.scalars(select(ProspectRecord).where(func.lower(ProspectRecord.email).in_(part)).order_by(ProspectRecord.created_at))).all():
            contacts.setdefault((found.email or "").lower(), found)
    by_domain, by_name = await _accounts(session, rows)
    by_id = {x.id: x for x in [*by_domain.values(), *by_name.values()]}
    missing = {c.company_id for c in contacts.values() if c.company_id and c.company_id not in by_id}
    if missing:
        by_id.update({x.id: x for x in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(missing), AccountRecord.deleted_at.is_(None), AccountRecord.merged_into_id.is_(None)))).all()})
    seen: set[object] = set()
    for row in rows:
        f = row.fields
        cleaned = service.clean(LeadIn(name=row.person or None, first_name=f.get("first_name") or None, last_name=f.get("last_name") or None, email=row.email or None, company=f.get("company") or None))
        if row.email.endswith(f"@{SAMPLE_DOMAIN}"):
            row.outcome, row.note = "invalid", "That is a row of the sample template."
        elif not row.person and not row.email:
            row.outcome, row.note = "invalid", "No name and no email."
        elif isinstance(cleaned, str):
            row.outcome, row.note = "invalid", cleaned
        if row.outcome == "invalid":
            continue
        key: object = row.email or _no_email_key(row)
        if key in seen:
            row.outcome, row.note = "repeat_in_file", "The same person is higher up in this file."
            continue
        seen.add(key)
        domain = cleaned["domain"] if isinstance(cleaned, dict) else None
        contact = contacts.get(row.email)
        account = (by_domain.get(domain) if domain else None) or by_name.get(_name(f.get("company"))) or (by_id.get(contact.company_id) if contact and contact.company_id else None)
        row.account_id, row.account_name = (account.id, account.name) if account else (None, None)
        row.contact_id, row.contact_name = (contact.id, " ".join(x for x in (contact.first_name, contact.last_name) if x) or contact.email) if contact else (None, None)
        if row.email and row.email in here_email or (not row.email and _no_email_key(row) in here_plain):
            row.outcome, row.note = "already_event_lead", "Already a lead of this event."
        elif row.email in elsewhere:
            row.outcome, row.note = "already_event_lead", f"Already a lead of {elsewhere[row.email]}."


def tag_name(event: EventRecord) -> str:
    return " ".join(event.name.split())[:TAG_MAX].rstrip()


async def _tag(session: AsyncSession, actor: Actor, name: str) -> TagRecord:
    """The event's tag: the uploader's own tag of that name, else one the team already shares, else a new shared one (so everyone sees it on the account)."""
    t = TagRecord
    mine = workspace.mine(t.workspace, session)
    found = await session.scalar(select(t).where(mine, func.lower(t.name) == name.lower(), or_(t.owner_id == actor.user_id, t.shared.is_(True))).order_by((t.owner_id == actor.user_id).desc(), t.created_at).limit(1))
    if found is not None:
        return found
    tag = t(id=uuid.uuid4(), owner_id=actor.user_id, name=name, shared=True, workspace=workspace.current(session))
    session.add(tag)
    await session.flush()
    return tag


async def apply_tag(session: AsyncSession, actor: Actor, event: EventRecord, accounts: set[uuid.UUID], contacts: set[uuid.UUID]) -> tuple[int, int]:
    """Put the event's tag on those accounts and contacts. Already-tagged ones are left alone. Returns how many were newly tagged (accounts, contacts)."""
    if not accounts and not contacts:
        return 0, 0
    tag, link = await _tag(session, actor, tag_name(event)), TagLinkRecord
    fresh: dict[str, list[uuid.UUID]] = {}
    for column, ids in (("company_id", accounts), ("contact_id", contacts)):
        have: set[uuid.UUID] = set()
        for part in [list(ids)[at : at + CHUNK] for at in range(0, len(ids), CHUNK)]:
            have |= set((await session.scalars(select(getattr(link, column)).where(link.tag_id == tag.id, getattr(link, column).in_(part)))).all())
        fresh[column] = [i for i in ids if i not in have]
        if fresh[column]:
            await session.execute(insert(link).values([{"id": uuid.uuid4(), "tag_id": tag.id, column: i, "created_by": actor.user_id} for i in fresh[column]]).on_conflict_do_nothing())
    await session.commit()
    return len(fresh["company_id"]), len(fresh["contact_id"])


def _line(row: Row) -> CsvLine:
    return CsvLine(row=row.number, outcome=row.outcome, person=row.person or None, email=row.email or None, company=row.fields.get("company") or None, note=row.note,
                   account=row.account_name, contact=row.contact_name)


async def run(session: AsyncSession, actor: Actor, event: EventRecord, content: bytes, *, dry_run: bool, filename: str | None = None) -> CsvUploadResult:
    rows, columns, ignored = read(content)
    await analyse(session, event, rows)
    result = CsvUploadResult(event=event.name, dry_run=dry_run, rows=len(rows), columns_read=columns, ignored_columns=ignored, tag=tag_name(event))
    if ignored:
        result.message = f"Not used: {', '.join(ignored)}. Only first name, last name, email, company, title, phone and notes are read."
    tag_accounts: set[uuid.UUID] = set()
    tag_contacts: set[uuid.UUID] = set()
    event_id, event_name = event.id, event.name  # a failed row rolls the session back, which expires the event
    for row in rows:
        if row.outcome == "new" and not dry_run:
            f = row.fields
            try:
                done = await capture.capture(session, actor, event, CaptureIn(name=(row.person or row.email)[:240], company=f.get("company") or None, email=row.email or None, title=f.get("title") or None,
                                                                            phone=f.get("phone") or None, rating="cold", note=f.get("note") or None, source="csv"))  # fmt: skip
                if done.existing:  # the person turned out to be an event lead already (a lead waiting in the inbox that is one of this event's)
                    row.outcome, row.note = "already_event_lead", "Already a lead of this event."
                else:
                    await activity.record(session, done.lead_id, "event_csv_upload", f"Added to {event_name} from a CSV upload{f' ({filename})' if filename else ''}.", actor_id=actor.user_id,
                                          detail={"event_id": str(event_id), "source": "csv", "filename": filename})  # fmt: skip
                    await session.commit()
            except Exception as error:  # noqa: BLE001  one bad row never stops the file
                await session.rollback()
                row.outcome, row.note = "invalid", str(getattr(error, "detail", None) or error)[:200]
                event = await capture.get_event(session, event_id)
        if row.outcome in ("new", "already_event_lead"):  # the tag follows the person, whether they were just added or were a lead already
            if row.account_id is not None:
                tag_accounts.add(row.account_id)
            if row.contact_id is not None:
                tag_contacts.add(row.contact_id)
    for row in rows:
        setattr(result, row.outcome, getattr(result, row.outcome) + 1)
        result.matches_account += row.account_id is not None and row.outcome in ("new", "already_event_lead")
        result.matches_contact += row.contact_id is not None and row.outcome in ("new", "already_event_lead")
    if not dry_run:
        result.tagged_accounts, result.tagged_contacts = await apply_tag(session, actor, event, tag_accounts, tag_contacts)
    result.lines, result.lines_shown_of = [_line(r) for r in rows[:SHOW]], len(rows)
    return result
