"""A daily in-app notice to the approvers: marketing leads still without an SDR after the pickup window (M1, cause e).

A marketing account (the Marketing dashboard cohort) with no SDR and no owner has nobody whose clock is running, so the pickup rule
never fires for it. This counts the ones that have waited longer than the pickup window, measured in working hours on the default
schedule (no SDR means no personal schedule), and tells the approvers once a day: "N marketing leads have no SDR yet", with names
and a link to the marketing leads list filtered to them.

OFF unless ``lead_automation.unassigned_notice_on`` is true (read with getattr, so it is off until that column exists). Nothing goes
outside the CRM: one bell notification per approver, de-duplicated per (approver, day) by ``dedup_key`` like every other bell alert.
``plan`` only reads; ``notify`` writes and never raises into its caller (the caller commits).
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import routing
from gtm.modules.intake.hours import Schedule, add_working_hours
from gtm.modules.intake.models import LeadAutomationRecord
from gtm.modules.marketing import cohort
from gtm.platform.config import get_settings
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)

DAYS = 30  # the dashboard's range
NAMES_LISTED = 10
KIND = "lead_pickup_overdue"  # the bell's "Lead not picked up" kind; a new kind would need the inbox and the classic type list
PATH = "/accounts?origin=marketing&mine=0&ae=__unassigned__&sdr=__unassigned__"  # the marketing leads list (Accounts, Marketing source), filtered to no AE and no SDR; assign from its bulk bar

_notifications = table(
    "notifications", column("id", UUID), column("user_id", UUID), column("type", String), column("title", Text), column("body", Text),
    column("action_payload", JSON), column("dedup_key", String), column("created_at", DateTime), column("updated_at", DateTime),
)  # fmt: skip


@dataclass(frozen=True)
class Notice:
    day: str
    count: int
    names: tuple[str, ...]
    title: str
    body: str
    url: str
    total: int = 0
    recipients: tuple[uuid.UUID, ...] = field(default_factory=tuple)


@dataclass
class Result:
    status: str  # off | none | no_approvers | sent | error
    notice: Notice | None = None
    created: int = 0


def _title(count: int) -> str:
    return f"{count} marketing lead{' has' if count == 1 else 's have'} no SDR yet"


def build(waiting: list[str], day: str, recipients: tuple[uuid.UUID, ...], base_url: str, total: int | None = None) -> Notice:
    names = tuple(sorted(waiting, key=str.lower))
    shown = ", ".join(names[:NAMES_LISTED]) + (f" and {len(names) - NAMES_LISTED} more" if len(names) > NAMES_LISTED else "")
    everyone = max(total or 0, len(names))
    body = f"No SDR or owner after the pickup window: {shown}. {everyone} marketing lead{' has' if everyone == 1 else 's have'} no SDR in all; the marketing leads list, filtered to no AE and no SDR, shows them, and you assign them there."
    return Notice(day=day, count=len(names), names=names, title=_title(len(names)), body=body, url=f"{base_url.rstrip('/')}{PATH}", total=everyone, recipients=recipients)


async def plan(session: AsyncSession, now: datetime | None = None, cfg: Any = None) -> Result:
    """Who would be told what today. Reads only. ``off`` unless the switch is on (``cfg``: the automation row, loaded when not given)."""
    now = now or utc_now_naive()
    cfg = cfg if cfg is not None else await session.get(LeadAutomationRecord, 1)
    if not getattr(cfg, "unassigned_notice_on", False):
        return Result("off")
    _, settings = await routing.load(session)
    default = Schedule.parse(settings.default_hours.model_dump())
    unassigned = [lead for lead in await cohort.leads(session, DAYS) if not lead.assigned and not lead.first_touch_at]  # the Hand-off list's "No SDR/owner" view
    waiting = [lead.name for lead in unassigned if add_working_hours(lead.added_at, settings.pickup_hours, default) <= now]
    if not waiting:
        return Result("none")
    recipients = tuple(dict.fromkeys(await routing.approvers_to_tell(session)))
    notice = build(waiting, now.date().isoformat(), recipients, get_settings().frontend_url, len(unassigned))
    return Result("sent" if recipients else "no_approvers", notice)


async def notify(session: AsyncSession, now: datetime | None = None, cfg: Any = None) -> Result:
    """Create today's notice for each approver, once (a second call the same day adds nothing). Never raises; the caller commits."""
    try:
        async with session.begin_nested():
            result = await plan(session, now, cfg)
            if result.notice is None or not result.notice.recipients:
                return result
            notice, stamp = result.notice, now or utc_now_naive()
            n = _notifications
            for user_id in notice.recipients:
                key = f"unassigned_marketing:{notice.day}:{user_id}"
                if await session.scalar(select(n.c.id).where(n.c.user_id == user_id, n.c.dedup_key == key).limit(1)) is not None:
                    continue
                try:
                    async with session.begin_nested():
                        await session.execute(n.insert().values(
                            id=uuid.uuid4(), user_id=user_id, type=KIND, title=notice.title, body=notice.body, dedup_key=key, created_at=stamp, updated_at=stamp,
                            action_payload={"url": PATH, "count": notice.count, "total": notice.total},
                        ))  # fmt: skip
                    result.created += 1
                except IntegrityError:  # a parallel run made it first
                    continue
            return result
    except Exception:
        log.exception("unassigned marketing lead notice failed")
        return Result("error")
