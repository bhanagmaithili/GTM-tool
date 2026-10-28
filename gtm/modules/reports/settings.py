"""Which version of each report goes out, the pod rosters, and the activity targets reports measure against."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, column, func, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord

REPORTS = {"us": "US pod call report", "india": "India pod call report", "digest": "Weekly CRM digest", "activity": "Team activity report"}
# How long the first rebuilt emails carry a note on what changed in the counting.
WHAT_CHANGED_DAYS = 14


class ReportSettingsRecord(Base):
    __tablename__ = "report_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    engines: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # {"us": {"engine": "new", "since": "2026-10-27"}}
    pods: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


async def record(session: AsyncSession) -> ReportSettingsRecord:
    row = await session.get(ReportSettingsRecord, 1)
    return row if row is not None else ReportSettingsRecord(id=1, engines={}, pods=[])


def engine_of(row: ReportSettingsRecord, report: str) -> tuple[str, date | None]:
    raw = (row.engines or {}).get(report) or {}
    since = raw.get("since") if isinstance(raw, dict) else None
    try:
        started = date.fromisoformat(since) if isinstance(since, str) else None
    except ValueError:
        started = None
    return ("new" if isinstance(raw, dict) and raw.get("engine") == "new" else "classic"), started


async def set_engine(session: AsyncSession, actor_id: uuid.UUID, report: str, engine: str) -> ReportSettingsRecord:
    """Switch one report's scheduled email; "since" is the day it last changed, which starts the what-changed note."""
    row = await record(session)
    current, since = engine_of(row, report)
    kept = since if since and current == engine else datetime.now(UTC).date()
    row.engines = {**(row.engines or {}), report: {"engine": engine, "since": kept.isoformat()}}
    row.updated_by_id, row.updated_at = actor_id, datetime.now(UTC)
    session.add(row)
    await session.commit()
    return row


async def set_pod(session: AsyncSession, actor_id: uuid.UUID, pod_key: str, label: str, emails: list[str],
                  call_report_skip: list[str] | None = None) -> ReportSettingsRecord:  # fmt: skip
    """Replace one pod's label and roster (by email, in the order given), and who on it the call report leaves out of its rows."""
    row = await record(session)
    unique = list(dict.fromkeys(e.strip().lower() for e in emails if e.strip()))
    skipped = {e.strip().lower() for e in call_report_skip or []}
    pod = {"key": pod_key, "label": label.strip(), "emails": unique, "call_report_skip": [e for e in unique if e in skipped]}
    pods = [p for p in row.pods or [] if p.get("key") != pod_key]
    row.pods = sorted([*pods, pod], key=lambda p: list(REPORTS).index(p["key"]) if p["key"] in REPORTS else 99)
    row.updated_by_id, row.updated_at = actor_id, datetime.now(UTC)
    session.add(row)
    await session.commit()
    return row


def notes_due(row: ReportSettingsRecord, report: str, today: date) -> bool:
    """Whether the report carries the what-changed note: before it's switched, and for its first weeks after."""
    engine, since = engine_of(row, report)
    return engine == "classic" or since is None or (today - since).days < WHAT_CHANGED_DAYS


@dataclass(frozen=True)
class Member:
    user_id: uuid.UUID | None
    name: str
    role: str
    email: str
    on_call_report: bool = True  # False for someone on the pod who doesn't call, such as an AE: the call report leaves them out


async def roster(session: AsyncSession, pod_key: str) -> tuple[str, list[Member]]:
    """A pod's label and its reps in roster order; an address with no active user still gets a row, flagged by its missing id."""
    row = await record(session)
    pod = next((p for p in row.pods or [] if p.get("key") == pod_key), None) or {"label": f"{pod_key.title()} Pod", "emails": []}
    emails = [str(e).strip().lower() for e in pod.get("emails") or [] if str(e).strip()]
    skipped = {str(e).strip().lower() for e in pod.get("call_report_skip") or []}
    users = {u.email.lower(): u for u in (await session.scalars(select(UserRecord).where(func.lower(UserRecord.email).in_(emails), UserRecord.is_active.is_(True)))).all()} if emails else {}
    members = [Member(users[e].id, users[e].name or e, users[e].role, e, e not in skipped) if e in users else Member(None, e.split("@")[0].title(), "", e, e not in skipped)
               for e in emails]  # fmt: skip
    return str(pod.get("label") or pod_key), members


_workspace = table("workspace_settings", column("id"), column("analytics_settings", JSONB))


@dataclass(frozen=True)
class Targets:
    weekly: dict[str, dict[str, float]]
    green_min: float
    amber_min: float

    def weekly_target(self, user_id: uuid.UUID | None, role: str, metric: str) -> float | None:
        for key in (str(user_id) if user_id else None, role):
            value = (self.weekly.get(key) or {}).get(metric) if key else None
            if isinstance(value, int | float) and value > 0:
                return float(value)
        return None

    def rag(self, value: float, target: float | None) -> str | None:
        if not target:
            return None
        share = value / target
        return "green" if share >= self.green_min else "amber" if share >= self.amber_min else "red"


async def targets(session: AsyncSession) -> Targets:
    raw = await session.scalar(select(_workspace.c.analytics_settings).where(_workspace.c.id == 1))
    data = raw if isinstance(raw, dict) else {}
    bands = data.get("rag_bands") if isinstance(data.get("rag_bands"), dict) else {}
    weekly = data.get("weekly_targets") if isinstance(data.get("weekly_targets"), dict) else {}
    return Targets(weekly={str(k): v for k, v in weekly.items() if isinstance(v, dict)}, green_min=float(bands.get("green_min", 1) or 1),
                   amber_min=float(bands.get("amber_min", 0.7) or 0.7))  # fmt: skip
