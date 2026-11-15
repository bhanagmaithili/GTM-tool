"""From the calendar to the deal (spec 33.1, 33.2): what's newly booked, and what's due before each meeting."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import String, Text, and_, column, func, or_, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.dealcycle import store, tell, which_deal, zones
from gtm.modules.dealcycle.closed import closed_stages
from gtm.modules.dealcycle.models import DealStateRecord, MeetingStateRecord
from gtm.modules.dealcycle.vocabulary import (
    BELL_NUDGE, BOOKED, BRIEF_REFRESH, EVENT_MEETING, FIRST_DEAL_STAGES, FOLLOWUP, IMPORTED_SOURCE, MISSING, NO_SHOW, PARTNER_FIRST_STAGE, REPLY, SLOT, WAITING, WATCH_TIMEZONE, WON_STAGE, first_stage_for,
)  # fmt: skip
from gtm.modules.accounts.models import CompanyWorkspaceRecord
from gtm.modules.deals import partner_stages
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.deals.origin import source_of
from gtm.modules.meetings import deal_date
from gtm.modules.meetings.work import hidden_ids, series_of, settled_ids
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.domains import is_ours, is_test_prospect
from gtm.platform import workspace
from gtm.platform.identity import UserRecord

_s = MeetingStateRecord
_m = table(
    "meetings", column("id", UUID(as_uuid=True)), column("title", String), column("company_id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("scheduled_at"), column("ends_at"), column("time_zone", String), column("status", String), column("attendees", JSONB),
    column("owner_user_id", UUID(as_uuid=True)), column("is_internal"), column("external_source", String), column("external_source_id", String), column("created_at"), column("workspace", String), column("meeting_type", String),
)  # fmt: skip
_activities = table("activities", column("deal_id", UUID(as_uuid=True)), column("type", String), column("email_from", Text), column("created_at"))
BATCH = 40
DEFAULT_LENGTH = timedelta(hours=1)
EVENING_HOUR = 17
MORNING_HOUR = 8
_NOT_TRACKED = "skipped"
BRIEF_RETRY_AFTER = timedelta(hours=6)
BRIEF_RETRIES = 3
_ENDED_WITH_NOTHING = ("no_result", "failed")


def _words(text: str) -> str:
    return f" {' '.join(re.sub(r'[^a-z0-9]+', ' ', (text or '').lower()).split())} "


async def _ae_accounts(session: AsyncSession) -> list[tuple[uuid.UUID, str, str]]:
    """AEs' accounts with their names as words. Read once a scan, as every meeting with no account is compared with all of them."""
    if workspace.current(session) == workspace.PARTNER:  # a partner run matches the accounts that have a partner AE, never the Sales owners'
        rows = (await session.execute(select(AccountRecord.id, AccountRecord.name).join(CompanyWorkspaceRecord, CompanyWorkspaceRecord.company_id == AccountRecord.id).where(CompanyWorkspaceRecord.workspace == workspace.PARTNER, CompanyWorkspaceRecord.ae_id.is_not(None)))).all()
        return [(row.id, row.name, _words(row.name)) for row in rows]
    rows = (await session.execute(select(AccountRecord.id, AccountRecord.name).join(UserRecord, UserRecord.id == AccountRecord.assigned_to_id).where(UserRecord.role.in_(("ae", "sales_head"))))).all()
    return [(row.id, row.name, _words(row.name)) for row in rows]


async def _title_match(session: AsyncSession, title: str, accounts: list[tuple[uuid.UUID, str, str]]) -> AccountRecord | None:
    """The event title names an AE's account, and only one. Short names and ties are left alone rather than guessed at (spec 33.1)."""
    wanted = _words(title)
    if wanted == "  ":
        return None
    hits = [(account_id, name) for account_id, name, words in accounts if len(words.strip()) >= 4 and words in wanted]
    longest = max((len(name) for _, name in hits), default=0)
    best = [account_id for account_id, name in hits if len(name) == longest]
    return await session.get(AccountRecord, best[0]) if len(best) == 1 else None


async def _series_already_tracked(session: AsyncSession) -> set[str]:
    rows = await session.scalars(select(_m.c.external_source_id).select_from(_m).join(_s, _s.meeting_id == _m.c.id).where(_s.notes_state != _NOT_TRACKED))
    return {series for series in map(series_of, rows.all()) if series}


async def _series_already_asked(session: AsyncSession, meeting_id: uuid.UUID, *, before: datetime | None = None) -> bool:
    series = series_of(await session.scalar(select(_m.c.external_source_id).where(_m.c.id == meeting_id)))
    if series is None:
        return False
    asked = select(_s.meeting_id).join(_m, _m.c.id == _s.meeting_id).where(_m.c.external_source_id.startswith(f"{series}_", autoescape=True), _s.brief_requested_at.is_not(None))
    if before is not None:
        asked = asked.where(_s.scheduled_at < before)
    return bool(await session.scalar(asked.limit(1)))


async def _brief_ask_went_nowhere(session: AsyncSession, state: MeetingStateRecord, deal: DealRecord, now: datetime) -> bool:
    """The last ask for this meeting's brief ended with nothing, and no brief's been written since. One retry per meeting per 6 hours and at most 3, so a broken workflow can't loop. A repeating invite retries only its earliest meeting, and a customer's deal isn't asked again, as that would draft them an intro."""
    if now - state.brief_requested_at < BRIEF_RETRY_AFTER:
        return False
    cycle = await session.get(DealStateRecord, deal.id)
    if cycle is not None and cycle.brief_at is not None and cycle.brief_at >= state.brief_requested_at:
        return False
    asks = (await session.scalars(select(StudioRunRecord.status).where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.request["event"].astext == BOOKED, StudioRunRecord.request["meeting_id"].astext == str(state.meeting_id)).order_by(StudioRunRecord.queued_at.desc()))).all()
    if not asks or asks[0] not in _ENDED_WITH_NOTHING or len(asks) > BRIEF_RETRIES:
        return False
    if await _series_already_asked(session, state.meeting_id, before=state.scheduled_at):
        return False
    return deal.company_id is None or not await session.scalar(select(DealRecord.id).where(DealRecord.company_id == deal.company_id, DealRecord.stage == WON_STAGE, DealRecord.deleted_at.is_(None)).limit(1))


async def _new_partner_deal(session: AsyncSession, row: Any, account: AccountRecord, now: datetime) -> DealRecord | None:
    """A partner meeting on a partner account with no open partner deal makes one (Rakesh, 14 Nov 2026), at the partner pipeline's first meeting stage.

    Its AE and SDR are the account's partner owners, never its Sales ones. Only a partner run gets here, and its deals are the partner ones: a Sales deal
    on the same company is no reason not to make it. An account with no partner AE, or a pipeline without that stage, is left alone rather than guessed at.
    """
    partner_row = await session.scalar(select(CompanyWorkspaceRecord).where(CompanyWorkspaceRecord.company_id == account.id, CompanyWorkspaceRecord.workspace == workspace.PARTNER))
    if partner_row is None or partner_row.ae_id is None or PARTNER_FIRST_STAGE not in await partner_stages.ids(session):
        return None
    owner = await session.get(UserRecord, partner_row.ae_id)
    if owner is None or not owner.is_active:
        return None
    sdr = await session.get(UserRecord, partner_row.sdr_id) if partner_row.sdr_id else None
    deal_id = uuid.uuid4()
    deal = DealRecord(id=deal_id, company_id=account.id, name=f"{account.name} - Partnership", pipeline_type="deal", stage=PARTNER_FIRST_STAGE, assigned_to_id=owner.id, sdr_id=sdr.id if sdr is not None and sdr.is_active else None, stage_entered_at=now, days_in_stage=0, source=source_of(), email_cc_alias=f"deal-{deal_id.hex[:12]}", tags=[], use_case=[], created_at=now, updated_at=now)
    session.add(deal)
    await session.flush()
    session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal.id, from_stage=None, to_stage=deal.stage, changed_by_id=None, changed_at=now, reason="A meeting was booked with this partner account.", source="deal_cycle"))
    await tell.nudge(session, owner.id, BELL_NUDGE, f"New partner deal: {deal.name}", f"Created because of the meeting \"{row.title}\".", deal, now, dedupe=f"deal-created:{deal.id}")
    return deal


async def _deal_for(session: AsyncSession, row: Any, accounts: list[tuple[uuid.UUID, str, str]], now: datetime) -> DealRecord | None:
    if workspace.current(session) not in (workspace.SALES, workspace.PARTNER):
        return None  # deals exist in Sales and Partnerships only: a meeting seen from another workspace never makes or picks one
    shut = await closed_stages(session)
    partner = workspace.current(session) == workspace.PARTNER
    if row.deal_id:
        linked = await session.get(DealRecord, row.deal_id)
        # A partner run only ever works partner deals: a Sales deal linked to the meeting is not its deal.
        other_side = partner and (linked is None or linked.workspace != workspace.PARTNER)
        # A meeting on a closed deal isn't for that deal: it's a new conversation, or a customer's.
        if not other_side and (linked is None or linked.stage not in shut):
            return linked
    account = await session.get(AccountRecord, row.company_id) if row.company_id else await _title_match(session, row.title or "", accounts)
    if account is None:
        return None
    existing = (await session.scalars(select(DealRecord).where(DealRecord.company_id == account.id, DealRecord.deleted_at.is_(None), DealRecord.stage.not_in(shut)).order_by(DealRecord.updated_at.desc()))).all()
    # More than one open deal: the most recently worked, or by the invite when the account really has several threads, else the Sales owner is asked.
    deal = (await which_deal.choose(session, row, account, list(existing), now)) if len(existing) > 1 else existing[0] if existing else None
    if len(existing) > 1 and deal is None:
        return None
    if deal is None:
        # A booth meeting at an event is a conversation, not a demo: it never makes a deal. A demo booked afterwards does, as before.
        if (row.meeting_type or "").strip().lower() == EVENT_MEETING:
            return None
        if await session.scalar(select(DealRecord.id).where(DealRecord.company_id == account.id, DealRecord.stage == WON_STAGE, DealRecord.deleted_at.is_(None)).limit(1)):
            return None
        if partner:
            deal = await _new_partner_deal(session, row, account, now)
            if deal is None:
                return None
            await session.execute(update(_m).where(_m.c.id == row.id).values(deal_id=deal.id, company_id=account.id))
            await deal_date.refresh(session, [deal.id], now)
            return deal
        owner = await session.get(UserRecord, account.assigned_to_id) if account.assigned_to_id else None
        if owner is None or owner.role not in ("ae", "sales_head"):
            return None
        deal_id = uuid.uuid4()
        deal = DealRecord(id=deal_id, company_id=account.id, name=f"{account.name} - Beacon", pipeline_type="deal", stage=first_stage_for(row.meeting_type), assigned_to_id=owner.id, sdr_id=account.sdr_id, stage_entered_at=now, days_in_stage=0, source=source_of(marketing=account.lead_origin == "marketing", channel=account.marketing_channel), email_cc_alias=f"deal-{deal_id.hex[:12]}", tags=[], use_case=[], created_at=now, updated_at=now)
        session.add(deal)
        await session.flush()
        session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal.id, from_stage=None, to_stage=deal.stage, changed_by_id=None, changed_at=now, reason="A meeting was booked with this account.", source="deal_cycle"))
        await tell.nudge(session, owner.id, BELL_NUDGE, f"New deal: {deal.name}", f"Created because of the meeting \"{row.title}\".", deal, now, dedupe=f"deal-created:{deal.id}")
    await session.execute(update(_m).where(_m.c.id == row.id).values(deal_id=deal.id, company_id=account.id))
    await deal_date.refresh(session, [deal.id], now)
    return deal


async def scan_booked(session: AsyncSession, now: datetime) -> int:
    """New meetings with someone outside: link the deal, and ask for the brief and the intro. If Studio can't take it yet, it's tried again.

    A repeating invite is one booking: its first meeting counts, and the rest are noted so they aren't looked at again. A customer's calls and what a rep ignored aren't a booking at all.
    Soonest first, a batch at a time. A meeting that can't get a deal yet is looked at again next time and doesn't use up the batch, so however many there are, one that can still gets its brief.
    """
    known = select(_s.meeting_id)
    rows = (await session.execute(
        select(_m.c.id, _m.c.title, _m.c.company_id, _m.c.deal_id, _m.c.scheduled_at, _m.c.ends_at, _m.c.attendees, _m.c.external_source_id, _m.c.meeting_type).where(_m.c.id.not_in(known), _m.c.external_source == "google_calendar", _m.c.status == "scheduled", _m.c.scheduled_at > now, func.coalesce(_m.c.is_internal, False).is_(False), _m.c.id.not_in(settled_ids()), workspace.mine(_m.c.workspace, session)).order_by(_m.c.scheduled_at)
    )).all()  # fmt: skip
    tracked = await _series_already_tracked(session)
    accounts = await _ae_accounts(session) if rows else []
    seen = taken = 0
    for row in rows:
        if taken == BATCH:
            break
        deal = await _deal_for(session, row, accounts, now)
        if deal is None or deal.deleted_at is not None:
            continue
        taken += 1
        earlier = await session.scalar(select(func.count()).select_from(_m).where(_m.c.deal_id == deal.id, _m.c.id != row.id, _m.c.scheduled_at < row.scheduled_at, _m.c.status != "cancelled")) or 0
        series = series_of(row.external_source_id)
        repeat = series in tracked
        state = _s(meeting_id=row.id, deal_id=deal.id, scheduled_at=row.scheduled_at, ends_at=row.ends_at or row.scheduled_at + DEFAULT_LENGTH, is_first=earlier == 0, notes_state=_NOT_TRACKED if repeat else WAITING, created_at=now)
        session.add(state)
        await session.flush()
        if repeat:
            continue
        if series:
            tracked.add(series)
        seen += 1
        if await store.queue_run(session, deal, BOOKED, now, meeting_id=row.id) is not None:
            state.brief_requested_at = now
    await session.commit()
    return seen


async def scan_moved_to_demo(session: AsyncSession, started_at: datetime | None, now: datetime) -> int:
    """A deal someone moved to Demo or Discovery scheduled before any invite turned up still gets its brief and intro. Once, and nothing from before the deal cycle."""
    if started_at is None:
        return 0
    deals = (await session.scalars(select(DealRecord).where(DealRecord.stage.in_(FIRST_DEAL_STAGES), DealRecord.deleted_at.is_(None), DealRecord.stage_entered_at >= started_at, DealRecord.source.is_distinct_from(IMPORTED_SOURCE), DealRecord.id.not_in(select(_s.deal_id)), DealRecord.id.not_in(select(DealStateRecord.deal_id).where(DealStateRecord.moved_brief_at.is_not(None)))).limit(BATCH))).all()
    queued = 0
    for deal in deals:
        if await store.queue_run(session, deal, BOOKED, now) is not None:
            (await store.state_of(session, deal.id)).moved_brief_at = now
            queued += 1
    await session.commit()
    return queued


async def _forget_asking_for_new_times(session: AsyncSession, state: MeetingStateRecord) -> None:
    cycle = await session.get(DealStateRecord, state.deal_id)
    if cycle is not None and cycle.pending_calendar:
        cycle.pending_calendar = [item for item in cycle.pending_calendar if item.get("kind") != NO_SHOW or item.get("meeting_id") != str(state.meeting_id)]


async def keep_in_step(session: AsyncSession, now: datetime) -> int:
    """A meeting that moved takes its clocks with it, and however late it moves, asking for the old time's notes stops and the new time starts over. So does a no-show moved ahead, once its row's back to scheduled, as notes.check would take a waiting meeting whose row says no-show for a new one. One that's been cancelled needs nothing more."""
    on_again = and_(_s.notes_state == NO_SHOW, func.coalesce(_m.c.status, "scheduled") == "scheduled")
    rows = (await session.execute(select(_s, _m.c.scheduled_at, _m.c.ends_at, _m.c.status).join(_m, _m.c.id == _s.meeting_id).where(or_(and_(_s.scheduled_at > now - timedelta(days=1), _s.notes_state == WAITING), and_(_m.c.scheduled_at > now, or_(_s.notes_state.in_((WAITING, MISSING)), on_again)))))).all()
    changed = 0
    for state, scheduled_at, ends_at, status in rows:
        if status == "cancelled":
            state.notes_state = "skipped"
            changed += 1
        elif scheduled_at is not None and scheduled_at != state.scheduled_at:
            if state.notes_state == NO_SHOW:
                await _forget_asking_for_new_times(session, state)
            state.scheduled_at, state.ends_at, state.evening_refresh_at, state.day_before_at = scheduled_at, ends_at or scheduled_at + DEFAULT_LENGTH, None, None
            state.notes_state, state.missing_told_at = WAITING, None
            changed += 1
        elif ends_at is not None and ends_at != state.ends_at:
            state.ends_at = ends_at
            changed += 1
    await session.commit()
    return changed


def _previous_workday(day: Any) -> Any:
    before = day - timedelta(days=1)
    while before.weekday() >= 5:
        before -= timedelta(days=1)
    return before


def _accepted(attendees: Any, ours: set[str]) -> bool:
    theirs = [item for item in (attendees if isinstance(attendees, list) else []) if isinstance(item, dict) and str(item.get("email") or "").lower() not in ours]
    return any(item.get("response") == "accepted" for item in theirs)


def _past_the_evening_before(local: datetime, meeting_day: Any) -> bool:
    day_before = _previous_workday(meeting_day)
    return local.date() > day_before or (local.date() == day_before and local.hour >= EVENING_HOUR)


async def before_meetings(session: AsyncSession, now: datetime) -> dict[str, int]:
    """Retries of the first ask, another ask when one ended with nothing, the brief refreshed the evening before on the invite's clock, and the follow-up on the morning of the prospect's day before if their questions are unanswered."""
    rows = (await session.scalars(select(_s).where(_s.scheduled_at > now, _s.scheduled_at <= now + timedelta(days=5), _s.notes_state == WAITING, _s.meeting_id.not_in(hidden_ids())))).all()
    ours = {email.lower() for email in (await session.scalars(select(UserRecord.email))).all()}
    done = {"briefs": 0, "refreshes": 0, "followups": 0}
    shut = await closed_stages(session)
    for state in rows:
        deal = await session.get(DealRecord, state.deal_id)
        if deal is None or deal.deleted_at is not None or deal.stage in shut:
            continue
        if state.brief_requested_at is None:
            if await _series_already_asked(session, state.meeting_id):
                state.notes_state = _NOT_TRACKED
                continue
            if await store.queue_run(session, deal, BOOKED, now, meeting_id=state.meeting_id) is not None:
                state.brief_requested_at = now
                done["briefs"] += 1
            continue
        if await _brief_ask_went_nowhere(session, state, deal, now):
            if await store.queue_run(session, deal, BOOKED, now, meeting_id=state.meeting_id) is not None:
                state.brief_requested_at = now
                done["briefs"] += 1
            continue
        invite = (await session.execute(select(_m.c.attendees, _m.c.time_zone).where(_m.c.id == state.meeting_id))).first()
        attendees = invite.attendees if invite is not None else None
        prospect = await zones.prospect_zone(session, deal, attendees)
        theirs = zones.in_zone(now, prospect)
        their_day_before = _previous_workday(zones.in_zone(state.scheduled_at, prospect).date())
        if state.day_before_at is None and state.answered_at is None and theirs.date() == their_day_before and theirs.hour >= MORNING_HOUR and not (state.out_of_office_until and state.out_of_office_until > theirs.date()):
            accepted = _accepted(attendees, ours)
            if await store.queue_run(session, deal, FOLLOWUP, now, meeting_id=state.meeting_id, extra={"needed": ["deal.followup_accepted" if accepted else "deal.followup_not_accepted"], "invite_accepted": accepted}) is not None:
                state.day_before_at = now
                done["followups"] += 1
                continue
        event_zone = zones.known_zone(invite.time_zone if invite is not None else None) or WATCH_TIMEZONE
        local = zones.in_zone(now, event_zone)
        # A Monday meeting's day before is Friday, so one that missed its Friday catches up at any point after that evening, until it starts. Waiting for another evening could mean there isn't one before the meeting.
        if state.evening_refresh_at is None and _past_the_evening_before(local, zones.in_zone(state.scheduled_at, event_zone).date()) and await store.queue_run(session, deal, BRIEF_REFRESH, now, meeting_id=state.meeting_id) is not None:
            state.evening_refresh_at = now
            done["refreshes"] += 1
    await session.commit()
    return done


async def scan_inbound(session: AsyncSession, started_at: datetime | None, now: datetime) -> int:
    """A new email from outside on a live deal: a run reads it. Our own mail isn't a reason for one."""
    if started_at is None:
        return 0
    # Our people's own domains, our outreach inboxes' and every alias of Beacon's, the same as engagement counts as us: an alias's mail mustn't start a draft answering ourselves.
    domains = {email.rsplit("@", 1)[-1].lower() for email in (await session.scalars(select(UserRecord.email).where(UserRecord.is_active.is_(True)))).all() if "@" in email}
    domains |= {domain.lower() for domain in (await session.scalars(select(OutreachInboxRecord.domain).distinct())).all() if domain}
    a = _activities.c
    since = max(started_at, now - timedelta(days=2))
    rows = (await session.execute(select(a.deal_id, a.email_from, func.max(a.created_at)).where(a.type == "email", a.deal_id.is_not(None), a.created_at >= since, a.email_from.is_not(None)).group_by(a.deal_id, a.email_from))).all()
    newest: dict[uuid.UUID, datetime] = {}
    for deal_id, sender, at in rows:
        if is_test_prospect(sender) or not (is_ours(sender) or str(sender).rsplit("@", 1)[-1].strip(" >").lower() in domains):
            newest[deal_id] = max(newest.get(deal_id, at), at)
    queued = 0
    shut = await closed_stages(session)
    for deal_id, at in newest.items():
        state = await store.state_of(session, deal_id)
        if state.emails_seen_until is not None and at <= state.emails_seen_until:
            continue
        deal = await session.get(DealRecord, deal_id)
        if deal is None or deal.deleted_at is not None or deal.stage in shut:
            state.emails_seen_until = at
            continue
        next_meeting = await session.scalar(select(_s.meeting_id).join(_m, _m.c.id == _s.meeting_id).where(_s.deal_id == deal_id, _s.scheduled_at > now, _m.c.status != "cancelled").order_by(_s.scheduled_at).limit(1))
        if await store.queue_run(session, deal, REPLY, now, meeting_id=next_meeting) is not None:
            state.emails_seen_until = at
            queued += 1
    await session.commit()
    return queued
