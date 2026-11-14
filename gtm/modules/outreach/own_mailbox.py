"""Who an email goes from. Someone on a live deal hears from the rep's own mailbox, never an outreach inbox, and what a card shows is what the sender will do.

Rakesh, 2026-11-02: "any email we are sending to them, on a deal, that is on and after demo scheduled, it has to go from their beacon.li email, not from the outreach inboxes".
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages
from gtm.modules.deals.models import DealContactRecord, DealRecord
from gtm.modules.mailboxes.models import connections as _connections
from gtm.modules.outreach import from_options, inbox_limits as limits
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.vocabulary import EMAIL_CHANNELS, REPLY_EMAIL
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, timing
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import outreach_settings

_d = OutreachDraftRecord
_i = OutreachInboxRecord
# How the sender knows to take it from the rep's own mailbox.
OWN = "own_mailbox"
OWN_KIND, OUTREACH_KIND = "own", "outreach"
PERSONAL = "personal"
FIRST_LIVE_STAGE, LAST_LIVE_STAGE = "demo_scheduled", "closed_won"
NO_OWN_GMAIL = "They're on a live deal, so this goes from the rep's own email and not an outreach inbox. That Gmail isn't connected, so it waits until it is."
NO_INBOX_YET = "No outreach inbox can send this yet."


def live_stage_ids(pipeline: stages.PipelineSettings) -> set[str]:
    """Demo scheduled and everything after it, up to and including won, in the workspace's own order. What's lost or parked, and what comes before a demo, doesn't count."""
    ids = [stage.id for stage in pipeline.stages]
    if FIRST_LIVE_STAGE in ids and LAST_LIVE_STAGE in ids and ids.index(FIRST_LIVE_STAGE) < ids.index(LAST_LIVE_STAGE):
        stretch = pipeline.stages[ids.index(FIRST_LIVE_STAGE) : ids.index(LAST_LIVE_STAGE) + 1]
        return {stage.id for stage in stretch if stage.group == "active" or stage.id == LAST_LIVE_STAGE}
    return {*pipeline.funnel.get("active", []), LAST_LIVE_STAGE} - pipeline.closed_ids | {LAST_LIVE_STAGE}


async def on_live_deals(session: AsyncSession, contact_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """Who among these is on a live deal, or at the account of one."""
    wanted = list({contact_id for contact_id in contact_ids if contact_id})
    if not wanted:
        return set()
    live = live_stage_ids(await stages.load(session))
    rows = await session.execute(
        select(ProspectRecord.id).outerjoin(DealContactRecord, DealContactRecord.contact_id == ProspectRecord.id)
        .join(DealRecord, or_(DealRecord.id == DealContactRecord.deal_id, DealRecord.company_id == ProspectRecord.company_id))
        .where(ProspectRecord.id.in_(wanted), DealRecord.stage.in_(live), DealRecord.deleted_at.is_(None))
    )  # fmt: skip
    return set(rows.scalars().all())


async def main_addresses(session: AsyncSession, user_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """Each person's main mailbox, the first they connected. An alternate is never the one that sends."""
    wanted = list({user_id for user_id in user_ids if user_id})
    if not wanted:
        return {}
    rows = await session.execute(select(_connections.c.user_id, _connections.c.email_address).where(_connections.c.user_id.in_(wanted), _connections.c.is_active.is_(True)).order_by(_connections.c.connected_at.desc().nulls_first()))
    return dict(rows.tuples().all())


async def main_signatures(session: AsyncSession, user_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """What each person's main mailbox signs with. The same mailbox main_addresses says sends."""
    wanted = list({user_id for user_id in user_ids if user_id})
    if not wanted:
        return {}
    rows = await session.execute(select(_connections.c.user_id, _connections.c.signature).where(_connections.c.user_id.in_(wanted), _connections.c.is_active.is_(True)).order_by(_connections.c.connected_at.desc()))
    return {user_id: signature for user_id, signature in rows.tuples().all() if (signature or "").strip()}


@dataclass(frozen=True)
class Route:
    """Where an email is going from, as the sender will do it."""

    kind: str
    email: str | None
    signature: str | None = None
    note: str | None = None
    inbox_id: uuid.UUID | None = None
    # The From drop-down (spec 49.6), when the rep has more than one identity and this one's From isn't settled.
    choices: tuple[Any, ...] = ()


@dataclass
class OwnSender:
    """The rep's own mailbox, standing where an outreach inbox would as an email is taken. It keeps no counts: a person approved each one."""

    user_id: uuid.UUID
    email: str
    id: uuid.UUID | None = None
    signature: str | None = None
    sent_today: int = 0
    next_send_at: datetime | None = None
    counted_on: Any = None
    updated_at: datetime | None = None


def _inbox_answered(draft: OutreachDraftRecord) -> uuid.UUID | None:
    found = ((draft.inputs or {}).get("answers") or {}).get("inbox_id") if draft.channel == REPLY_EMAIL else None
    return uuid.UUID(found) if found else None


async def _last_inboxes(session: AsyncSession, contact_ids: list[uuid.UUID]) -> dict[tuple[uuid.UUID, uuid.UUID], uuid.UUID]:
    """By person and rep: the rep's own inbox that person last heard from (placing.sticky_inbox, for many at once)."""
    rows = await session.execute(select(_d.contact_id, _i.user_id, _d.outreach_inbox_id).join(_i, _i.id == _d.outreach_inbox_id).where(_d.contact_id.in_(contact_ids), _d.channel == "email", _d.sent_at.is_not(None)).order_by(_d.sent_at))
    return {(contact, owner): inbox for contact, owner, inbox in rows.tuples().all()}


async def routes_for(session: AsyncSession, pairs: list[tuple[OutreachDraftRecord, EnrollmentRecord]], now: datetime) -> dict[uuid.UUID, Route]:
    """For each email here, what the sender would do with it now. An unplaced one with several inboxes names the one with the most room, which is the one it would take."""
    emails = [(draft, enrollment) for draft, enrollment in pairs if draft.channel in EMAIL_CHANNELS]
    if not emails:
        return {}
    contacts = [draft.contact_id for draft, _ in emails]
    live = await on_live_deals(session, contacts)
    mains = await main_addresses(session, [enrollment.sender_id for _, enrollment in emails])
    signs = await main_signatures(session, [enrollment.sender_id for _, enrollment in emails])
    inboxes = {inbox.id: inbox for inbox in (await session.scalars(select(_i))).all()}
    sticky = await _last_inboxes(session, contacts)
    conf = await engine.settings(session)
    outreach, today = outreach_settings(conf), await limits.days_for(session, conf, now, {inbox.user_id for inbox in inboxes.values()})
    aliases = list(inboxes.values())  # all of them: an alias shares the limit of the mailbox it sends through
    menus = await from_options.choices(session, [(draft, enrollment) for draft, enrollment in emails if draft.contact_id not in live and draft.send_via not in (PERSONAL, OWN)], sticky, now)
    routes: dict[uuid.UUID, Route] = {}
    for draft, enrollment in emails:
        own = Route(OWN_KIND, mains.get(enrollment.sender_id), signs.get(enrollment.sender_id), note=None if mains.get(enrollment.sender_id) else NO_OWN_GMAIL)
        # What's gone stays as it went. Up to then, the rule for a live deal comes first, ahead of the inbox they wrote to.
        went_from_own = draft.sent_at is not None and draft.outreach_inbox_id is None
        if went_from_own or (draft.sent_at is None and (draft.send_via in (PERSONAL, OWN) or draft.contact_id in live)):
            routes[draft.id] = own
            continue
        placed = draft.outreach_inbox_id if draft.sent_at or draft.status == "scheduled" else None
        chosen = inboxes.get(placed or _inbox_answered(draft) or sticky.get((draft.contact_id, enrollment.sender_id)))
        picked = inboxes.get(draft.chosen_inbox_id)
        if chosen is None and picked is not None and picked.user_id == enrollment.sender_id and limits.cap_today(picked, outreach, now) > 0:
            chosen = picked
        if chosen is None:
            able = [inbox for inbox in inboxes.values() if inbox.user_id == enrollment.sender_id and limits.cap_today(inbox, outreach, now) > 0]
            chosen = max(able, key=lambda inbox: limits.room_with_mailbox(inbox, aliases, outreach, now, today)) if able else None
        menu = tuple(menus.get(draft.id, ()))
        routes[draft.id] = Route(OUTREACH_KIND, chosen.send_as_address or chosen.email, chosen.signature, inbox_id=chosen.id, choices=menu) if chosen is not None else Route(OUTREACH_KIND, None, note=NO_INBOX_YET, choices=menu)
    return routes


def place(draft: OutreachDraftRecord, enrollment: EnrollmentRecord, sequence: SequenceRecord, run: RunRecord | None, address: str | None, conf: dict[str, Any], now: datetime) -> None:
    """On a live deal, it goes from their own mailbox when it's due. With no Gmail to send it, it waits and says so: it never falls back to an outreach inbox."""
    draft.outreach_inbox_id, draft.capacity_wait, draft.updated_at = None, False, now
    if address is None:
        draft.send_via, draft.send_note, draft.scheduled_for = None, NO_OWN_GMAIL, None
        return
    tz = timing.zone(enrollment.timezone, conf["workspace_timezone"])
    window = engine.window_of(conf, sequence, enrollment.timezone)
    earliest = max(now, run.due_at if run is not None and run.due_at else now, draft.send_after or now)
    draft.status, draft.send_via, draft.send_note, draft.scheduled_for = "scheduled", OWN, None, earliest if timing.in_window(earliest, tz, window) else timing.next_open(earliest, tz, window, 0)


async def claim(session: AsyncSession, now: datetime, prepare: Callable[[AsyncSession, Any, OutreachDraftRecord, dict[str, Any], datetime], Awaitable[Any]]) -> list[Any]:
    """What's due from reps' own mailboxes, one per person per minute. ``prepare`` is the sender's own last check on every email."""
    due = (await session.scalars(select(_d).where(_d.send_via == OWN, _d.status == "scheduled", _d.claimed_at.is_(None), _d.scheduled_for <= now).order_by(_d.scheduled_for).limit(20).with_for_update(skip_locked=True))).all()
    if not due:
        return []
    conf = await engine.settings(session)
    enrollments = {row.id: row for row in (await session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.id.in_({draft.enrollment_id for draft in due})))).all()}
    mains = await main_addresses(session, [enrollment.sender_id for enrollment in enrollments.values()])
    signs = await main_signatures(session, [enrollment.sender_id for enrollment in enrollments.values()])
    jobs = []
    busy: set[uuid.UUID] = set()
    for draft in due:
        rep = enrollments[draft.enrollment_id].sender_id if draft.enrollment_id in enrollments else None
        if rep is None or rep not in mains:
            draft.status, draft.send_via, draft.scheduled_for, draft.send_note, draft.updated_at = "approved", None, None, NO_OWN_GMAIL, now
        elif rep not in busy and (job := await prepare(session, OwnSender(rep, mains[rep], signature=signs.get(rep)), draft, conf, now)):
            busy.add(rep)
            jobs.append(job)
    return jobs
