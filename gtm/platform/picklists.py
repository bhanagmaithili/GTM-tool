"""Workspace picklists: the options a field offers, owned by the workspace, not the code.

Modules register their defaults here at import, so the CRM works with no setup.
A workspace can then replace a field's options (labels, colours, order, hints,
behaviour flags) with a row in ``picklists``; nothing else changes. Code asks
about behaviour through flags ("does this status need a reason?") rather than
hard-coding value lists. A field whose options the legacy app already keeps in
its own column registers an ``OptionStore`` instead, so both apps read one list.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

Color = Literal["gray", "blue", "green", "amber", "red", "purple", "pink", "teal", "orange"]


class PicklistOption(BaseModel):
    value: str
    label: str
    color: Color = "gray"
    hint: str | None = None
    # Behaviour the workspace attaches to the value, e.g. {"requires_reason": True}.
    flags: dict[str, bool] = Field(default_factory=dict)
    items: list[str] | None = Field(
        default=None,
        description="The option's own choices, offered in a second dropdown once it's picked (a channel's campaigns); "
        "records store '<value>:<choice>'. None when picking it opens no second dropdown.",
    )


class PicklistRow(Base):
    __tablename__ = "picklists"

    entity: Mapped[str] = mapped_column(String(50), primary_key=True)
    field: Mapped[str] = mapped_column(String(50), primary_key=True)
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@dataclass(frozen=True)
class FlagGroup:
    """Behaviour an admin can switch per option, in plain words.

    One flag is a checkbox; several are checkboxes too ("Shown for"), or one
    choice when ``single`` ("Sets the prospect's status to"), with ``none``
    naming the empty choice. ``one_option`` lets only one option carry the flag
    (the outcome a new call starts on).
    """

    title: str
    flags: dict[str, str]
    help: str = ""
    single: bool = False
    none: str = "None"
    one_option: bool = False


@dataclass(frozen=True)
class FieldMeta:
    """What Settings shows about a field and what an admin may change there.

    ``fixed``: the legacy app still validates these values on write, so options
    can be relabelled, recoloured, reordered, described and re-flagged, but not
    added or removed. Flags no group names stay as the code sets them.
    ``template`` names a hint that is long text (an email, a prompt, a
    playbook). ``values_from_label`` keeps a new option's stored value equal to
    its label, as the field's existing values do. ``section`` is where the
    field is edited, when not under Fields & options. ``items`` names an
    option's own choices when picking it opens a second dropdown. ``locked``
    values can't be removed: the code relies on them. ``anyone_edits``: anyone
    signed in may change the options, not only admins (putting a field back on
    the built-in options stays with admins). ``edit_capability``: people holding
    it may change the options too (resetting still stays with admins).
    ``closed`` pairs an option with a group's title: that option never carries
    the group's flags, whatever a workspace saved (a wrong number sets no
    prospect status).
    """

    title: str
    description: str = ""
    fixed: bool = False
    groups: tuple[FlagGroup, ...] = ()
    template: str | None = None
    values_from_label: bool = False
    section: str = "fields"
    items: str | None = None
    locked: tuple[str, ...] = ()
    anyone_edits: bool = False
    edit_capability: str | None = None
    closed: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class RenamedItem:
    """One of an option's own choices renamed in Settings; records storing ``<value>:<before>`` follow it."""

    value: str
    before: str
    after: str


class OptionStore(Protocol):
    """Where a field keeps its options when another column already holds them (one the legacy app reads too)."""

    async def load(self, session: AsyncSession) -> list[PicklistOption] | None:
        """The workspace's options, or None while it uses the defaults."""
        ...

    async def save(self, session: AsyncSession, options: list[PicklistOption], renames: list[RenamedItem], actor_id: uuid.UUID) -> None:
        """Store a checked list (the caller commits); records using a renamed choice follow it."""
        ...

    async def reset(self, session: AsyncSession) -> None:
        """Back to the defaults (the caller commits)."""
        ...

    async def retired(self, session: AsyncSession) -> set[str]:
        """Values the list no longer offers that records may still hold: a new option never takes one."""
        ...


_DEFAULTS: dict[tuple[str, str], list[PicklistOption]] = {}
_META: dict[tuple[str, str], FieldMeta] = {}
_STORES: dict[tuple[str, str], OptionStore] = {}


def register(
    entity: str, field: str, options: list[PicklistOption], meta: FieldMeta | None = None, store: OptionStore | None = None
) -> list[PicklistOption]:
    """Declare a field's default options (called by the module that owns the field), how Settings edits it, and where it's kept."""
    _DEFAULTS[(entity, field)] = options
    _META[(entity, field)] = meta or FieldMeta(title=field.replace("_", " ").capitalize(), fixed=True)
    if store is not None:
        _STORES[(entity, field)] = store
    return options


def store_for(entity: str, field: str) -> OptionStore | None:
    """The field's own store, when it isn't kept in ``picklists``."""
    return _STORES.get((entity, field))


def registered() -> dict[tuple[str, str], FieldMeta]:
    """Every field with workspace options, as Settings lists them."""
    return dict(_META)


def defaults(entity: str, field: str) -> list[PicklistOption]:
    return list(_DEFAULTS.get((entity, field), []))


def closed_flags(meta: FieldMeta, value: str) -> frozenset[str]:
    """The flags ``value`` may never carry (FieldMeta.closed)."""
    titles = {title for closed_value, title in meta.closed if closed_value == value}
    return frozenset(flag for group in meta.groups if group.title in titles for flag in group.flags)


def _without_closed(entity: str, field: str, opts: list[PicklistOption]) -> list[PicklistOption]:
    meta = _META.get((entity, field))
    if meta is None or not meta.closed:
        return opts
    return [option.model_copy(update={"flags": {k: v for k, v in option.flags.items() if k not in closed_flags(meta, option.value)}}) for option in opts]


def _with_new_defaults(entity: str, field: str, saved: list[PicklistOption]) -> list[PicklistOption]:
    """A fixed field's value set is the code's, so a value added since a workspace last saved (No Show on close reasons) still shows, last."""
    meta = _META.get((entity, field))
    if meta is None or not meta.fixed:
        return saved
    have = {option.value for option in saved}
    return [*saved, *(option for option in defaults(entity, field) if option.value not in have)]


async def _saved(session: AsyncSession, entity: str, field: str) -> list[PicklistOption]:
    store = _STORES.get((entity, field))
    if store is not None:
        saved = await store.load(session)
        return saved if saved is not None else defaults(entity, field)
    row = await session.get(PicklistRow, (entity, field))
    if row is not None:
        try:
            saved = [PicklistOption.model_validate(item) for item in row.options]
            return _with_new_defaults(entity, field, saved)
        except ValidationError:
            # A malformed workspace edit must not take the page down; fall back to the defaults.
            pass
    return defaults(entity, field)


async def options(session: AsyncSession, entity: str, field: str) -> list[PicklistOption]:
    """The workspace's options for a field, or the defaults when it hasn't changed them. A closed flag never comes back, even from an older save."""
    return _without_closed(entity, field, await _saved(session, entity, field))


def with_flag(opts: list[PicklistOption], flag: str) -> frozenset[str]:
    """The values carrying a behaviour flag, e.g. every status that needs a reason."""
    return frozenset(option.value for option in opts if option.flags.get(flag))
