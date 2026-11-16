"""A task per marketing signal on My day, "acted on" with a time, and the two counts (build 5 of the 33).

The task is a normal Marketing task (workspace marketing, about the account), owned by the account's owner if in Marketing, else the newsletter channel's owner, else the Marketing setting Content reply owner, else whoever uploaded the replies. One open task
per signal, however often it is asked for. Marking the signal acted on closes its task. Nothing is sent.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import Boolean, String, and_, column, exists, func, select, table, text, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace

SOURCE = "marketing_signal"
ACTED_WITHIN = timedelta(days=2)
MEETING_WINDOW = timedelta(days=30)
_companies = table("companies", column("id", UUID), column("assigned_to_id", UUID))
_meetings = table("meetings", column("company_id", UUID), column("scheduled_at"), column("is_internal", Boolean), column("status", String))
_s = IntentSignalRecord


class SignalStats(BaseModel):
    days: int
    signals: int
    acted_on: int
    acted_within_2_days: int = Field(description="Acted on within 2 days of the CRM receiving the signal.")
    led_to_meeting: int = Field(description="The account had an outside meeting within 30 days after the reply.")


CHANNEL_WORD = "newsletter"  # a newsletter reply belongs to the plan channel with this word in its name


async def in_marketing(session: AsyncSession, user_id: uuid.UUID | None):
    """The user, when active and working in Marketing. A Marketing task given to anyone else would not show in their My day."""
    from gtm.platform.identity import UserRecord, capabilities_for

    user = await session.get(UserRecord, user_id) if user_id else None
    if user is None or not getattr(user, "is_active", True) or "marketing_workspace" not in await capabilities_for(session, user.role, user.id):
        return None
    return user


async def _channel_owner(session: AsyncSession) -> uuid.UUID | None:
    """The Control panel's owner of the newsletter channel, if the plan exists and the channel has one."""
    if not await session.scalar(text("SELECT to_regclass('mp_channel') IS NOT NULL")):
        return None
    return await session.scalar(text("SELECT owner_user_id FROM mp_channel WHERE lower(name) LIKE :w AND owner_user_id IS NOT NULL ORDER BY name LIMIT 1"), {"w": f"%{CHANNEL_WORD}%"})


async def _content_owner(session: AsyncSession) -> tuple[uuid.UUID | None, str | None]:
    """The Marketing setting "Content reply owner"; (None, why) when it is empty or that user no longer works in Marketing."""
    from gtm.modules.intent.schedule import settings_of
    from gtm.modules.sourcing.settings import load as load_settings

    chosen = settings_of(await load_settings(session)).get("content_reply_owner_id")
    if not chosen:
        return None, "No content reply owner is set in the Marketing settings"
    user = await in_marketing(session, uuid.UUID(str(chosen)))
    return (user.id, None) if user else (None, "The content reply owner no longer works in Marketing")


async def owner_of(session: AsyncSession, company_id: uuid.UUID, uploader_id: uuid.UUID | None) -> tuple[uuid.UUID | None, str | None]:
    """Who gets the task: the account's owner if in Marketing, else the newsletter channel's owner, else the Content reply owner setting, else the uploader. The second value says why the uploader was used."""
    owner_id = await session.scalar(select(_companies.c.assigned_to_id).where(_companies.c.id == company_id))
    if (user := await in_marketing(session, owner_id)) is not None:
        return user.id, None
    if (user := await in_marketing(session, await _channel_owner(session))) is not None:
        return user.id, None
    chosen, why = await _content_owner(session)
    return (chosen, None) if chosen else (uploader_id, why)


async def add_task(session: AsyncSession, signal: IntentSignalRecord, uploader_id: uuid.UUID | None, now: datetime, why: list[str] | None = None) -> uuid.UUID | None:
    """One open task for this signal on its owner's My day. None when it already has one or has no account. ``why`` collects why the uploader had to be used."""
    if signal.company_id is None:
        return None
    key = f"signal_task:{signal.id}"
    if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key).limit(1)):
        return None
    owner, reason = await owner_of(session, signal.company_id, uploader_id)
    if reason and why is not None and reason not in why:
        why.append(reason)
    who = f"{signal.person} at " if signal.person else ""
    what = f"Reply to {(signal.extra or {}).get('marketing', {}).get('campaign') or 'a newsletter'}"
    task_id = uuid.uuid4()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="company", entity_id=signal.company_id, task_type="manual", title=f"{what}: {who}{signal.company_name or signal.domain}"[:500], description=signal.detail,
        status="open", priority="medium", source=SOURCE, system_key=key, due_at=now + ACTED_WITHIN, assigned_to_id=owner, created_by_id=uploader_id,
        action_payload={"signal_id": str(signal.id)}, created_at=now, updated_at=now, workspace=workspace.MARKETING,
    ))  # fmt: skip
    return task_id


async def mark_acted(session: AsyncSession, signal: IntentSignalRecord, user_id: uuid.UUID, now: datetime) -> bool:
    """Stamp when and who, once; close the signal's task. False if it was already acted on."""
    if signal.acted_on_at is not None:
        return False
    signal.acted_on_at, signal.acted_on_by_id = now, user_id
    await session.execute(update(tasks).where(tasks.c.system_key == f"signal_task:{signal.id}", tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))
    return True


async def stats(session: AsyncSession, since: datetime, days: int) -> SignalStats:
    base = and_(_s.source == "marketing", _s.triage.is_(None), _s.created_at >= since)
    meeting = exists().where(_meetings.c.company_id == _s.company_id, _meetings.c.is_internal.is_not(True), _meetings.c.scheduled_at >= _s.created_at, _meetings.c.scheduled_at <= _s.created_at + MEETING_WINDOW)
    row = (await session.execute(select(
        func.count(), func.count(_s.acted_on_at), func.count().filter(_s.acted_on_at <= _s.created_at + ACTED_WITHIN), func.count().filter(meeting),
    ).where(base))).one()
    return SignalStats(days=days, signals=row[0], acted_on=row[1], acted_within_2_days=row[2], led_to_meeting=row[3])
