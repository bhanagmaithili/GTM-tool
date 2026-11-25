"""Importing a list of company name + domain into Account Research (Rakesh, 24 Nov 2026).

Same flow as the events import: a read-only preview, then rows in the section's review queue (channel "import", pending_review, no account yet). The reviewer
approves there and the approval makes the account (``link_on_approval``) and carries on as for a run-sourced account: backlog, prospecting. The section is the
workspace tab the person imports from. There are NO caps here: no row limit, no daily limit, no spend limit; the pacing downstream (Studio concurrency, per-run limits) is untouched.
Nothing is sent and no Studio call is made: the motion is left to the approval's fill rule (Sales rows only carry their queue tab, flagged as a placeholder).
"""
from __future__ import annotations

import csv
import io
import logging
import re
import uuid
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import repo
from gtm.modules.accounts.models import AccountRecord, SourcingBatch
from gtm.modules.sourcing import known, past_context
from gtm.modules.sourcing.dedupe import Dropped, Gate, Passed
from gtm.modules.sourcing.import_schemas import SourcingImportAccountsIn, SourcingImportDone, SourcingImportLine, SourcingImportPreview, SourcingImportRowIn
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.names import normalize_name, root_domain
from gtm.modules.deals import owners as deal_owners
from gtm.platform import workspace
from gtm.platform.account_check import FREE_MAIL
from gtm.platform.errors import Conflict
from gtm.platform.identity import UserRecord, capabilities_for

log = logging.getLogger(__name__)
CHANNEL = "import"
SOURCE_ID = "account_import"
_NAME_HEADERS = ("company", "company name", "account", "account name", "organization", "organisation", "name")
_AE_HEADERS = ("ae", "ae email", "account executive", "partner ae", "partner ae email")
_SDR_HEADERS = ("sdr", "sdr email", "partner sdr", "partner sdr email")
_DOMAIN_HEADERS = ("domain", "website", "web", "url", "company domain", "site", "company website")
_PLACEHOLDER = "motion_placeholder"  # research key: the motion the row sits under in the queue, which is not a decision about the account
_QUEUE_MOTION = {"sales": "M1", "partner": "M3"}
_QUEUE_WORDS = {"sales": "Annie's Account Research queue", "partner": "the Partnerships Account Research queue"}


def _header(cells: list[str], names: tuple[str, ...]) -> int | None:
    lowered = [re.sub(r"\s+", " ", cell.strip().lower()) for cell in cells]
    return next((lowered.index(name) for name in names if name in lowered), None)


def _cell(cells: list[str], at: int | None) -> str:
    return cells[at].strip() if at is not None and at < len(cells) else ""


def read_rows(body: SourcingImportAccountsIn) -> list[SourcingImportRowIn]:
    """The rows sent, then the ones in the text. A header row names the columns; without one it is company, then domain (one column: a domain if it is one, else a name)."""
    rows = list(body.rows)
    text = (body.text or "").lstrip("﻿")
    if not text.strip():
        return rows
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    table = [[cell.strip() for cell in line] for line in csv.reader(io.StringIO(text), dialect) if any(cell.strip() for cell in line)]
    if not table:
        return rows
    name_at, domain_at = _header(table[0], _NAME_HEADERS), _header(table[0], _DOMAIN_HEADERS)
    ae_at = sdr_at = None
    if name_at is None and domain_at is None:
        data = table
        name_at, domain_at = 0, 1 if max(len(cells) for cells in table) > 1 else None
    else:
        data = table[1:]
        ae_at, sdr_at = _header(table[0], _AE_HEADERS), _header(table[0], _SDR_HEADERS)
    for cells in data:
        company, domain = _cell(cells, name_at), _cell(cells, domain_at)
        if domain_at is None and root_domain(company):  # a one-column list of domains
            company, domain = "", company
        rows.append(SourcingImportRowIn(company=company[:300], domain=domain[:300], ae=_cell(cells, ae_at)[:320], sdr=_cell(cells, sdr_at)[:320]))
    return rows


def queue_words(section: str) -> str:
    return _QUEUE_WORDS[section]


def motion_unset(row: SourcingAccountRecord) -> bool:
    """An import row whose motion is still the queue tab it was placed under: approval leaves the account's motion to the fill rule."""
    return row.channel == CHANNEL and (row.research or {}).get(_PLACEHOLDER) == row.motion


async def _owners(session: AsyncSession, body: SourcingImportAccountsIn, lines: list[SourcingImportLine], adding: dict[int, Passed]) -> dict[int, tuple[UserRecord | None, UserRecord | None]]:
    """The AE and SDR the file names for each row that will go in, and a note on the line for one that can't be used. The row is imported either way, just without that owner."""
    rows = read_rows(body)
    wanted = {number for number in adding if rows[number - 1].ae.strip() or rows[number - 1].sdr.strip()}
    if not wanted:
        return {}
    users = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True), UserRecord.role.in_(deal_owners.CAN_OWN)))).all()
    by_email = {user.email.lower(): user for user in users if user.email}
    names: dict[str, list[UserRecord]] = {}
    for user in users:
        names.setdefault(user.name.strip().lower(), []).append(user)
    partner = body.section in (workspace.PARTNER,)
    in_partnerships = {user.id for user in users if workspace.CAPABILITY in await capabilities_for(session, user.role, user.id)} if partner else set()
    team = await workspace.partnerships_team(session) if not partner else set()

    def find(text: str) -> UserRecord | None:
        key = text.strip().lower()
        return by_email.get(key) or (names[key][0] if len(names.get(key, [])) == 1 else None)

    def usable(user: UserRecord, seat: str) -> str | None:
        if partner:
            return None if user.id in in_partnerships else f"{user.name} doesn't work in Partnerships"
        if seat == "AE":
            return f"{user.name} can't be an AE" if user.role not in deal_owners.AE_ROLES else f"{user.name} works in Partnerships, not Sales" if user.id in team else None
        return None

    found: dict[int, tuple[UserRecord | None, UserRecord | None]] = {}
    for number in sorted(wanted):
        row, line, chosen, problems = rows[number - 1], lines[number - 1], [None, None], []
        for at, (seat, text) in enumerate((("AE", row.ae), ("SDR", row.sdr))):
            if not text.strip():
                continue
            user = find(text)
            why = f"{text.strip()} isn't a user here" if user is None else usable(user, seat)
            if why:
                problems.append((seat, why))
            else:
                chosen[at] = user
        line.ae, line.sdr = (chosen[0].name if chosen[0] else ""), (chosen[1].name if chosen[1] else "")
        if problems:
            line.note = " ".join(filter(None, [line.note, f"Imported without {' or '.join(seat for seat, _ in problems)} ({'; '.join(f'{seat}: {why}' for seat, why in problems)})."]))
        found[number] = (chosen[0], chosen[1])
    return found


async def _plan(session: AsyncSession, body: SourcingImportAccountsIn, today: date) -> tuple[list[SourcingImportLine], dict[int, Passed]]:
    """Every row classified (reads only), and the gate's verdict for the ones that would be added."""
    rows = read_rows(body)
    skip = await known.build(session, today)
    gate = Gate(skip)
    queued = {
        domain: status for domain, status in (await session.execute(
            select(SourcingAccountRecord.domain, SourcingAccountRecord.status).where(SourcingAccountRecord.section == body.section, SourcingAccountRecord.is_test.is_(False))
        )).all()
    }  # fmt: skip
    lines: list[SourcingImportLine] = []
    adding: dict[int, Passed] = {}
    seen_domains: dict[str, int] = {}
    seen_names: dict[str, int] = {}
    for number, row in enumerate(rows, start=1):
        company, raw = row.company.strip(), row.domain.strip()
        base = {"row": number, "company": company, "domain": raw}
        if not company and not raw:
            lines.append(SourcingImportLine(**base, outcome="empty", note="No company name or domain."))
            continue
        raw_domain = raw.rsplit("@", 1)[-1] if "@" in raw else raw  # an email in the domain column names its company's domain
        domain = root_domain(raw_domain)
        if domain in FREE_MAIL:
            lines.append(SourcingImportLine(**base, outcome="free_mail", note="A free mail address, not a company's own domain."))
            continue
        verdict = gate.check(raw_domain, company)
        if isinstance(verdict, Dropped) and verdict.reason == "skipped_invalid":
            lines.append(SourcingImportLine(**base, outcome="invalid_domain", note="No valid company domain." if raw else "No domain: the import needs one per company."))
            continue
        if isinstance(verdict, Dropped):
            found = skip.crm_domains.get(domain) or skip.crm_names.get(normalize_name(company))
            lines.append(SourcingImportLine(**{**base, "domain": domain}, outcome="existing", matched_name=verdict.matched_name, note=f"{(found.reason if found else 'Already in the CRM')}: {verdict.matched_name or domain}."))
            continue
        if domain in queued:
            lines.append(SourcingImportLine(**{**base, "domain": domain}, outcome="already_queued", note=f"Already in this review queue ({queued[domain].replace('_', ' ')})."))
            continue
        norm = normalize_name(company)
        if domain in seen_domains or (norm and norm in seen_names):
            first = seen_domains.get(domain) or seen_names[norm]
            lines.append(SourcingImportLine(**{**base, "domain": domain}, outcome="duplicate_in_list", note=f"The same company is in row {first}."))
            continue
        seen_domains[domain] = number
        if norm:
            seen_names[norm] = number
        outcome = "returning" if verdict.returning else "near_duplicate" if verdict.possible_duplicate else "new"
        note = "Back from an expired hold: linked to its account." if verdict.returning else f"Close to {verdict.duplicate_of_name}: flagged for the reviewer." if verdict.possible_duplicate else None
        adding[number] = verdict
        lines.append(SourcingImportLine(**{**base, "domain": domain}, outcome=outcome, note=note, matched_name=verdict.duplicate_of_name if verdict.possible_duplicate else None))
    return lines, adding


def _preview(section: str, lines: list[SourcingImportLine]) -> SourcingImportPreview:
    count = lambda *kinds: sum(1 for line in lines if line.outcome in kinds)  # noqa: E731
    return SourcingImportPreview(
        rows=len(lines), will_import=count("new", "near_duplicate", "returning"), new=count("new"), near_duplicates=count("near_duplicate"), returning=count("returning"), existing=count("existing"),
        already_queued=count("already_queued"), invalid=count("invalid_domain"), free_mail=count("free_mail"), duplicates_in_list=count("duplicate_in_list"), empty=count("empty"), queue=queue_words(section), with_owners=sum(1 for line in lines if (line.ae or line.sdr) and line.outcome in ("new", "near_duplicate", "returning")), lines=lines,
    )  # fmt: skip


async def preview(session: AsyncSession, body: SourcingImportAccountsIn, today: date) -> SourcingImportPreview:
    lines, adding = await _plan(session, body, today)
    await _owners(session, body, lines, adding)
    return _preview(body.section, lines)


async def commit(session: AsyncSession, body: SourcingImportAccountsIn, actor_id: uuid.UUID, actor_name: str, now: datetime) -> SourcingImportDone:
    """Queue what the preview listed as importable, if that is still how many there are. No account, owner or send."""
    lines, adding = await _plan(session, body, now.date())
    owners = await _owners(session, body, lines, adding)
    if body.expected is not None and body.expected != len(adding):
        raise Conflict(f"The list changed: {len(adding)} companies would be imported now, not {body.expected}. Look at the preview again.")
    contexts = await past_context.build(session, {verdict.company_id for verdict in adding.values() if verdict.returning and verdict.company_id})
    section, motion = body.section, _QUEUE_MOTION[body.section]
    batch_id = str(uuid.uuid4())
    for number, verdict in adding.items():
        line = lines[number - 1]
        ae, sdr = owners.get(number, (None, None))
        research = {"source": "account_import", "imported_by": actor_name, "imported_by_id": str(actor_id), "imported_at": now.isoformat(), "import_id": batch_id, "filename": body.filename, "row": number}
        if ae:
            research["import_ae_id"] = str(ae.id)  # applied when the reviewer approves it (import_owners.py)
        if sdr:
            research["import_sdr_id"] = str(sdr.id)
        if section == "sales":
            research[_PLACEHOLDER] = motion
        session.add(SourcingAccountRecord(
            id=uuid.uuid4(), section=section, motion=motion, domain=verdict.domain, company_name=line.company or verdict.domain, status="pending_review", channel=CHANNEL, source_id=SOURCE_ID,
            company_id=verdict.company_id, possible_duplicate=verdict.possible_duplicate, duplicate_of_id=verdict.duplicate_of_id, duplicate_of_name=verdict.duplicate_of_name,
            past_context=contexts.get(verdict.company_id) if verdict.returning else None, research=research, research_history=[], review_loop_state="none", assigned_sdr_id=sdr.id if sdr else None,
            routing_notes=[{"reason": f"Imported by {actor_name}" + (f" from {body.filename}" if body.filename else "") + ". " + (f"Owners from the file: {' and '.join(filter(None, [f'AE {ae.name}' if ae else '', f'SDR {sdr.name}' if sdr else '']))}. " if ae or sdr else "") + "No CRM account yet; approving makes it.", "routed_from": "account_import", "at": now.isoformat()}],
            created_at=now, updated_at=now,
        ))  # fmt: skip
    await session.commit()
    return SourcingImportDone(imported=len(adding), skipped=len(lines) - len(adding), queue=queue_words(section))


async def link_on_approval(session: AsyncSession, row: SourcingAccountRecord, now: datetime) -> None:
    """The reviewer approved an imported row: make the account (or find the one a domain has). Never blocks the approval."""
    if row.company_id:
        return
    row_id, domain, name, who = row.id, row.domain, row.company_name, (row.research or {}).get("imported_by") or "Account import"
    try:
        async with session.begin_nested():
            account_id = (await repo.find_by_domains(session, [domain])).get(domain)
            if account_id is None:
                batch = SourcingBatch(filename="Account import", status="completed", total_rows=1, processed_rows=1, created_companies=1, meta={"source": "account_import"}, created_by_name=who, created_at=now, updated_at=now)  # fmt: skip
                session.add(batch)
                await session.flush()
                account = AccountRecord(id=uuid.uuid4(), name=name, domain=domain, sourcing_batch_id=batch.id, created_by_name=who, events=[], use_case=[], created_at=now, updated_at=now)  # fmt: skip
                session.add(account)
                await session.flush()
                account_id = account.id
            row.company_id = account_id
    except Exception:  # noqa: BLE001 - making the account must never undo the reviewer's decision
        log.warning("import row %s: making its account failed", row_id, exc_info=True)
    await session.flush()
    await session.refresh(row)  # the savepoint expires what it touched; the caller reads the row next
