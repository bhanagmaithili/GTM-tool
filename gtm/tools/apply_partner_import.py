"""Partnerships initial migration (Rakesh, 10 Nov): the dry run against the real CRM, the apply, and the undo. Partnerships rows only.

    python -m gtm.tools.apply_partner_import SHEET.xlsx --by rakesh@beacon.li --out REPORT.xlsx                 # DRY RUN: reads the CRM, writes the report, changes nothing
    python -m gtm.tools.apply_partner_import SHEET.xlsx --by rakesh@beacon.li --out REPORT.xlsx --apply          # write it, with a journal
    python -m gtm.tools.apply_partner_import --undo JOURNAL.jsonl --by rakesh@beacon.li                           # reverse a run

The sheet is the filled template (Partners, Contacts, Deals, Activities). Each partner is done in its own transaction, so one that can't be done doesn't hold back
the rest, and running it again changes nothing already done. What exists is merged into, never duplicated: a partner by domain, a contact by email or LinkedIn
(or the same name at the partner), a deal by partner and name. An existing value is never overwritten; only empty fields are filled. No Sales row is touched and
nothing is sent: no email, no campaign, no task. Every row created and every field changed goes in the journal (one JSON line each), which --undo reads backwards.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from sqlalchemy import Text, column, delete, func, insert, select, table
from sqlalchemy.dialects.postgresql import UUID as PGUUID

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.accounts.service import NewAccount, create_accounts
from gtm.modules.deals import stage_notes
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.partner_import import parse, plan
from gtm.modules.partner_import.plan import Directory, norm
from gtm.modules.prospecting.sources import normalize_domain
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.persona import classify_persona
from gtm.platform import workspace
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

_activities = table("activities", column("id", PGUUID(as_uuid=True)), column("deal_id", PGUUID(as_uuid=True)), column("type"), column("source"), column("content", Text), column("created_at"), column("created_by_id", PGUUID(as_uuid=True)))

ALL = workspace.ALL_WORKSPACES
BATCH = "Partnerships migration (10 Nov)"
SOURCE = "partner_import"


class Journal:
    """One JSON line per row created or field changed; --undo reads it backwards."""

    def __init__(self, path: Path | None) -> None:
        self.file = path.open("a", encoding="utf-8") if path else None
        self.counts: Counter[str] = Counter()

    def add(self, kind: str, table: str, row_id: Any, **extra: Any) -> None:
        self.counts[f"{table} {kind}"] += 1
        if self.file:
            self.file.write(json.dumps({"kind": kind, "table": table, "id": str(row_id), "at": utc_now_naive().isoformat(), **extra}, default=str) + "\n")
            self.file.flush()


def _fill(obj: Any, values: dict[str, Any], journal: Journal, table: str) -> None:
    """Set only what is empty on the record; journal what changed."""
    before = {}
    for key, value in values.items():
        current = getattr(obj, key, None)
        if value not in (None, "", []) and current in (None, "", []):
            before[key] = current
            setattr(obj, key, value)
    if before:
        journal.add("updated", table, obj.id, before=before)


def _day(value: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _money(value: str) -> Decimal | None:
    try:
        return Decimal(value.replace(",", "").replace("$", "").strip()) if value.strip() else None
    except InvalidOperation:
        return None


async def _partner(session, d: Directory, row: parse.Row, actor: Actor, now: datetime, journal: Journal) -> uuid.UUID:
    domain = normalize_domain(row.get("domain"))
    owner = d.people.get(norm(row.get("owner")))
    sdr = d.people.get(norm(row.get("sdr"))) if row.get("sdr") else None
    company_id = d.companies.get(domain)
    if company_id is None:
        made = await create_accounts(session, actor, [NewAccount(name=row.get("name"), domain=domain, source=SOURCE, facts={})], batch_label=BATCH, qualified=True)
        company_id = made[0] if made else (await session.scalar(select(AccountRecord.id).where(func.lower(AccountRecord.domain) == domain)))
        if made:
            journal.add("created", "companies", company_id, domain=domain)
        d.companies[domain] = company_id
    await bind_actor(session, actor.user_id)
    account = await session.get(AccountRecord, company_id)
    _fill(account, {"description": row.get("notes")}, journal, "companies")
    w = await session.scalar(select(CompanyWorkspaceRecord).where(CompanyWorkspaceRecord.company_id == company_id, CompanyWorkspaceRecord.workspace == workspace.PARTNER))
    values = {"ae_id": owner.id if owner else None, "sdr_id": sdr.id if sdr else None, "tier": row.get("tier") or None, "motion": row.get("motion") or None, "source": row.get("source") or None,
              "partner_types": row.many("partner_types"), "platforms": row.many("platforms")}  # fmt: skip
    if w is None:
        w = CompanyWorkspaceRecord(id=uuid.uuid4(), company_id=company_id, workspace=workspace.PARTNER, created_by_id=actor.user_id, created_at=now, updated_at=now, **{k: v for k, v in values.items() if v})
        w.partner_types, w.platforms = w.partner_types or [], w.platforms or []
        session.add(w)
        journal.add("created", "company_workspace", w.id, company_id=str(company_id))
    else:
        _fill(w, values, journal, "company_workspace")
    d.partners[domain] = (company_id, w.ae_id)
    return company_id


async def _contact(session, row: parse.Row, company_id: uuid.UUID, ae_id, sdr_id, actor: Actor, now: datetime, journal: Journal) -> None:
    first, last = row.get("first_name"), row.get("last_name")
    email, linkedin = row.get("email").lower() or None, row.get("linkedin_url") or None
    found = None
    if email:
        found = await session.scalar(select(ProspectRecord).where(func.lower(ProspectRecord.email) == email))
    if found is None and linkedin:
        found = await session.scalar(select(ProspectRecord).where(func.lower(ProspectRecord.linkedin_url) == linkedin.lower()))
    if found is None:
        found = await session.scalar(select(ProspectRecord).where(ProspectRecord.company_id == company_id, func.lower(ProspectRecord.first_name) == first.lower(), func.lower(func.coalesce(ProspectRecord.last_name, "")) == last.lower()))
    if found is not None:
        _fill(found, {"title": row.get("title") or None, "phone": row.get("phone") or None, "email": email, "linkedin_url": linkedin}, journal, "contacts")
        return
    p = ProspectRecord(
        id=uuid.uuid4(), company_id=company_id, first_name=first, last_name=last, title=row.get("title") or None, email=email, phone=row.get("phone") or None, linkedin_url=linkedin,
        events=[], email_open_count=0, email_click_count=0, assigned_to_id=ae_id, sdr_id=sdr_id, enrichment_data={"source": SOURCE, "uploaded_by": actor.email, "uploaded_at": now.isoformat()},
        created_at=now, updated_at=now, version=1,
    )  # fmt: skip
    p.persona = classify_persona(p.title, p.seniority)
    session.add(p)
    journal.add("created", "contacts", p.id, company_id=str(company_id))


async def _deal(session, d: Directory, row: parse.Row, company_id: uuid.UUID, owner: UserRecord | None, sdr: UserRecord | None, actor: Actor, now: datetime, journal: Journal) -> DealRecord:
    name = row.get("deal_name")
    existing = await session.scalar(select(DealRecord).where(DealRecord.company_id == company_id, func.lower(DealRecord.name) == name.lower(), DealRecord.deleted_at.is_(None), DealRecord.workspace == workspace.PARTNER))
    due = _day(row.get("next_step_due")) if row.get("next_step_due") else None
    if existing is not None:
        _fill(existing, {"value": _money(row.get("value")), "close_date_est": _day(row.get("close_date")) if row.get("close_date") else None, "next_step": row.get("next_step") or None,
                         "next_step_due_at": datetime.combine(due, datetime.min.time()) if due else None, "assigned_to_id": owner.id if owner else None, "sdr_id": sdr.id if sdr else None}, journal, "deals")  # fmt: skip
        return existing
    stage = d.stages[norm(row.get("stage"))] if norm(row.get("stage")) in d.stages else d.stages[norm(row.get("stage")).removeprefix("p ")]
    data = {
        "company_id": company_id, "name": name, "pipeline_type": "deal", "workspace": workspace.PARTNER, "stage": stage, "value": _money(row.get("value")), "currency_code": "USD",
        "close_date_est": _day(row.get("close_date")) if row.get("close_date") else None, "next_step": row.get("next_step") or None,
        "next_step_due_at": datetime.combine(due, datetime.min.time()) if due else None, "next_step_updated_at": now if row.get("next_step") else None,
        "assigned_to_id": owner.id if owner else None, "sdr_id": sdr.id if sdr else None, "stage_entered_at": now, "source": SOURCE,
    }  # fmt: skip
    deal_id = uuid.uuid4()
    deal = DealRecord(id=deal_id, email_cc_alias=f"deal-{deal_id.hex[:12]}", tags=[], use_case=[], days_in_stage=0, created_at=now, updated_at=now, **{k: v for k, v in data.items() if v is not None})
    session.add(deal)
    await session.flush()
    await session.execute(insert(_activities).values(id=uuid.uuid4(), deal_id=deal.id, type="deal_created", source="system", content="Deal created by the Partnerships migration", created_by_id=actor.user_id, created_at=now))
    # Partner stages (p_*) are not on the Sales milestone map, so no company milestone is written.
    session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal.id, from_stage=None, to_stage=deal.stage, changed_by_id=actor.user_id, changed_at=now, reason=None, source="deal_created"))
    if row.get("stage_note"):
        stage_notes.add(session, deal.id, None, deal.stage, actor.user_id, stage_notes.StageNoteIn(note=row.get("stage_note"), reason_category="other", keep_watching="yes"), now)
    journal.add("created", "deals", deal.id, company_id=str(company_id), name=name)
    return deal


async def _activity(session, row: parse.Row, deal: DealRecord, actor: Actor, journal: Journal) -> bool:
    kind = plan.ACTIVITY_TYPE_OF.get(row.get("type").lower(), row.get("type").lower())
    when = datetime.combine(_day(row.get("date")), datetime.min.time())
    text = (f"{row.get('summary')}" + (f"\nFollow-up: {row.get('commitment')}" if row.get("commitment") else "") + (f" (by {row.get('commitment_due')})" if row.get("commitment_due") else ""))
    if await session.scalar(select(_activities.c.id).where(_activities.c.deal_id == deal.id, _activities.c.type == kind, _activities.c.created_at == when, _activities.c.content == text).limit(1)):
        return False
    activity_id = uuid.uuid4()
    await session.execute(insert(_activities).values(id=activity_id, deal_id=deal.id, type=kind, source="import", content=text, created_by_id=actor.user_id, created_at=when))
    journal.add("created", "activities", activity_id, deal_id=str(deal.id))
    return True


async def _by(session, email: str) -> Actor:
    user = await session.scalar(select(UserRecord).where(func.lower(UserRecord.email) == email.lower()))
    if user is None:
        raise SystemExit(f"Nobody has the email {email}.")
    return Actor(user_id=user.id, email=user.email, name=user.name, role=user.role)


async def _tags(session, result, actor: Actor, journal: Journal) -> None:
    """New tag values typed in the sheet join the partner lists (Settings > Fields & options > Partnerships)."""
    from gtm.modules.accounts.partner_vocabulary import ENTITY
    from gtm.platform import picklists

    field = {"partner_types": "partner_type", "platforms": "platforms", "tier": "tier", "motion": "motion", "source": "source"}
    for key, values in result.new_tags.items():
        have = await picklists.options(session, ENTITY, field[key])
        row = await session.get(picklists.PicklistRow, (ENTITY, field[key]))
        options = [*have, *(picklists.PicklistOption(value=v, label=v) for v in values)]
        dumped = [o.model_dump() for o in options]
        before = None if row is None else list(row.options)
        if row is None:
            session.add(picklists.PicklistRow(entity=ENTITY, field=field[key], options=dumped, updated_by_id=actor.user_id, updated_at=utc_now_naive()))
        else:
            row.options, row.updated_by_id, row.updated_at = dumped, actor.user_id, utc_now_naive()
        journal.add("updated" if before is not None else "created", "picklists", f"{ENTITY}/{field[key]}", before=before, added=values)


async def run(path: Path, by: str, out: Path | None, apply: bool, journal_path: Path | None, factory=None) -> Journal | None:
    sheets = parse.read(path.read_bytes())
    factory = factory or get_session_factory()
    async with factory() as session:
        actor = await _by(session, by)
        workspace.scope(session, workspace.PARTNER)
        d = await Directory.load(session)
        result = plan.run(sheets, d)
        session.expunge_all()  # the people stay readable after the read ends
        await session.rollback()
    report = _report(result, apply=False)
    if out:
        report.save(out)
    print(f"Dry run: errors {result.errors}, merges {len(result.merges)} (unsure {sum(bool(m.unsure) for m in result.merges)}), new tag values {sum(len(v) for v in result.new_tags.values())}")
    for t in result.tabs:
        print(f"  {t.tab}: {t.rows} rows, create {t.create}, merge {t.update}, errors {sum(i.kind == 'error' for i in t.issues)}")
    if not apply:
        print("Nothing changed (no --apply).")
        return None
    if result.errors:
        raise SystemExit("The dry run has errors, so nothing is applied. Fix the sheet first.")
    journal = Journal(journal_path)
    done: set[str] = set()
    skipped: list[str] = []
    deal_of: dict[tuple[str, str], DealRecord] = {}
    async with factory() as session:
        workspace.scope(session, workspace.PARTNER)
        await bind_actor(session, actor.user_id)
        await _tags(session, result, actor, journal)
        await session.commit()
    for row in sheets["Partners"].rows:
        domain = normalize_domain(row.get("domain"))
        if domain in done:
            continue
        done.add(domain)
        async with factory() as session:  # one partner, its people and deals, in one transaction
            workspace.scope(session, workspace.PARTNER)
            await bind_actor(session, actor.user_id)
            now = utc_now_naive()
            company_id = await _partner(session, d, row, actor, now, journal)
            w = await session.scalar(select(CompanyWorkspaceRecord).where(CompanyWorkspaceRecord.company_id == company_id, CompanyWorkspaceRecord.workspace == workspace.PARTNER))
            owner = d.people.get(norm(row.get("owner")))
            sdr = d.people.get(norm(row.get("sdr"))) if row.get("sdr") else None
            ae_id, sdr_id = (w.ae_id if w else None) or (owner.id if owner else None), (w.sdr_id if w else None) or (sdr.id if sdr else None)
            for c in [c for c in sheets["Contacts"].rows if normalize_domain(c.get("domain")) == domain]:
                await _contact(session, c, company_id, ae_id, sdr_id, actor, now, journal)
            for r in [r for r in sheets["Deals"].rows if normalize_domain(r.get("domain")) == domain]:
                if (domain, r.get("deal_name").lower()) in deal_of:
                    continue
                deal_of[(domain, r.get("deal_name").lower())] = await _deal(session, d, r, company_id, d.people.get(norm(r.get("owner"))), d.people.get(norm(r.get("sdr"))) if r.get("sdr") else None, actor, now, journal)
            for a in sheets["Activities"].rows:
                name = a.get("deal_name")
                if (domain, name.lower()) in deal_of:
                    await _activity(session, a, deal_of[(domain, name.lower())], actor, journal)
            await session.commit()
    print("Applied:", dict(journal.counts))
    for a in sheets["Activities"].rows:
        if not any(a.get("deal_name").lower() == k[1] for k in deal_of):
            skipped.append(f"Activities row {a.number}: no deal {a.get('deal_name')!r} was imported, so it was not added")
    print("\n".join(skipped) or "Every activity was added.")
    return journal


def _report(result, *, apply: bool):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Mode", "Against the CRM (read-only dry run)"])
    ws.append(["Ready (no errors)", result.ready, "Errors", result.errors])
    ws.append([])
    ws.append(["Tab", "Rows", "Would create", "Would merge into existing", "Example rows skipped", "Errors"])
    for c in ws[4]:
        c.font = Font(bold=True)
    for t in result.tabs:
        ws.append([t.tab, t.rows, t.create, t.update, t.skipped, sum(i.kind == "error" for i in t.issues)])
    ws.append([])
    ws.append(["New tag values the import would add to the lists"])
    for k, v in result.new_tags.items():
        ws.append([k, "; ".join(v)])
    m = wb.create_sheet("Merges")
    m.append(["Tab", "Sheet row", "Sheet record", "Merges into", "Matched by", "Fills (was empty)", "Stays (existing kept)", "Unsure: Rakesh to decide"])
    for c in m[1]:
        c.font = Font(bold=True)
    for x in result.merges:
        m.append([x.tab, x.row, x.what, x.into, x.basis, "\n".join(x.fills), "\n".join(x.keeps), x.unsure])
    for t in result.tabs:
        s = wb.create_sheet(t.tab[:24] + " issues")
        s.append(["Row (in sheet)", "Kind", "Message"])
        for i in t.issues:
            s.append([i.row, i.kind, i.message])
    return wb


async def undo(path: Path, by: str, factory=None) -> None:
    """Reverse a run: what it created goes (accounts and deals are marked deleted, the rest removed), what it filled goes back to empty."""
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    async with (factory or get_session_factory())() as session:
        actor = await _by(session, by)
        workspace.scope(session, workspace.PARTNER)
        await bind_actor(session, actor.user_id)
        now = utc_now_naive()
        models = {"companies": AccountRecord, "company_workspace": CompanyWorkspaceRecord, "contacts": ProspectRecord, "deals": DealRecord}
        count: Counter[str] = Counter()
        for line in reversed(lines):
            if line["table"] == "picklists":
                from gtm.platform import picklists

                entity, field = line["id"].split("/")
                row = await session.get(picklists.PicklistRow, (entity, field))
                if line["before"] is None:
                    await session.delete(row)
                else:
                    row.options = line["before"]
                count[f"picklists {line['kind']} undone"] += 1
                continue
            if line["table"] == "activities":
                await session.execute(delete(_activities).where(_activities.c.id == uuid.UUID(line["id"])))
                count[f"activities {line['kind']} undone"] += 1
                continue
            model, row_id = models[line["table"]], uuid.UUID(line["id"])
            if line["kind"] == "updated":
                obj = await session.get(model, row_id, execution_options=ALL)
                for key, value in line["before"].items():
                    setattr(obj, key, value)
            elif line["table"] in ("companies", "deals"):
                obj = await session.get(model, row_id, execution_options=ALL)
                obj.deleted_at = now
            else:
                await session.execute(delete(model).where(model.id == row_id).execution_options(**ALL))
            count[f"{line['table']} {line['kind']} undone"] += 1
        await session.commit()
    print(dict(count))
    await get_engine().dispose()


async def _cli(*a: Any) -> None:
    await run(*a)
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sheet", nargs="?", type=Path)
    parser.add_argument("--by", required=True)
    parser.add_argument("--out", type=Path, help="The dry-run report (Excel).")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--journal", type=Path, help="Default: partner-import-journal-<time>.jsonl beside the sheet.")
    parser.add_argument("--undo", type=Path, help="A journal to reverse.")
    args = parser.parse_args()
    if args.undo:
        asyncio.run(undo(args.undo, args.by))
    else:
        if args.sheet is None:
            parser.error("Give the sheet (.xlsx).")
        asyncio.run(_cli(args.sheet, args.by, args.out, args.apply, args.journal or args.sheet.with_name(f"partner-import-journal-{utc_now_naive():%Y%m%d-%H%M%S}.jsonl") if args.apply else None))
