"""Fields & options: every workspace picklist, and the rules for changing one.

Values are the identity of an option: records store them, so an admin renames
the label, never the value. A field the classic app still validates (``fixed``)
keeps its exact set of values. Only the flags a field's groups describe can be
switched; any other flag stays as the code set it, so behaviour the legacy app
enforces can't drift from it.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.admin.schemas import FieldRead, FlagGroupRead
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.picklists import FieldMeta, PicklistOption, PicklistRow, defaults, options, registered
from gtm.platform.schemas import PersonRef

MAX_LABEL, MAX_HINT, MAX_OPTIONS = 120, 4000, 200


def _meta(entity: str, field: str) -> FieldMeta:
    meta = registered().get((entity, field))
    if meta is None:
        raise NotFound("There's no such field.")
    return meta


async def read(session: AsyncSession, entity: str, field: str) -> FieldRead:
    meta = _meta(entity, field)
    row = await session.get(PicklistRow, (entity, field))
    editor = await session.get(UserRecord, row.updated_by_id) if row and row.updated_by_id else None
    return FieldRead(
        entity=entity, field=field, title=meta.title, description=meta.description, fixed=meta.fixed, template=meta.template,
        values_from_label=meta.values_from_label, section=meta.section,
        groups=[FlagGroupRead(title=g.title, flags=g.flags, help=g.help, single=g.single, none=g.none, one_option=g.one_option) for g in meta.groups],
        options=await options(session, entity, field), defaults=defaults(entity, field), customized=row is not None,
        updated_at=row.updated_at if row else None, updated_by=PersonRef(id=editor.id, name=editor.name) if editor else None,
    )  # fmt: skip


async def read_all(session: AsyncSession) -> list[FieldRead]:
    return [await read(session, entity, field) for entity, field in sorted(registered())]


def _value_for(label: str, meta: FieldMeta, taken: set[str]) -> str:
    base = label if meta.values_from_label else re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "option"
    value, n = base, 2
    while value in taken:
        value, n = f"{base}{' ' if meta.values_from_label else '_'}{n}", n + 1
    return value


def clean(meta: FieldMeta, current: list[PicklistOption], incoming: list[PicklistOption]) -> list[PicklistOption]:
    """The list as it will be stored, or Unprocessable saying what's wrong in words an admin can act on."""
    if not incoming:
        raise Unprocessable("Keep at least one option.")
    if len(incoming) > MAX_OPTIONS:
        raise Unprocessable(f"A field can have at most {MAX_OPTIONS} options.")
    before = {option.value: option for option in current}
    editable = {flag for group in meta.groups for flag in group.flags}
    taken: set[str] = set()
    cleaned: list[PicklistOption] = []
    for option in incoming:
        label = option.label.strip()
        if not label:
            raise Unprocessable("Every option needs a name.")
        if len(label) > MAX_LABEL or len(option.hint or "") > MAX_HINT:
            raise Unprocessable(f"“{label[:40]}” is too long.")
        value = option.value.strip()
        if not value or value not in before:
            if meta.fixed:
                raise Unprocessable("This field can't take new options yet: the CRM's rules still check its exact values.")
            value = value if value and value not in taken else _value_for(label, meta, taken | set(before))
        if value in taken:
            raise Unprocessable(f"“{label}” is in the list twice.")
        taken.add(value)
        # Flags no group describes stay exactly as they were.
        kept = {flag: on for flag, on in (before[value].flags if value in before else {}).items() if flag not in editable and on}
        chosen = {flag: True for flag, on in option.flags.items() if on and flag in editable}
        for group in meta.groups:
            if group.single and len(chosen.keys() & group.flags.keys()) > 1:
                raise Unprocessable(f"“{label}” can have only one “{group.title}”.")
        cleaned.append(PicklistOption(value=value, label=label, color=option.color, hint=(option.hint or "").strip() or None, flags=kept | chosen))
    if meta.fixed and taken != set(before):
        raise Unprocessable("This field's options can't be removed: the CRM's rules still check its exact values.")
    for group in meta.groups:
        if group.one_option:
            for flag, name in group.flags.items():
                if sum(1 for option in cleaned if option.flags.get(flag)) > 1:
                    raise Unprocessable(f"Only one option can be “{name}”.")
    return cleaned


async def save(session: AsyncSession, entity: str, field: str, incoming: list[PicklistOption], actor_id: uuid.UUID) -> FieldRead:
    meta = _meta(entity, field)
    cleaned = clean(meta, await options(session, entity, field), incoming)
    row = await session.get(PicklistRow, (entity, field))
    stored = [option.model_dump() for option in cleaned]
    now = datetime.now(timezone.utc)
    if row is None:
        session.add(PicklistRow(entity=entity, field=field, options=stored, updated_by_id=actor_id, updated_at=now))
    else:
        row.options, row.updated_by_id, row.updated_at = stored, actor_id, now
    await session.commit()
    return await read(session, entity, field)


async def reset(session: AsyncSession, entity: str, field: str) -> FieldRead:
    _meta(entity, field)
    row = await session.get(PicklistRow, (entity, field))
    if row is not None:
        await session.delete(row)
        await session.commit()
    return await read(session, entity, field)
