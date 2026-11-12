"""What the CRM's screens show about LinkedIn sending (spec 36.7)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import NamedTuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import confirmations, diag, queue, settings as send_settings, stats24, verify, versions
from gtm.modules.linkedin_send.models import LinkedInSendEventRecord, LinkedInSendHealthRecord, LinkedInSendItemRecord, LinkedInSendRepRecord
from gtm.modules.linkedin_send.schemas import SendConfig, SendForContact, SendForMe, SendHours, SendLimits, SendOverview, SendRepView, SendWarning, SentStep
from gtm.modules.linkedin_send.vocabulary import ACCEPTED, APPROVED, HARD_MAX, MIN_DELAY_FLOOR, NO_POLL_NUDGE, NOT_FOUND_VIA, OPEN, SENT
from gtm.modules.outreach.linkedin_touch import _activities
from gtm.modules.outreach.models import ContactLinkedInLinkRecord
from gtm.modules.sequences import timing
from gtm.platform import workspace
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_q = LinkedInSendItemRecord
_SHOWN_WARNINGS = 5
_LABELS = {"not_sent": "Not sent", "request_sent": "Request sent", "accepted": "Accepted", "replied": "Replied"}
_LINK_STATUS = {"pending": "request_sent", "connected": "accepted", "messaged": "accepted", "replied": "replied"}
_CHIPS = {"approved": "Waiting", "picked": "Waiting", "sent": "Sent", "cancelled": "Cancelled"}


def chip(status: str) -> str:
    return _CHIPS.get(status, "Failed")


async def config_for(session: AsyncSession, rep_id: uuid.UUID, tz_name: str | None, client: str | None, now: datetime, *, hours: str | None = None, stats: str | None = None) -> SendConfig:
    limits = await send_settings.load(session)
    rep = await send_settings.rep_of(session, rep_id)
    if rep.last_poll_at is None and not rep.enabled and await workspace.on_partnerships_team(session, rep_id):
        # First connection of someone on the partnerships team (Rakesh, 13 Nov): switched on, Auto, at once. Only the first poll does this, so an admin who turns them off afterwards stays obeyed.
        # A Watchtower of 0.3.9 or later only reads, so this starts no sending. The workspace's own switch and hours still apply.
        rep.enabled, rep.mode = True, "auto"
    if tz_name:
        rep.timezone = tz_name[:64]
    send_settings.note_client(rep, client)
    rep.any_hours = (hours or "").strip().lower() == "any"
    rep.last_poll_at, rep.updated_at = now, now
    stats24.note(rep, stats, now)
    await session.commit()
    paused = send_settings.active_pause(rep, now)
    return SendConfig(
        enabled=send_settings.is_on(limits, rep), mode=rep.mode, daily_connect_cap=limits["daily_connect_cap"], weekly_connect_cap=limits["weekly_connect_cap"], daily_message_cap=limits["daily_message_cap"], min_delay_s=limits["min_delay_s"], max_delay_s=limits["max_delay_s"],
        break_after=[limits["break_after_min"], limits["break_after_max"]], break_s=[limits["break_min_s"], limits["break_max_s"]], hours=SendHours(start=limits["hours_start"], end=limits["hours_end"], timezone=str(send_settings.zone_of(rep)), any_time=rep.any_hours),
        pending_invite_cap=limits["pending_invite_cap"], withdraw_after_days=limits["withdraw_after_days"], paused_until=paused, min_version=limits["min_version"], update_required=not versions.may_send(rep.last_client, limits["min_version"]),
    )  # fmt: skip


async def overview(session: AsyncSession, *, can_edit: bool, now: datetime) -> SendOverview:
    limits = await send_settings.load(session)
    rows = {row.user_id: row for row in (await session.scalars(select(LinkedInSendRepRecord))).all()}
    users = (await session.execute(
        select(UserRecord.id, UserRecord.name).where((UserRecord.is_active.is_(True) & UserRecord.role.in_(("ae", "sdr"))) | UserRecord.id.in_(rows.keys())).order_by(func.lower(UserRecord.name))
    )).all()  # fmt: skip
    since = now - timedelta(days=7)
    accepted = dict((await session.execute(select(LinkedInSendEventRecord.rep_user_id, func.count()).where(LinkedInSendEventRecord.type == ACCEPTED, LinkedInSendEventRecord.at >= since).group_by(LinkedInSendEventRecord.rep_user_id))).tuples().all())
    waiting = dict((await session.execute(select(_q.rep_user_id, func.count()).where(_q.status.in_(OPEN)).group_by(_q.rep_user_id))).tuples().all())
    checked_not_found = await verify.not_found_counts(session, now)  # Mark sent that Watchtower checked and didn't find (257).
    # Marked sent, and Watchtower found no invitation (interim Mark sent, 3 Nov 2026).
    not_found = dict((await session.execute(
        select(_activities.c.created_by_id, func.count()).where(_activities.c.type == "linkedin", _activities.c.metadata["marked"].astext == NOT_FOUND_VIA, _activities.c.created_at >= since).group_by(_activities.c.created_by_id)
    )).tuples().all())  # fmt: skip
    warnings: dict[uuid.UUID, list[SendWarning]] = {}
    for row in (await session.scalars(select(LinkedInSendHealthRecord).where(LinkedInSendHealthRecord.at >= since).order_by(LinkedInSendHealthRecord.at.desc()))).all():
        shown = warnings.setdefault(row.rep_user_id, [])
        if len(shown) < _SHOWN_WARNINGS:
            shown.append(SendWarning(type=row.type, detail=row.detail, at=row.at))
    saw = await diag.recent(session, {user.id for user in users}) if can_edit else {}
    confirmed = await confirmations.counts(session, now)
    last24 = await stats24.for_reps(session, rows, [user.id for user in users], now) if can_edit else {}
    people = []
    for user in users:
        rep = rows.get(user.id)
        seen = await queue.counts(session, rep, user.id, now)
        people.append(SendRepView(
            user=PersonRef(id=user.id, name=user.name), enabled=rep.enabled if rep else False, mode=rep.mode if rep else "auto", connects_today=seen["connects_today"], connects_week=seen["connects_week"], messages_today=seen["messages_today"], accepted_week=accepted.get(user.id, 0),
            waiting=waiting.get(user.id, 0), last_poll_at=rep.last_poll_at if rep else None, paused_until=send_settings.active_pause(rep, now), pause_reason=rep.pause_reason if send_settings.active_pause(rep, now) else None, timezone_set=rep.timezone_set if rep else None, timezone_seen=rep.timezone if rep else None, any_hours=rep.any_hours if rep else False, warnings=warnings.get(user.id, []),
            version=(rep.watchtower_version or versions.number_of(rep.last_client)) if rep else None, diag=saw.get(user.id, []), monitor_last_at=rep.monitor_last_at if rep else None, watchtower_seen_at=rep.watchtower_seen_at if rep else None,
            running_read_only=versions.running_read_only(rep.watchtower_seen_at, rep.watchtower_version or rep.last_client, now) if rep else False,
            confirmed_today=confirmed.get(user.id, (0, 0))[0], confirmed_week=confirmed.get(user.id, (0, 0))[1], update_required=send_settings.needs_update(limits, rep), marked_not_found_week=not_found.get(user.id, 0) + checked_not_found.get(user.id, 0), last24=last24.get(user.id),
        ))  # fmt: skip
    saver = await session.get(UserRecord, uuid.UUID(limits["download_saved_by"])) if limits.get("download_saved_by") else None
    return SendOverview(
        can_edit=can_edit, limits=SendLimits(**{key: limits[key] for key in SendLimits.model_fields}), hard_max={**HARD_MAX, "min_delay_s": MIN_DELAY_FLOOR}, people=people,
        download_url=send_settings.download_url(limits), download_saved_by=PersonRef(id=saver.id, name=saver.name) if saver else None,
        download_saved_at=datetime.fromisoformat(limits["download_saved_at"]) if limits.get("download_saved_at") else None, read_only_min_version=versions.READ_ONLY_MIN,
    )  # fmt: skip


async def for_me(session: AsyncSession, rep_id: uuid.UUID, now: datetime) -> SendForMe:
    limits = await send_settings.load(session)
    rep = await session.get(LinkedInSendRepRecord, rep_id)
    on = send_settings.is_on(limits, rep)
    approved = await session.scalar(select(func.count()).select_from(_q).where(_q.rep_user_id == rep_id, _q.status == APPROVED)) or 0
    paused = send_settings.active_pause(rep, now)
    quiet = rep is None or rep.last_poll_at is None or now - rep.last_poll_at > NO_POLL_NUDGE
    update = send_settings.needs_update(limits, rep)
    latest = limits.get("download_version")
    return SendForMe(
        on=on, connected=send_settings.has_watchtower(rep), mode=rep.mode if rep else "auto", approved=approved, open_linkedin=on and approved > 0 and paused is None and quiet and not update and send_settings.in_hours(limits, rep, now), paused_until=paused,
        update_required=update, min_version=limits["min_version"], version=versions.number_of(rep.last_client) if rep else None, download_url=send_settings.download_url(limits),
        latest_version=latest, whats_new=limits.get("download_notes"), update_available=not update and bool(latest) and versions.older_than(rep.last_client if rep else None, latest),
    )  # fmt: skip


async def for_contact(session: AsyncSession, contact_id: uuid.UUID) -> SendForContact:
    """The furthest any rep has got with this person, and exactly what was sent."""
    links = (await session.scalars(select(ContactLinkedInLinkRecord.status).where(ContactLinkedInLinkRecord.contact_id == contact_id))).all()
    order = ("replied", "accepted", "request_sent")
    reached = {_LINK_STATUS[status] for status in links if status in _LINK_STATUS}
    status = next((name for name in order if name in reached), "not_sent")
    rows = (await session.scalars(select(_q).where(_q.contact_id == contact_id, _q.status != "cancelled").order_by(_q.approved_at.desc()).limit(20))).all()
    return SendForContact(status=status, label=_LABELS[status], steps=[SentStep(kind=row.kind, text=row.text, status=row.status, detail=row.detail, approved_at=row.approved_at, sent_at=row.sent_at) for row in rows])


async def save_rep(session: AsyncSession, user_id: uuid.UUID, enabled: bool | None, mode: str | None, now: datetime, *, timezone_set: str | None = None, sets_zone: bool = False) -> None:
    if await session.get(UserRecord, user_id) is None:
        raise NotFound("That person doesn't exist.")
    rep = await send_settings.rep_of(session, user_id)
    if sets_zone:
        if timezone_set and str(timing.zone(timezone_set, "")) != timezone_set:
            raise Unprocessable("That isn't a time zone we know.")
        rep.timezone_set = timezone_set or None
    if enabled is not None:
        rep.enabled = enabled
    if mode is not None:
        rep.mode = mode
    rep.updated_at = now
    await session.commit()


class Sending(NamedTuple):
    """A draft's latest queue item, as Review & send reads it."""

    chip: str | None = None
    why: str | None = None
    status: str | None = None
    attempts: int = 0
    planned_at: datetime | None = None


def planned(limits: dict, rep: LinkedInSendRepRecord | None, not_before: datetime | None, now: datetime) -> datetime:
    """When Watchtower is next due to send it: not before its own time or the rep's pause, inside the rep's working hours.
    An estimate: it also needs their browser open, and room under the day's limits."""
    paused = send_settings.active_pause(rep, now)
    return send_settings.first_in_hours(rep, limits, max(at for at in (now, not_before, paused) if at is not None))


async def statuses_for(session: AsyncSession, draft_ids: list[uuid.UUID], now: datetime | None = None) -> dict[uuid.UUID, Sending]:
    """Each draft's latest queue item, as Review & send's chip: Waiting, Sent or Failed, and why; with ``now``, when a waiting one is due to go."""
    if not draft_ids:
        return {}
    link = ContactLinkedInLinkRecord
    rows = (await session.execute(
        select(_q.draft_id, _q.status, _q.detail, _q.kind, _q.attempts, _q.not_before, _q.rep_user_id, link.status.label("link")).outerjoin(link, (link.contact_id == _q.contact_id) & (link.user_id == _q.rep_user_id))
        .where(_q.draft_id.in_(draft_ids), _q.status != "cancelled").order_by(_q.approved_at)
    )).all()  # fmt: skip
    waiting = {row.rep_user_id for row in rows if row.status == APPROVED and row.rep_user_id}
    limits = await send_settings.load(session) if waiting and now is not None else {}
    reps = {rep.user_id: rep for rep in (await session.scalars(select(LinkedInSendRepRecord).where(LinkedInSendRepRecord.user_id.in_(waiting)))).all()} if limits else {}
    found: dict[uuid.UUID, Sending] = {}
    for row in rows:
        accepted = row.status == SENT and row.kind == "connect" and row.link in ("connected", "messaged", "replied")
        when = planned(limits, reps.get(row.rep_user_id), row.not_before, now) if limits and now is not None and row.status == APPROVED else None
        found[row.draft_id] = Sending("Accepted" if accepted else chip(row.status), row.detail if row.status not in (*OPEN, SENT) else None, row.status, row.attempts, when)
    return found
