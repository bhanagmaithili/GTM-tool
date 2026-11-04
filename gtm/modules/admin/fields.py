"""Fields & options: every workspace picklist, and the rules for changing one.

Values are the identity of an option: records store them, so an admin renames
the label, never the value. A field the classic app still validates (``fixed``)
keeps its exact set of values. Only the flags a field's groups describe can be
switched; any other flag stays as the code set it, so behaviour the legacy app
enforces can't drift from it. An option's own choices (a second dropdown) are
records' values too (``<value>:<choice>``): renaming one moves the records that
use it, which only a field kept in its own store can do. Every read carries a
``version`` (a fingerprint of the options); a save sent with the version it
started from is refused when someone changed the options in between.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.admin.schemas import FieldRead, FlagGroupRead, ItemRename
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.picklists import FieldMeta, PicklistOption, PicklistRow, RenamedItem, closed_flags, defaults, options, registered, store_for
from gtm.platform.schemas import PersonRef

MAX_LABEL, MAX_HINT, MAX_OPTIONS = 120, 4000, 200
# A choice is stored after its option's value ("linkedin_ads:<choice>"), in columns of 160 characters at most.
MAX_ITEM, MAX_ITEMS = 100, 200


def _meta(entity: str, field: str) -> FieldMeta:
    meta = registered().get((entity, field))
    if meta is None:
        raise NotFound("There's no such field.")
    return meta


def fingerprint(opts: list[PicklistOption]) -> str:
    """Changes whenever the options do: a save names the one it started from."""
    return hashlib.sha256(json.dumps([option.model_dump() for option in opts], sort_keys=True).encode()).hexdigest()[:16]


def edit_capability(entity: str, field: str) -> str | None:
    """A capability whose holders may change the field's options as well as admins (Partnerships' tags: partner_workspace)."""
    return _meta(entity, field).edit_capability if (entity, field) in registered() else None


def anyone_edits(entity: str, field: str) -> bool:
    """Whether anyone signed in may change the field's options (unknown fields: no)."""
    return (entity, field) in registered() and _meta(entity, field).anyone_edits


async def read(session: AsyncSession, entity: str, field: str) -> FieldRead:
    meta = _meta(entity, field)
    store = store_for(entity, field)
    row = None if store else await session.get(PicklistRow, (entity, field))
    customized = (await store.load(session)) is not None if store else row is not None
    editor = await session.get(UserRecord, row.updated_by_id) if row and row.updated_by_id else None
    current = await options(session, entity, field)
    return FieldRead(
        entity=entity, field=field, title=meta.title, description=meta.description, fixed=meta.fixed, template=meta.template,
        values_from_label=meta.values_from_label, section=meta.section, items=meta.items, locked=list(meta.locked), anyone_edits=meta.anyone_edits, edit_capability=meta.edit_capability,
        groups=[FlagGroupRead(title=g.title, flags=g.flags, help=g.help, single=g.single, none=g.none, one_option=g.one_option) for g in meta.groups],
        options=current, version=fingerprint(current), defaults=defaults(entity, field), customized=customized,
        updated_at=row.updated_at if row else None, updated_by=PersonRef(id=editor.id, name=editor.name) if editor else None,
    )  # fmt: skip


async def read_all(session: AsyncSession) -> list[FieldRead]:
    return [await read(session, entity, field) for entity, field in sorted(registered())]


def _items(meta: FieldMeta, old: PicklistOption | None, option: PicklistOption, label: str) -> list[str] | None:
    """An option's own choices, tidied; None for a field without a second dropdown, or an option that never offers one."""
    if meta.items is None or (old is not None and old.items is None):
        return None
    if option.items is None:
        # Left out: unchanged, so a client that doesn't know about choices can't wipe them.
        return list(old.items or []) if old is not None else []
    seen: set[str] = set()
    kept: list[str] = []
    for raw in option.items:
        item = " ".join(raw.split())
        if not item:
            continue
        if len(item) > MAX_ITEM:
            raise Unprocessable(f"“{item[:40]}” is too long: keep options under {MAX_ITEM} characters.")
        if item.lower() in seen:
            raise Unprocessable(f"{label} has “{item}” twice.")
        seen.add(item.lower())
        kept.append(item)
    if len(kept) > MAX_ITEMS:
        raise Unprocessable(f"{label} can have at most {MAX_ITEMS} options.")
    return kept


def _value_for(label: str, meta: FieldMeta, taken: set[str]) -> str:
    base = label if meta.values_from_label else re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "option"
    value, n = base, 2
    while value in taken:
        value, n = f"{base}{' ' if meta.values_from_label else '_'}{n}", n + 1
    return value


def clean(
    meta: FieldMeta, current: list[PicklistOption], incoming: list[PicklistOption], *, from_labels: bool = False, retired: frozenset[str] = frozenset()
) -> list[PicklistOption]:
    """The list as it will be stored, or Unprocessable saying what's wrong in words an admin can act on.

    ``from_labels``: an option not stored yet gets its value from its label, whatever the client sent (Settings saves);
    without it a value the server made itself (a new stage's id) is kept. ``retired`` values are never given out again.
    """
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
            given = "" if from_labels else value
            value = given if given and given not in taken and given not in retired else _value_for(label, meta, taken | set(before) | retired)
        if value in taken:
            raise Unprocessable(f"“{label}” is in the list twice.")
        taken.add(value)
        # Flags no group describes stay exactly as they were.
        kept = {flag: on for flag, on in (before[value].flags if value in before else {}).items() if flag not in editable and on}
        chosen = {flag: True for flag, on in option.flags.items() if on and flag in editable}
        if refused := chosen.keys() & closed_flags(meta, value):
            group = next(group for group in meta.groups if refused & group.flags.keys())
            raise Unprocessable(f"“{label}” can't have “{group.title}”: it says something about the phone, not the person.")
        for group in meta.groups:
            if group.single and len(chosen.keys() & group.flags.keys()) > 1:
                raise Unprocessable(f"“{label}” can have only one “{group.title}”.")
        cleaned.append(PicklistOption(value=value, label=label, color=option.color, hint=(option.hint or "").strip() or None, flags=kept | chosen,
                                      items=_items(meta, before.get(value), option, label)))  # fmt: skip
    if meta.fixed and taken != set(before):
        raise Unprocessable("This field's options can't be removed: the CRM's rules still check its exact values.")
    for value in meta.locked:
        if value in before and value not in taken:
            raise Unprocessable(f"“{before[value].label}” can't be removed: the CRM relies on it.")
    for group in meta.groups:
        if group.one_option:
            for flag, name in group.flags.items():
                if sum(1 for option in cleaned if option.flags.get(flag)) > 1:
                    raise Unprocessable(f"Only one option can be “{name}”.")
    return cleaned


def _renames(current: list[PicklistOption], cleaned: list[PicklistOption], renames: list[ItemRename]) -> list[RenamedItem]:
    """The renames to carry through to records: the old name was one of the option's saved choices and the new one is in
    its list now. They're applied together, so the old name may be in the list again (renamed A to B, then added a new A)."""
    saved = {option.value: set(option.items) for option in current if option.items is not None}
    found = {option.value: option.items for option in cleaned if option.items is not None}
    result: list[RenamedItem] = []
    for rename in renames:
        before, after = " ".join(rename.before.split()), " ".join(rename.after.split())
        items = found.get(rename.value)
        if items is None or not before or before == after or after not in items or before not in saved.get(rename.value, set()):
            continue
        if any(done.value == rename.value and done.before == before for done in result):
            raise Unprocessable(f"“{before}” is renamed twice.")
        result.append(RenamedItem(value=rename.value, before=before, after=after))
    return result


async def save(
    session: AsyncSession, entity: str, field: str, incoming: list[PicklistOption], actor_id: uuid.UUID,
    renames: list[ItemRename] | None = None, version: str | None = None,
) -> FieldRead:  # fmt: skip
    meta = _meta(entity, field)
    # One save of a field at a time, so the version check and the write can't interleave with another save's.
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"picklist:{entity}.{field}"})
    current = await options(session, entity, field)
    if version is not None and version != fingerprint(current):
        raise Conflict(f"{meta.title} changed since you opened them. Discard your changes to see the latest, then make yours again.")
    store = store_for(entity, field)
    retired = frozenset(await store.retired(session)) if store else frozenset()
    cleaned = clean(meta, current, incoming, from_labels=True, retired=retired)
    if store is not None:
        await store.save(session, cleaned, _renames(current, cleaned, renames or []), actor_id)
        await session.commit()
        return await read(session, entity, field)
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
    store = store_for(entity, field)
    if store is not None:
        await store.reset(session)
        await session.commit()
        return await read(session, entity, field)
    row = await session.get(PicklistRow, (entity, field))
    if row is not None:
        await session.delete(row)
        await session.commit()
    return await read(session, entity, field)
