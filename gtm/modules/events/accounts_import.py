"""Importing an account list onto an event: a dry run that reads and never writes, then the commit (model: partner_import/plan.py).

Every company is matched to an existing account by domain or name. A near match is only suggested, a company that matches nothing stays as the
name and domain it came with, and no account is ever created. The owner each row would get is the account's own AE and SDR.
"""
from __future__ import annotations

import csv
import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import get_args

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import accounts_dnc as dnc
from gtm.modules.events import accounts_match as match
from gtm.modules.events import accounts_review_state as review
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events import audit_call
from gtm.modules.events.accounts_models import EventAccountRecord, EventImportRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.events.schemas import Role
from gtm.modules.events.accounts_schemas import ImportDone, ImportIn, ImportLine, ImportPreview, ImportRow
from gtm.modules.sourcing.names import normalize_name, root_domain
from gtm.platform import workspace
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_NAME_HEADERS = ("company", "company name", "account", "account name", "organization", "organisation", "name", "exhibitor", "sponsor")
_DOMAIN_HEADERS = ("domain", "website", "web", "url", "company domain", "site")
_ROLE_HEADERS = ("role", "type", "participation")
_ROLES = frozenset(get_args(Role))


def _header(cells: list[str], names: tuple[str, ...]) -> int | None:
    lowered = [re.sub(r"\s+", " ", c.strip().lower()) for c in cells]
    return next((lowered.index(n) for n in names if n in lowered), None)


def _cell(cells: list[str], at: int | None) -> str:
    return cells[at] if at is not None and at < len(cells) else ""


def read_numbered(text: str) -> list[tuple[int, list[str]]]:
    """CSV text as (line number, trimmed cells): a BOM is dropped, the delimiter (comma, semicolon or tab) is sniffed, quoted cells keep their commas, blank rows go.

    The one reader for an uploaded list; the event lead upload (during_csv_upload) reads its file through it too, and shows people the line they will find in their file."""
    text = text.lstrip("\ufeff")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    return [(reader.line_num, [c.strip() for c in line]) for line in reader if any(c.strip() for c in line)]


def read_table(text: str) -> list[list[str]]:
    return [cells for _, cells in read_numbered(text)]


def read_rows(body: ImportIn) -> list[ImportRow]:
    """The rows the caller sent, or the ones in its CSV text (comma, semicolon or tab; a header row names the columns)."""
    rows = list(body.rows)
    if body.csv and body.csv.strip():
        table = read_table(body.csv)
        if not table:
            return rows
        name_at, domain_at, role_at = (_header(table[0], h) for h in (_NAME_HEADERS, _DOMAIN_HEADERS, _ROLE_HEADERS))
        if name_at is None and domain_at is None:  # no header: company, then domain
            name_at, domain_at, data = 0, 1 if len(table[0]) > 1 else None, table
        else:
            data = table[1:]
        for cells in data:
            role = _cell(cells, role_at).lower()
            rows.append(ImportRow(company=_cell(cells, name_at)[:300], domain=_cell(cells, domain_at)[:300], role=role if role in _ROLES else None))
    if len(rows) > v.MAX_IMPORT_ROWS:
        raise Unprocessable(f"An import takes up to {v.MAX_IMPORT_ROWS} rows; this one has {len(rows)}.")
    return rows


def read_do_not_contact(body: ImportIn) -> tuple[set[str], int]:
    """The do-not-contact list as company domains, and how many emails were on it (emails name people, so they don't leave a company out)."""
    tokens = [t.strip().lower() for t in body.do_not_contact]
    if body.do_not_contact_text:
        tokens += [t.strip().lower() for t in re.split(r"[\s,;]+", body.do_not_contact_text.lstrip("\ufeff"))]
    domains, emails = set(), 0
    for token in tokens:
        if not token or token in ("domain", "email", "domains", "emails"):
            continue
        if "@" in token:
            emails += 1
        elif root_domain(token):
            domains.add(root_domain(token))
    return domains, emails


@dataclass
class Planned:
    line: ImportLine
    owner_ae: uuid.UUID | None = None
    owner_sdr: uuid.UUID | None = None
    role: str | None = None
    add: bool = False


@dataclass
class Plan:
    items: list[Planned] = field(default_factory=list)
    emails: int = 0


async def plan(session: AsyncSession, event_id: uuid.UUID, body: ImportIn) -> Plan:
    """What the import would do. Reads only."""
    if await session.get(EventRecord, event_id) is None:
        raise NotFound("That event doesn't exist.")
    rows = read_rows(body)
    directory = await match.Directory.load(session)
    existing = (await session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event_id, workspace.mine(EventAccountRecord.workspace, session)))).all()
    on_event_accounts = {r.account_id for r in existing if r.account_id}
    waiting = {r.account_id: r.review_state for r in existing if r.account_id and r.review_state != "approved"}  # pending or ignored rows still count as there, so nothing is imported twice
    on_event_raw = {(root_domain(r.raw_domain) or "", normalize_name(r.raw_name)) for r in existing if not r.account_id}
    accounts = {row.id: row for row in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(set(directory.names))))).all()} if directory.names else {}
    chosen = {n: a for n, a in body.links.items() if a}
    for account_id in chosen.values():
        if account_id not in directory.names:
            raise Unprocessable("A chosen account doesn't exist.")
    blocked, emails = read_do_not_contact(body)
    blocked_accounts = {directory.by_domain[d] for d in blocked if d in directory.by_domain}
    out = Plan(emails=emails)
    seen_accounts: set[uuid.UUID] = set()
    seen_raw: set[tuple[str, str]] = set()
    for number, row in enumerate(rows, start=1):
        name, domain = row.company.strip(), row.domain.strip()
        base = {"row": number, "company": name, "domain": domain}
        if not name and not root_domain(domain):
            out.items.append(Planned(ImportLine(**base, outcome="empty", match_kind="none", note="No company name or domain.")))
            continue
        # The do-not-contact list comes first: nothing on it is matched, added or suggested.
        found = match.Found(chosen[number], "manual") if number in chosen else directory.find(name, domain)
        if root_domain(domain) in blocked or ((found.account_id or found.suggested_id) in blocked_accounts):
            out.items.append(Planned(ImportLine(**base, outcome="do_not_contact", match_kind="none", note="On the do-not-contact list.")))
            continue
        account = accounts.get(found.account_id) if found.account_id else None
        suggested = accounts.get(found.suggested_id) if found.suggested_id else None
        key = (root_domain(domain), normalize_name(name))
        line = ImportLine(**base, outcome="match" if account else "suggest" if suggested else "none", match_kind=found.kind, account_id=account.id if account else None, account_name=account.name if account else None,
                          suggested_id=suggested.id if suggested else None, suggested_name=suggested.name if suggested else None, note=found.note)  # fmt: skip
        item = Planned(line, account.assigned_to_id if account else None, account.sdr_id if account else None, row.role)
        if (account and (account.id in on_event_accounts)) or (not account and key in on_event_raw):
            line.outcome = "already_on_event"
            line.note = {"pending": "Already imported: waiting for review.", "ignored": "Already imported: ignored in review."}.get(waiting.get(account.id) if account else None, "Already on this event's list.")
        elif (account and account.id in seen_accounts) or (not account and key in seen_raw):
            line.outcome, line.note = "repeat_in_file", "The same company is higher up in this file."
        else:
            item.add = True
            (seen_accounts.add(account.id) if account else seen_raw.add(key))
        out.items.append(item)
    states = await match.states_of(session, [i.line.account_id for i in out.items])
    names = await match.user_names(session, {u for i in out.items for u in (i.owner_ae, i.owner_sdr)})
    for item in out.items:
        item.line.group = states[item.line.account_id].group if item.line.account_id in states else (v.NEW if item.line.outcome not in ("empty", "do_not_contact") else None)
        item.line.ae = PersonRef(id=item.owner_ae, name=names.get(item.owner_ae, "Someone")) if item.owner_ae else None
        item.line.sdr = PersonRef(id=item.owner_sdr, name=names.get(item.owner_sdr, "Someone")) if item.owner_sdr else None
    return out


def preview_of(planned: Plan) -> ImportPreview:
    lines = [i.line for i in planned.items]
    adding = [i for i in planned.items if i.add]
    by_group: dict[str, int] = {}
    for i in adding:
        by_group[i.line.group or v.NEW] = by_group.get(i.line.group or v.NEW, 0) + 1
    return ImportPreview(
        rows=len(lines), matched=sum(1 for i in adding if i.line.account_id), suggested=sum(1 for i in adding if i.line.outcome == "suggest"), unmatched=sum(1 for i in adding if not i.line.account_id),
        excluded_do_not_contact=sum(1 for ln in lines if ln.outcome == "do_not_contact"), do_not_contact_emails_not_applied=planned.emails,
        already_on_event=sum(1 for ln in lines if ln.outcome == "already_on_event"), repeats=sum(1 for ln in lines if ln.outcome == "repeat_in_file"), empty=sum(1 for ln in lines if ln.outcome == "empty"),
        will_add=len(adding), will_go_to_review=len(adding), unowned=sum(1 for i in adding if not i.owner_ae and not i.owner_sdr), by_group=by_group, lines=lines,
    )  # fmt: skip


async def commit(session: AsyncSession, event_id: uuid.UUID, body: ImportIn, actor_id: uuid.UUID, now: datetime | None = None) -> ImportDone:
    """Add the rows the preview would add. The same plan, so what a person approved is what's written."""
    at = now or utc_now_naive()
    planned = await plan(session, event_id, body)
    adding = [i for i in planned.items if i.add]
    record = EventImportRecord(
        id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), filename=body.filename, rows=len(planned.items), matched=sum(1 for i in adding if i.line.account_id),
        unmatched=sum(1 for i in adding if not i.line.account_id), added=len(adding), already_there=sum(1 for i in planned.items if i.line.outcome == "already_on_event"), created_by_id=actor_id, created_at=at,
    )  # fmt: skip
    session.add(record)
    await session.flush()
    await dnc.save(session, event_id, body, actor_id, at)  # the list stays with the event: no sequence is started for anyone on it
    for i in adding:
        line = i.line
        row = EventAccountRecord(
            id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), account_id=line.account_id, raw_name=line.company or None, raw_domain=line.domain or None, match_kind=line.match_kind if line.account_id else ("near" if line.suggested_id else "none"),
            suggested_account_id=None if line.account_id else line.suggested_id, source="import", attending=not body.not_attending, role=i.role if i.role in _ROLES else None, import_id=record.id,
            owner_ae_id=i.owner_ae, owner_sdr_id=i.owner_sdr, created_by_id=actor_id, created_at=at, updated_at=at,
        )  # fmt: skip
        session.add(row)
        # An import never adds to the list directly: every row waits for an approver (accounts_review_state).
        review.start(session, row, approved=False, by=actor_id, at=at, comment="Imported" + (f" from {body.filename}" if body.filename else ""))
    await session.commit()
    if record.added:  # one audit moment per real import; the import is done whatever the audit does
        await audit_call.after_import(session, await session.get(EventRecord, event_id))
    return ImportDone(import_id=record.id, added=record.added, already_there=record.already_there, unmatched=record.unmatched, sent_to_review=record.added)
