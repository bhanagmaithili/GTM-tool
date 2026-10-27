"""Workspace picklists: the options a field offers, owned by the workspace, not the code.

Modules register their defaults here at import, so the CRM works with no setup.
A workspace can then replace a field's options (labels, colours, order, hints,
behaviour flags) with a row in ``picklists``; nothing else changes. Code asks
about behaviour through flags ("does this status need a reason?") rather than
hard-coding value lists.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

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
    field is edited, when not under Fields & options.
    """

    title: str
    description: str = ""
    fixed: bool = False
    groups: tuple[FlagGroup, ...] = ()
    template: str | None = None
    values_from_label: bool = False
    section: str = "fields"


_DEFAULTS: dict[tuple[str, str], list[PicklistOption]] = {}
_META: dict[tuple[str, str], FieldMeta] = {}


def register(entity: str, field: str, options: list[PicklistOption], meta: FieldMeta | None = None) -> list[PicklistOption]:
    """Declare a field's default options (called by the module that owns the field), and how Settings edits it."""
    _DEFAULTS[(entity, field)] = options
    _META[(entity, field)] = meta or FieldMeta(title=field.replace("_", " ").capitalize(), fixed=True)
    return options


def registered() -> dict[tuple[str, str], FieldMeta]:
    """Every field with workspace options, as Settings lists them."""
    return dict(_META)


def defaults(entity: str, field: str) -> list[PicklistOption]:
    return list(_DEFAULTS.get((entity, field), []))


async def options(session: AsyncSession, entity: str, field: str) -> list[PicklistOption]:
    """The workspace's options for a field, or the defaults when it hasn't changed them."""
    row = await session.get(PicklistRow, (entity, field))
    if row is not None:
        try:
            return [PicklistOption.model_validate(item) for item in row.options]
        except ValidationError:
            # A malformed workspace edit must not take the page down; fall back to the defaults.
            pass
    return defaults(entity, field)


def with_flag(opts: list[PicklistOption], flag: str) -> frozenset[str]:
    """The values carrying a behaviour flag, e.g. every status that needs a reason."""
    return frozenset(option.value for option in opts if option.flags.get(flag))
