"""Workspace picklists: the options a field offers, owned by the workspace, not the code.

Modules register their defaults here at import, so the CRM works with no setup.
A workspace can then replace a field's options (labels, colours, order, hints,
behaviour flags) with a row in ``picklists``; nothing else changes. Code asks
about behaviour through flags ("does this status need a reason?") rather than
hard-coding value lists.
"""
from __future__ import annotations

import uuid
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


_DEFAULTS: dict[tuple[str, str], list[PicklistOption]] = {}


def register(entity: str, field: str, options: list[PicklistOption]) -> list[PicklistOption]:
    """Declare a field's default options (called by the module that owns the field)."""
    _DEFAULTS[(entity, field)] = options
    return options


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
