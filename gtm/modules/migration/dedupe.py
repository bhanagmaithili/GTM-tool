"""M3 (spec 31.5): one record per person.

The survivor is whoever has the most activities, then the oldest. Everything pointing at the others moves across, found from the
database's own foreign keys so a new table can't be missed, and each removed record stays whole in the journal so Undo restores it.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration import journal
from gtm.modules.migration.matching import Person, is_shared
from gtm.modules.migration.models import MigrationBatchRecord
from gtm.modules.prospect_runs.payload import DO_NOT_REACH
from gtm.modules.sequences.rules import contact_stop
from gtm.modules.sourcing.names import root_domain

LARGEST_SHOWN = 20
CONFLICTS_KEY = "migration_conflicts"
_KEEP = frozenset({"id", "company_id", "created_at", "updated_at", "version", "merged_from", "migration_batch_id", "past_companies", "enrichment_data", "events", "do_not_contact", "do_not_contact_reason", "do_not_contact_at", "email_verified"})
_COUNTERS = frozenset({"email_open_count", "email_click_count", "instantly_open_baseline", "instantly_click_baseline"})
_UNKNOWN_IS_BLANK = frozenset({"email_status", "phone_status"})
_DISAGREE = ("first_name", "last_name", "email", "phone", "title", "linkedin_url")
# Tables that hold a contact without a foreign key.
_UNLINKED = (("contact_audit_log", "contact_id"), ("inbound_leads", "prospect_id"))
_POLYMORPHIC = ("tasks", "assignment_updates", "studio_run_log")
_FOREIGN_KEYS = text(
    """
    SELECT c.conrelid::regclass::text AS table_name, a.attname AS column_name
    FROM pg_constraint c JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
    WHERE c.contype = 'f' AND c.confrelid = 'contacts'::regclass AND array_length(c.conkey, 1) = 1
    """
)
_KEYS = text(
    """
    SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
    WHERE i.indrelid = CAST(:table AS regclass) AND i.indisprimary
    """
)


@dataclass
class Plan:
    total: int = 0
    groups: list[list[Person]] = field(default_factory=list)
    shared: list[str] = field(default_factory=list)
    kept_apart: int = 0

    @property
    def would_merge(self) -> int:
        return sum(len(group) - 1 for group in self.groups)

    @property
    def job_moves(self) -> int:
        return sum(1 for group in self.groups if len({person.company_id for person in group if person.company_id}) > 1)

    @property
    def largest(self) -> int:
        return max((len(group) for group in self.groups), default=0)

    @property
    def across_domains(self) -> list[list[Person]]:
        return [group for group in self.groups if crosses_domains(group)]

    def report(self) -> dict[str, Any]:
        biggest = sorted(self.groups, key=len, reverse=True)[:LARGEST_SHOWN]
        return {
            "contacts_before": self.total, "contacts_after": self.total - self.would_merge, "merged_groups": len(self.groups), "would_merge": self.would_merge, "job_moves": self.job_moves,
            "kept_apart_same_name": self.kept_apart, "shared_addresses": len(self.shared), "shared_list": self.shared[:50],
            "across_domains": len(self.across_domains), "across_domains_list": [{"size": len(group), "who": survivor_of(group).label, "domains": sorted({root_domain(person.domain) or "" for person in group} - {""})[:6], "emails": sorted({person.email_address for person in group if person.email_address})[:6]} for group in self.across_domains[:LARGEST_SHOWN]],
            "largest_groups": [{"size": len(group), "who": survivor_of(group).label, "emails": sorted({person.email_address for person in group if person.email_address})[:6]} for group in biggest],
        }  # fmt: skip

    def stop_reason(self, percent: int, group_limit: int, *, cross_domain: bool = True) -> str | None:
        share = 100 * self.would_merge / self.total if self.total else 0
        if share > percent:
            return f"This batch would merge away {share:.0f}% of its contacts ({self.would_merge} of {self.total}), over the {percent}% line. Check the report, change the line if it's right, then resume."
        if self.largest > group_limit:
            return f"One merge group has {self.largest} records, over the line of {group_limit}. Check the report, change the line if it's right, then resume."
        crossing = self.across_domains
        if crossing and cross_domain:
            return f"{len(crossing)} merge {'group crosses' if len(crossing) == 1 else 'groups cross'} company domains with no matching LinkedIn link. Check the report. To carry on without merging them, turn this stop off, then resume."
        return None


def crosses_domains(group: list[Person]) -> bool:
    """More than one company domain in a group, and no LinkedIn profile joining them all. An email alone doesn't make two companies' records one person."""
    domains: dict[str, set[str]] = {}
    for person in group:
        domain = root_domain(person.domain)
        if domain:
            domains.setdefault(domain, set()).update({person.slug} if person.slug else set())
    joined: list[set[str]] = []
    for slugs in domains.values():
        touching = [known for known in joined if known & slugs]
        merged = set(slugs).union(*touching) if touching else set(slugs)
        joined = [known for known in joined if known not in touching] + [merged]
    return len(domains) > 1 and len(joined) > 1


def plan_from(people: list[Person]) -> Plan:
    parent = {person.id: person.id for person in people}
    slugs: dict[uuid.UUID, set[str]] = {person.id: ({person.slug} if person.slug else set()) for person in people}

    def root(item: uuid.UUID) -> uuid.UUID:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def join(first: uuid.UUID, second: uuid.UUID) -> bool:
        one, other = root(first), root(second)
        if one == other:
            return True
        # Joining through a name or an address never makes one person of two LinkedIn profiles (decision 7 in the plan).
        if slugs[one] and slugs[other] and slugs[one] != slugs[other]:
            return False
        parent[other] = one
        slugs[one] |= slugs[other]
        return True

    plan = Plan(total=len(people))
    by_slug: dict[str, uuid.UUID] = {}
    by_email: dict[str, uuid.UUID] = {}
    by_name: dict[tuple[str, str], uuid.UUID] = {}
    shared: set[str] = set()
    for person in people:
        if person.slug:
            join(by_slug.setdefault(person.slug, person.id), person.id)
    for person in people:
        address = person.email_address
        if address and is_shared(address):
            shared.add(address)
        elif address:
            join(by_email.setdefault(address, person.id), person.id)
    for person in people:
        if person.name and person.place:
            key = (person.name, person.place)
            if not join(by_name.setdefault(key, person.id), person.id):
                plan.kept_apart += 1
    grouped: dict[uuid.UUID, list[Person]] = {}
    for person in people:
        grouped.setdefault(root(person.id), []).append(person)
    plan.groups = [group for group in grouped.values() if len(group) > 1]
    plan.shared = sorted(shared)
    return plan


def survivor_of(group: list[Person]) -> Person:
    return min(group, key=lambda person: (-person.activities, person.created_at or datetime.max, str(person.id)))


async def references(session: AsyncSession) -> list[tuple[str, str, tuple[str, ...]]]:
    """Every (table, column, primary key) that points at a contact."""
    linked = [(row.table_name, row.column_name) for row in (await session.execute(_FOREIGN_KEYS)).all()]
    for table, column in _UNLINKED:
        exists = await session.scalar(text("SELECT to_regclass(:table)"), {"table": table})
        if exists is not None and (table, column) not in linked:
            linked.append((table, column))
    found = []
    for table, column in linked:
        pk = tuple(row[0] for row in (await session.execute(_KEYS, {"table": table})).all())
        if pk:
            found.append((journal.checked_name(table), journal.checked_name(column), pk))
    return found


async def _move_row(session: AsyncSession, batch: MigrationBatchRecord, table: str, column: str, pk: tuple[str, ...], key: dict[str, Any], survivor: uuid.UUID, now: datetime) -> None:
    if column in pk:
        # The key itself changes, so it goes and comes back rather than being updated: Undo finds each by the key it had.
        whole = await journal.read_row(session, table, key)
        moved = {**whole, column: str(survivor)}
        taken = await journal.read_row(session, table, {name: moved[name] for name in pk})
        await journal.delete_row(session, batch, table, key, now)
        if taken is None:
            await journal.insert_row(session, batch, table, moved, pk=pk, now=now)
        return
    try:
        async with session.begin_nested():
            await journal.update_row(session, batch, table, key, {column: str(survivor)}, now)
    except IntegrityError:
        if table == "enrollments":
            # One open enrollment per person: the survivor's carries on, and this one's history still moves across.
            await journal.update_row(session, batch, table, key, {"status": "stopped", column: str(survivor)}, now)
        else:
            await journal.delete_row(session, batch, table, key, now)


async def _move_references(session: AsyncSession, batch: MigrationBatchRecord, refs: list[tuple[str, str, tuple[str, ...]]], loser: uuid.UUID, survivor: uuid.UUID, now: datetime) -> int:
    moved = 0
    for table, column, pk in refs:
        names = ", ".join(pk)
        rows = (await session.execute(text(f"SELECT {names} FROM {table} WHERE {column} = :id"), {"id": loser})).mappings().all()  # noqa: S608
        for row in rows:
            await _move_row(session, batch, table, column, pk, dict(row), survivor, now)
            moved += 1
    for table in _POLYMORPHIC:
        rows = (await session.execute(text(f"SELECT id FROM {table} WHERE entity_type IN ('contact', 'prospect') AND entity_id = :id"), {"id": loser})).all()  # noqa: S608
        for row in rows:
            await journal.update_row(session, batch, table, {"id": row[0]}, {"entity_id": str(survivor)}, now)
            moved += 1
    return moved


def _blank(name: str, value: Any) -> bool:
    if value in (None, "", [], {}):
        return True
    return (name in _COUNTERS and value == 0) or (name in _UNKNOWN_IS_BLANK and value == "unknown")


def combined(survivor: dict[str, Any], others: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Blanks filled from the others, and anything that disagrees written down instead of overwritten (spec 31.1)."""
    changes: dict[str, Any] = {}
    conflicts = list((survivor.get("enrichment_data") or {}).get(CONFLICTS_KEY) or [])
    extras: dict[str, Any] = {}
    merged = list(survivor.get("merged_from") or [])
    events = list(survivor.get("events") or [])
    for other in others:
        for name, value in other.items():
            if name not in _KEEP and not _blank(name, value) and _blank(name, changes.get(name, survivor.get(name))):
                changes[name] = value
        for name in _DISAGREE:
            mine, theirs = changes.get(name, survivor.get(name)), other.get(name)
            if mine and theirs and str(mine).strip().lower() != str(theirs).strip().lower():
                conflicts.append({"field": name, "value": theirs, "from_contact": str(other["id"]), "at": now.isoformat()})
        for name, value in (other.get("enrichment_data") or {}).items():
            if name != CONFLICTS_KEY and name not in (survivor.get("enrichment_data") or {}):
                extras.setdefault(name, value)
        events.extend(event for event in (other.get("events") or []) if event not in events)
        merged.append({"id": str(other["id"]), "name": " ".join(part for part in (other.get("first_name"), other.get("last_name")) if part), "email": other.get("email"), "linkedin_url": other.get("linkedin_url"), "company_id": other.get("company_id"), "merged_at": now.isoformat()})
        # Being asked not to be contacted survives a merge, whichever record it was on.
        if not survivor.get("do_not_contact") and "do_not_contact" not in changes and contact_stop(SimpleNamespace(**other)) in DO_NOT_REACH:
            changes.update(do_not_contact=True, do_not_contact_reason=other.get("do_not_contact_reason") or "A record merged into this one asked not to be contacted.", do_not_contact_at=other.get("do_not_contact_at") or now.isoformat())
    changes["merged_from"] = merged
    if events != list(survivor.get("events") or []):
        changes["events"] = events
    if conflicts or extras:
        changes["enrichment_data"] = {**extras, **(survivor.get("enrichment_data") or {}), **({CONFLICTS_KEY: conflicts} if conflicts else {})}
    return changes


async def _company(session: AsyncSession, company_id: Any) -> dict[str, Any] | None:
    row = (await session.execute(text("SELECT id, name, domain FROM companies WHERE id = :id"), {"id": company_id})).mappings().first()
    return dict(row) if row else None


async def _worth_telling_intent(session: AsyncSession, company_id: Any) -> bool:
    """A client, or a deal still going (spec 31.5)."""
    closed = text("SELECT 1 FROM deals WHERE company_id = :id AND deleted_at IS NULL AND stage NOT IN ('closed_lost', 'not_a_fit', 'churned', 'cold', 'on_hold', 'nurture', 'closed', 'reprospect') LIMIT 1")
    return await session.scalar(closed, {"id": company_id}) is not None


async def _moved_jobs(session: AsyncSession, batch: MigrationBatchRecord, group: list[Person], survivor_row: dict[str, Any], label: str, now: datetime) -> dict[str, Any]:
    """Same profile, different company: one person who moved. They stay at the newest source's company, and the old one is remembered."""
    companies = {person.company_id for person in group if person.company_id}
    if len(companies) < 2:
        return {}
    newest = max((person for person in group if person.company_id), key=lambda person: person.updated_at or person.created_at or datetime.min)
    past = list(survivor_row.get("past_companies") or [])
    current = await _company(session, newest.company_id)
    for company_id in companies - {newest.company_id}:
        old = await _company(session, company_id)
        if old is None:
            continue
        past.append({"company_id": str(company_id), "name": old["name"], "domain": old["domain"], "until": now.date().isoformat()})
        if current is not None and await _worth_telling_intent(session, company_id):
            await journal.insert_row(session, batch, "intent_signal", {
                "id": str(uuid.uuid4()), "source": "migration", "polarity": "positive", "type": "champion_moved", "is_trigger": False, "created_at": now.isoformat(), "date": now.date().isoformat(),
                "domain": root_domain(current["domain"]) or None, "company_id": str(current["id"]), "contact_id": str(survivor_row["id"]), "person": label, "title": survivor_row.get("title"), "detail": f"{label} was at {old['name']} and is now at {current['name']}.",
            }, now=now)  # fmt: skip
    changes: dict[str, Any] = {"past_companies": past}
    if str(newest.company_id) != str(survivor_row.get("company_id")):
        changes["company_id"] = str(newest.company_id)
    return changes


async def merge_group(session: AsyncSession, batch: MigrationBatchRecord, group: list[Person], refs: list[tuple[str, str, tuple[str, ...]]], now: datetime) -> int:
    """Merge one group. The survivor changes last, as its new email may be one a record about to go still holds."""
    survivor = survivor_of(group)
    losers = [person for person in group if person.id != survivor.id]
    row = await journal.read_row(session, "contacts", {"id": str(survivor.id)})
    others = [other for other in [await journal.read_row(session, "contacts", {"id": str(person.id)}) for person in losers] if other]
    if row is None or not others:
        return 0
    changes = combined(row, others, now)
    changes.update(await _moved_jobs(session, batch, group, row, survivor.label, now))
    for loser in losers:
        await _move_references(session, batch, refs, loser.id, survivor.id, now)
        await journal.delete_row(session, batch, "contacts", {"id": str(loser.id)}, now)
    changes.update(migration_batch_id=str(batch.id), updated_at=now.isoformat(), version=(row.get("version") or 0) + 1)
    await journal.update_row(session, batch, "contacts", {"id": str(survivor.id)}, changes, now)
    return len(others)
