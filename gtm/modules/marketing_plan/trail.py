"""The Review log and the audit trail. Every plan write goes through here, so nothing changes without a record of who, when, what and why."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.models import LogRecord, TrailRecord
from gtm.platform.types import utc_now_naive


def _text(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value) or None
    return str(value)


def changes(session: AsyncSession, *, by: uuid.UUID | None, motion_id: uuid.UUID, kind: str, record_id: uuid.UUID, action: str, diffs: dict[str, tuple[Any, Any]]) -> None:
    """One trail row per field that actually changed. Fields whose old and new value read the same are left out."""
    now = utc_now_naive()
    for field, (old, new) in diffs.items():
        if _text(old) == _text(new):
            continue
        session.add(TrailRecord(motion_id=motion_id, record_kind=kind, record_id=record_id, at=now, by_user_id=by, action=action, field=field, old_value=_text(old), new_value=_text(new)))


def created(session: AsyncSession, *, by: uuid.UUID | None, motion_id: uuid.UUID, kind: str, record_id: uuid.UUID, name: str) -> None:
    session.add(TrailRecord(motion_id=motion_id, record_kind=kind, record_id=record_id, at=utc_now_naive(), by_user_id=by, action="create", field="name", new_value=name))


def log(session: AsyncSession, *, by: uuid.UUID | None, motion_id: uuid.UUID, kind: str, text: str) -> None:
    """A Review log line. ``by`` None is the System."""
    session.add(LogRecord(motion_id=motion_id, at=utc_now_naive(), by_user_id=by, kind=kind, text=text))
