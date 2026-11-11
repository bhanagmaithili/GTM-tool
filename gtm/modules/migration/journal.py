"""Every change a migration batch makes, written down with what it replaced, so the whole batch can be undone (spec 31.1).

Rows go through Postgres's own JSON conversion, both ways, so every column type round-trips exactly. Table and column names only ever
come from code or the database's own catalog, and are checked anyway because they can't be bound as parameters.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration.models import MigrationBatchRecord, MigrationChangeRecord
from gtm.platform.errors import Conflict, NotFound

_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")
INSERT, UPDATE, DELETE = "insert", "update", "delete"
_c = MigrationChangeRecord


def _name(value: str) -> str:
    if not _NAME.fullmatch(value):
        raise ValueError(f"{value!r} isn't a table or column name")
    return value


def checked_name(value: str) -> str:
    return _name(value)


def _dumps(value: Any) -> str:
    return json.dumps(value, default=str)


def _where(table: str, pk: dict[str, Any]) -> str:
    columns = ", ".join(_name(column) for column in pk)
    return f"({columns}) = (SELECT {columns} FROM jsonb_populate_record(NULL::{_name(table)}, CAST(:pk AS jsonb)))"


async def open_batch(session: AsyncSession, job_key: str, label: str, by: uuid.UUID | None, now: datetime) -> MigrationBatchRecord:
    batch = MigrationBatchRecord(id=uuid.uuid4(), job_key=job_key, label=label, status="open", counts={}, created_by_id=by, created_at=now)
    session.add(batch)
    await session.flush()
    return batch


def _note(session: AsyncSession, batch: MigrationBatchRecord, table: str, action: str, pk: dict[str, Any], before: dict[str, Any] | None, now: datetime) -> None:
    session.add(_c(batch_id=batch.id, table_name=table, action=action, pk=json.loads(_dumps(pk)), before=before, created_at=now))


def note_insert(session: AsyncSession, batch: MigrationBatchRecord, table: str, pk: dict[str, Any], now: datetime) -> None:
    """For a row added some other way: undoing the batch removes it."""
    _note(session, batch, _name(table), INSERT, pk, None, now)


async def read_row(session: AsyncSession, table: str, pk: dict[str, Any]) -> dict[str, Any] | None:
    return await session.scalar(text(f"SELECT to_jsonb(t) FROM {_name(table)} t WHERE {_where(table, pk)}"), {"pk": _dumps(pk)})


async def insert_row(session: AsyncSession, batch: MigrationBatchRecord, table: str, values: dict[str, Any], *, pk: tuple[str, ...] = ("id",), now: datetime) -> None:
    """Add a row. Undoing the batch removes it."""
    columns = ", ".join(_name(column) for column in values)
    await session.execute(text(f"INSERT INTO {_name(table)} ({columns}) SELECT {columns} FROM jsonb_populate_record(NULL::{table}, CAST(:row AS jsonb))"), {"row": _dumps(values)})
    _note(session, batch, table, INSERT, {column: values[column] for column in pk}, None, now)


async def update_row(session: AsyncSession, batch: MigrationBatchRecord, table: str, pk: dict[str, Any], changes: dict[str, Any], now: datetime) -> None:
    """Change these columns. Undoing the batch puts back only these, so what people have changed since on others stays."""
    if not changes:
        return
    row = await read_row(session, table, pk)
    if row is None:
        raise NotFound(f"That {table} row has gone.")
    columns = ", ".join(_name(column) for column in changes)
    await session.execute(
        text(f"UPDATE {_name(table)} SET ({columns}) = (SELECT {columns} FROM jsonb_populate_record(NULL::{table}, CAST(:row AS jsonb))) WHERE {_where(table, pk)}"),
        {"row": _dumps(changes), "pk": _dumps(pk)},
    )  # fmt: skip
    _note(session, batch, table, UPDATE, pk, {column: row.get(column) for column in changes}, now)


async def delete_row(session: AsyncSession, batch: MigrationBatchRecord, table: str, pk: dict[str, Any], now: datetime) -> None:
    """Remove a row, keeping all of it here. Undoing the batch restores it exactly."""
    row = await read_row(session, table, pk)
    if row is None:
        return
    await session.execute(text(f"DELETE FROM {_name(table)} WHERE {_where(table, pk)}"), {"pk": _dumps(pk)})
    _note(session, batch, table, DELETE, pk, row, now)


async def _writable(session: AsyncSession, table: str, row: dict[str, Any]) -> str:
    generated = set((await session.scalars(text("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = :t AND is_generated = 'ALWAYS'"), {"t": table})).all())
    return ", ".join(_name(column) for column in row if column not in generated)


async def undo(session: AsyncSession, batch_id: uuid.UUID, by: uuid.UUID | None, now: datetime) -> int:
    """Back out a batch, newest change first. A batch that's gone already says so rather than doing it twice."""
    batch = await session.get(MigrationBatchRecord, batch_id, with_for_update=True, populate_existing=True)
    if batch is None:
        raise NotFound("There's no such batch.")
    if batch.status == "undone":
        raise Conflict("This batch has already been undone.")
    changes = (await session.scalars(select(_c).where(_c.batch_id == batch_id).order_by(_c.id.desc()))).all()
    for change in changes:
        table, pk = _name(change.table_name), _dumps(change.pk)
        if change.action == INSERT:
            await session.execute(text(f"DELETE FROM {table} WHERE {_where(table, change.pk)}"), {"pk": pk})
        elif change.action == UPDATE:
            columns = ", ".join(_name(column) for column in change.before)
            await session.execute(text(f"UPDATE {table} SET ({columns}) = (SELECT {columns} FROM jsonb_populate_record(NULL::{table}, CAST(:row AS jsonb))) WHERE {_where(table, change.pk)}"), {"row": _dumps(change.before), "pk": pk})
        else:
            columns = await _writable(session, table, change.before)  # a generated column (contacts.enrichment_source) can't be inserted: the database fills it
            await session.execute(text(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM jsonb_populate_record(NULL::{table}, CAST(:row AS jsonb)) ON CONFLICT DO NOTHING"), {"row": _dumps(change.before)})
    batch.status, batch.undone_at, batch.undone_by_id = "undone", now, by
    return len(changes)
