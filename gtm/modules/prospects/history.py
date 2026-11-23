"""A prospect's history: who added, changed or deleted it, and when, from both logs that record it.

- ``audit_log`` (gtm.platform.audit): a trigger on ``contacts`` records every insert, change and
  delete from any writer (these screens, the classic API, jobs, scripts), naming the person when the
  writer bound one. From the moment it covers a prospect it misses nothing, so from then on it is
  the record of truth.
- ``contact_audit_log`` (main's activity log, see ``activity_log``): classic ORM writes only, but with
  how each was made ("via"), notes, and one backfilled "Added" per prospect that predates it.

Main's entries stand on their own only where audit_log can't speak: the backfilled add of a prospect
whose creation audit_log never saw, changes made before audit_log covered the prospect, and notes.
A change both logs recorded is one entry, audit_log's, with main's "via" (and its actor when
audit_log has none). The two rows pair exactly: main's is written by mapper events inside the flush
and audit_log's by the trigger inside the statement, so both carry the ``xmin`` of one transaction.
A restored dump reassigns xmin, so a pair must also lie within an hour, which no single change spans.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import cast, literal, literal_column, or_, select
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TEXT
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects import activity_log
from gtm.modules.prospects.activity_log import ActivityLogRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.schemas import DeletedProspect, ProspectHistoryEntry
from gtm.platform.audit import AuditEntry
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

LIMIT = 200
_TX = literal_column("audit_log.xmin::text")
_SAME_CHANGE = timedelta(hours=1)
# Owner slots are ids in audit_log; history shows the people's names, as main's log stores them.
_PERSON_FIELDS = ("assigned_to_id", "sdr_id")
# Bookkeeping the record already shows elsewhere, or that only mirrors another field.
_UNLISTED_FIELDS = {"enriched_at", "sdr_name", "assigned_rep_email", "sdr_assigned_at", "assigned_at", "call_last_at", "linkedin_last_at"}
_BATCH_HINT = "(uploaded the batch file"
_GONE = "This prospect doesn't exist or was deleted."


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _uuid(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


def _who(users: dict[uuid.UUID, UserRecord], actor_id: uuid.UUID | None, name: str | None = None) -> tuple[PersonRef | None, str | None]:
    """A teammate to link, else the name the log kept. Main's log says "System" for a job: no one."""
    user = users.get(actor_id) if actor_id else None
    if user is not None:
        return PersonRef(id=user.id, name=user.name), None
    if actor_id is None and name == "System":
        return None, None
    return None, name or None


def _backfill_detail(summary: str | None) -> str | None:
    """How migration 154 worked out a backfilled add's uploader, from the summary it wrote:
    'Added by Ana (uploaded the batch file "x.csv" this account came in with)'."""
    text = summary or ""
    if _BATCH_HINT not in text or not text.endswith(")"):
        return None
    return f"Going by who {text[text.index(_BATCH_HINT) + 1 : -1]}."


def _split(changes: dict[str, dict[str, Any]], base: dict[str, Any]) -> list[ProspectHistoryEntry]:
    """A status move is its own entry, with its reason; every other field is one "changed" entry."""
    changes = {field: change for field, change in changes.items() if field not in _UNLISTED_FIELDS}
    entries = []
    if "account_status" in changes:
        reason = (changes.pop("account_status_reason", None) or {}).get("to")
        status = {"account_status": changes.pop("account_status")}
        entries.append(ProspectHistoryEntry(**base, kind="status", changes=status, reason=reason))
    if changes:
        entries.append(ProspectHistoryEntry(**base, kind="changed", changes=changes))
    return entries


def _from_audit(row: AuditEntry, base: dict[str, Any], users: dict, accounts: dict) -> list[ProspectHistoryEntry]:
    if row.action != "update":
        return [ProspectHistoryEntry(**base, kind="created" if row.action == "insert" else "deleted")]
    changes = {field: dict(change) for field, change in (row.changes or {}).items()}
    for field in _PERSON_FIELDS:
        if field in changes:
            changes[field] = {side: getattr(users.get(_uuid(v)), "name", None) for side, v in changes[field].items()}
    if "company_id" in changes:
        changes["company_id"] = {side: accounts.get(_uuid(v), "a deleted account") if v else None for side, v in changes["company_id"].items()}
    return _split(changes, base)


def _from_log(record: ActivityLogRecord, base: dict[str, Any]) -> list[ProspectHistoryEntry]:
    if record.action == "note":
        return [ProspectHistoryEntry(**base, kind="note", note=record.summary)]
    if record.action == "added":
        detail = _backfill_detail(record.summary) if record.via == "backfill" else None
        return [ProspectHistoryEntry(**base, kind="created", note=detail)]
    if record.action == "deleted":
        return [ProspectHistoryEntry(**base, kind="deleted")]
    items = record.changes if isinstance(record.changes, list) else []
    changes = {str(c["field"]): {"from": c.get("from"), "to": c.get("to")} for c in items if isinstance(c, dict) and c.get("field")}
    return _split(changes, base)


def _shows_something():
    """An update that touched only bookkeeping fields shows nothing; left out, such updates (a call webhook's
    call_last_at) can't fill the page and push real entries off it."""
    hidden = literal(sorted(_UNLISTED_FIELDS), ARRAY(TEXT))
    return or_(AuditEntry.action != "update", AuditEntry.changes.op("-")(hidden) != cast(literal("{}"), JSONB))


async def _audit_rows(session: AsyncSession, prospect_id: uuid.UUID, limit: int) -> list[tuple[AuditEntry, str]]:
    rows = await session.execute(
        select(AuditEntry, _TX)
        .where(AuditEntry.table_name == "contacts", AuditEntry.row_id == prospect_id, _shows_something())
        .order_by(AuditEntry.occurred_at.desc(), AuditEntry.id.desc())
        .limit(limit)
    )
    return [(row, tx) for row, tx in rows.all()]


async def _first_audit(session: AsyncSession, prospect_id: uuid.UUID) -> tuple[AuditEntry, str] | None:
    """Where audit_log starts for the prospect: an insert if it saw the prospect being added."""
    row = (await session.execute(
        select(AuditEntry, _TX)
        .where(AuditEntry.table_name == "contacts", AuditEntry.row_id == prospect_id)
        .order_by(AuditEntry.occurred_at, AuditEntry.id)
        .limit(1)
    )).first()  # fmt: skip
    return (row[0], row[1]) if row else None


async def _names(session: AsyncSession, audited: list[tuple[AuditEntry, str]], logged: list[tuple[ActivityLogRecord, str]]):
    people = {row.actor_id for row, _ in audited if row.actor_id} | {record.actor_id for record, _ in logged if record.actor_id}
    accounts: set[uuid.UUID] = set()
    for row, _ in audited:
        changes = row.changes or {}
        people |= {u for field in _PERSON_FIELDS for u in map(_uuid, (changes.get(field) or {}).values()) if u}
        accounts |= {a for a in map(_uuid, (changes.get("company_id") or {}).values()) if a}
    users = {u.id: u for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(people)))} if people else {}
    names = select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_(accounts))
    return users, (dict((await session.execute(names)).all()) if accounts else {})


async def get_history(session: AsyncSession, prospect_id: uuid.UUID, *, limit: int = LIMIT) -> list[ProspectHistoryEntry]:
    """Newest first. Deleted prospects included: both logs outlive the row."""
    audited = await _audit_rows(session, prospect_id, limit)
    page = await activity_log.for_prospect(session, prospect_id, limit=limit)
    paged = {record.id for record, _ in page}
    logged = page + [(record, tx) for record, tx in await activity_log.kept_whole(session, prospect_id) if record.id not in paged]
    start = await _first_audit(session, prospect_id)
    first = start[0] if start else None
    # A full page of either log ends where that log's page ends; older entries of the other would leave a gap.
    cutoffs = [rows[-1] for rows in ([r.occurred_at for r, _ in audited], [_aware(r.created_at) for r, _ in page]) if len(rows) == limit]
    if start is not None and first.action == "insert" and all(row.id != first.id for row, _ in audited):
        audited.append(start)  # the prospect's creation, however far back
    users, accounts = await _names(session, audited, logged)

    def near(record: ActivityLogRecord, at: datetime) -> bool:
        return abs(_aware(record.created_at) - at) <= _SAME_CHANGE

    # Rows of one transaction in both logs are one change.
    by_tx: dict[str, list[ActivityLogRecord]] = {}
    for record, tx in logged:
        if record.action != "note" and record.via != "backfill":
            by_tx.setdefault(tx, []).append(record)
    times: dict[str, list[datetime]] = {}
    for row, tx in audited:
        times.setdefault(tx, []).append(row.occurred_at)

    entries: list[ProspectHistoryEntry] = []
    for row, tx in audited:
        match = next((record for record in by_tx.get(tx, ()) if near(record, row.occurred_at)), None)
        actor, name = _who(users, row.actor_id)
        if actor is None and match is not None:
            actor, name = _who(users, match.actor_id, match.actor_name)
        base = {"occurred_at": row.occurred_at, "actor": actor, "actor_name": name, "via": match.via if match else None}
        entries += _from_audit(row, base, users, accounts)

    creation_shown = first is not None and first.action == "insert"
    for record, tx in logged:
        if record.action != "note":
            if any(near(record, at) for at in times.get(tx, ())):
                continue  # audit_log's entry for the same change says it, with this row's "via"
            if record.action == "added":
                if creation_shown:
                    continue  # audit_log saw the prospect added; the backfill would say it twice
                creation_shown = True
            elif first is not None and _aware(record.created_at) >= first.occurred_at:
                continue  # audit_log covered the prospect by then, so the change is there
        actor, name = _who(users, record.actor_id, record.actor_name)
        entries += _from_log(record, {"occurred_at": _aware(record.created_at), "actor": actor, "actor_name": name, "via": record.via})

    # The prospect's creation and its notes stay whatever their age.
    entries.sort(key=lambda entry: entry.occurred_at, reverse=True)
    lasting = [entry for entry in entries if entry.kind in ("created", "note")]
    recent = [entry for entry in entries if not cutoffs or entry.occurred_at >= max(cutoffs)][:limit]
    return sorted({id(entry): entry for entry in recent + lasting}.values(), key=lambda entry: entry.occurred_at, reverse=True)


async def history_for(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID) -> list[ProspectHistoryEntry]:
    """Anyone reads a live prospect's history; a deleted one's (from Settings → Trash) is for admins."""
    live = await session.scalar(select(ProspectRecord.id).where(ProspectRecord.id == prospect_id))
    if live is None and not actor.is_admin:
        raise NotFound(_GONE)
    entries = await get_history(session, prospect_id)
    if live is None and not entries:
        raise NotFound(_GONE)
    return entries


async def deleted_prospects(session: AsyncSession, actor: Actor, q: str | None, *, limit: int = LIMIT) -> list[DeletedProspect]:
    """Prospects are deleted for good; main's log names each one, its account, and who deleted it."""
    if not actor.is_admin:
        raise Forbidden("Only admins can see deleted prospects.")
    rows = await activity_log.deleted(session, q=q, limit=limit)
    people = {record.actor_id for record, _ in rows if record.actor_id}
    users = {u.id: u for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(people)))} if people else {}
    out = []
    for record, account in rows:
        by, name = _who(users, record.actor_id, record.actor_name)
        out.append(DeletedProspect(
            id=record.contact_id, name=record.contact_name, account_name=account, actor=by, actor_name=name,
            via=record.via, deleted_at=_aware(record.created_at),
        ))  # fmt: skip
    return out
