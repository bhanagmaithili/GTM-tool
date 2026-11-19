"""Review & send, as one rep sees it (spec 21.6): what to answer, what's due, what's late, what's next, and what went today."""
from __future__ import annotations

import uuid
from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import gone
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.context import service as context_service
from gtm.modules.linkedin_send import settings as linkedin_settings, states as linkedin_states, views as linkedin_views
from gtm.modules.linkedin_send import loop_view as linkedin_loop, tags as linkedin_tags, verify as linkedin_verify
from gtm.modules.linkedin_send.vocabulary import current_note
from gtm.modules.outreach import address_hints, campaign, capacity, delivery, draft_check, fit_accounts, fit_hold, holds, meeting_note, own_mailbox, pauses, replies
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.hold_schemas import AccountHoldView
from gtm.modules.outreach.schemas import DraftAccount, DraftCard, DraftContact, DraftDetail, MessageCheck, ReviewPage, SendingFrom
from gtm.modules.outreach.waiting import split as waiting_split
from gtm.modules.outreach.vocabulary import CHANNEL_LABELS, EMAIL_CHANNELS, HAND_CHANNELS, LINKEDIN_CHANNELS, OPEN_DRAFT, PAUSE_REASONS, REPLY_CHANNELS, REPLY_KEY, SHOWN_UPCOMING, WRITTEN_CHANNELS
from gtm.modules.prospect_runs import email_views
from gtm.modules.prospect_runs.email_schemas import EmailCheck
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.timezones import their_zone
from gtm.modules.sequences import engine, rules, stops, timing
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord, StepRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_d = OutreachDraftRecord
_e = EnrollmentRecord
_SHOWN_SIGNALS = 3
_SHOWN_TOUCHES = 5


def _select():
    return (
        select(_d, _e, ProspectRecord, AccountRecord, RunRecord, StepRecord, SequenceRecord, OutreachInboxRecord.email).join(_e, _e.id == _d.enrollment_id).join(ProspectRecord, ProspectRecord.id == _d.contact_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
        .outerjoin(AccountRecord, AccountRecord.id == _d.account_company_id).outerjoin(RunRecord, RunRecord.id == _d.run_id).outerjoin(StepRecord, StepRecord.id == RunRecord.step_id).outerjoin(OutreachInboxRecord, OutreachInboxRecord.id == _d.outreach_inbox_id)
    )  # fmt: skip


async def _email_checks(session: AsyncSession, rows: list[Any], rep: uuid.UUID | None, now: datetime) -> dict[uuid.UUID, EmailCheck]:
    """The email flag and any check under way, for the people about to be emailed (spec 38)."""
    return await email_views.for_people(session, [(row[2], row[3]) for row in rows if row[0].channel in EMAIL_CHANNELS], rep, now)


async def _how_it_goes(session: AsyncSession, rows: list[Any], now: datetime) -> tuple[dict[uuid.UUID, own_mailbox.Route], dict[uuid.UUID, str]]:
    """Where each email goes from, and who'd sign it."""
    routes = await own_mailbox.routes_for(session, [(row[0], row[1]) for row in rows], now)
    senders = {row[1].sender_id for row in rows if row[1].sender_id}
    return routes, dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(senders)))).tuples().all()) if senders else {}


def _reads(draft: OutreachDraftRecord, contact: ProspectRecord, enrollment: EnrollmentRecord, route: own_mailbox.Route | None, names: dict[uuid.UUID, str]) -> tuple[str | None, MessageCheck | None]:
    """What the card shows, and how it reads. A stored draft reads as it will go, and takes that at Approve, so nothing's written just by looking. A rep's own words are left as they typed them."""
    if draft.channel not in WRITTEN_CHANNELS or draft.status not in OPEN_DRAFT or not (draft.body or "").strip():
        return draft.body, None
    checked = draft_check.check_words(draft.body, draft.channel, contact.first_name, names.get(enrollment.sender_id), signed=bool(route and route.signature))
    shown = draft.body if draft.edited else checked.text
    return shown, draft_check.read_out(checked, draft.body, edited=draft.edited, tone=draft_check.kept_tone(draft, shown), writing=draft_check.writing_flags(draft))


def _card(row: Any, totals: dict[uuid.UUID, int], sends: dict[uuid.UUID, linkedin_views.Sending] | None = None, checks: dict[uuid.UUID, EmailCheck] | None = None, going: tuple[dict[uuid.UUID, own_mailbox.Route], dict[uuid.UUID, str]] = ({}, {}), notes: dict[uuid.UUID, meeting_note.MeetingNote] | None = None, running: Collection[uuid.UUID] = (), tags: dict[uuid.UUID, linkedin_tags.WatchtowerTag] | None = None, loops: dict[uuid.UUID, linkedin_loop.LoopState] | None = None) -> DraftCard:
    draft, enrollment, contact, account, run, step, sequence, inbox_email = row
    sending = (sends or {}).get(draft.id, linkedin_views.Sending())
    state = delivery.of_draft(draft, sending if sending.status else None)
    routes, names = going
    route = routes.get(draft.id)
    body, reads = _reads(draft, contact, enrollment, route, names)
    link_state, clicked, confirmed = linkedin_states.state_of(draft) if draft.channel in LINKEDIN_CHANNELS else (None, None, None)
    return DraftCard(
        id=draft.id, enrollment_id=draft.enrollment_id, channel=draft.channel, channel_label=CHANNEL_LABELS.get(draft.channel, draft.channel), step_index=draft.step_index, step_total=totals.get(enrollment.version_id, 0), goal=step.goal if step is not None else None, sequence_name=sequence.name, status=draft.status,
        thread=draft.thread, subject=draft.subject, body=body, ps_line=draft.ps_line, edited=draft.edited, updated_with_signal=draft.updated_with_signal, drafting=draft.drafting_run_id is not None, error=draft.error, opened=draft.opened_at is not None,
        due_at=run.due_at if run is not None else draft.created_at, approved_at=draft.approved_at, scheduled_for=draft.scheduled_for, send_after=draft.send_after, sent_at=draft.sent_at, hold_reason=fit_hold.current(draft.hold_reason), task_id=run.task_id if run is not None else None,
        send_via=draft.send_via, inbox_email=inbox_email, capacity_wait=draft.capacity_wait, send_note=current_note(draft.send_note), bounced=draft.bounced_at is not None, watchtower=sending.chip, watchtower_detail=sending.why, watchtower_planned_at=sending.planned_at,
        linkedin_state=link_state, watchtower_tag=(tags or {}).get(draft.id), loop=(loops or {}).get(draft.id), linkedin_clicked_at=clicked, linkedin_confirmed_at=confirmed, linkedin_running=enrollment.sender_id in running,
        delivery_state=state, delivery_reason=fit_hold.current(draft.reason_text) or (draft.error if state == delivery.NEEDS_YOU else None), reason_code=draft.reason_code, next_attempt_at=draft.next_attempt_at, attempt=sending.attempts if draft.channel not in EMAIL_CHANNELS else draft.send_attempts, attempts_max=delivery.MAX_ATTEMPTS,
        contact=DraftContact(
            id=contact.id, name=contact.name, title=contact.title, email=contact.email, email_sendable=rules.can_be_emailed(contact), phone=contact.phone, phone_status=contact.phone_status or "unknown", linkedin_url=contact.linkedin_url, timezone=enrollment.timezone or their_zone(contact, account), buying_role=contact.buying_role,
            why_this_person=contact.why_this_person, email_check=(checks or {}).get(contact.id) if draft.channel in EMAIL_CHANNELS else None,
            thread_url=contact.linkedin_thread_url if draft.channel not in EMAIL_CHANNELS and contact.linkedin_thread_rep_id is not None and contact.linkedin_thread_rep_id == enrollment.sender_id else None,
        ),
        account=DraftAccount(id=account.id, name=account.name, domain=account.domain) if account is not None else None,
        sending_from=SendingFrom(kind=route.kind, email=route.email, note=route.note, signature=route.signature, inbox_id=route.inbox_id) if route is not None else None, message_check=reads,
        from_choices=list(route.choices) if route is not None else [], meeting_note=(notes or {}).get(contact.id),
    )  # fmt: skip


async def _totals(session: AsyncSession, rows: list[Any]) -> dict[uuid.UUID, int]:
    versions = {row[1].version_id for row in rows if row[1].version_id}
    if not versions:
        return {}
    return dict((await session.execute(select(StepRecord.version_id, func.count()).where(StepRecord.version_id.in_(versions)).group_by(StepRecord.version_id))).tuples().all())


async def card_of(session: AsyncSession, draft_id: uuid.UUID) -> DraftCard:
    row = (await session.execute(_select().where(_d.id == draft_id))).first()
    if row is None:
        raise NotFound("That draft isn't there any more.")
    now = utc_now_naive()
    notes = await meeting_note.for_cards(session, [(row[2], row[3])], now)
    card = _card(row, await _totals(session, [row]), await linkedin_views.statuses_for(session, [draft_id], now), await _email_checks(session, [row], row[1].sender_id, now), await _how_it_goes(session, [row], now), notes, await linkedin_states.running_reps(session, [row[1].sender_id], now), await linkedin_tags.for_drafts(session, [row[0]]), await linkedin_loop.for_drafts(session, [row[0]]))
    card.contact.email_sendable = rules.can_be_emailed(row[2], row[1].id in await stops.past_optout(session, [row[1].id]))
    if row[0].channel in LINKEDIN_CHANNELS and not row[2].linkedin_url:
        card.address_hint = (await address_hints.hints_for(session, [row[2].id])).get(row[2].id)
    return card


async def detail_of(session: AsyncSession, draft_id: uuid.UUID, now: datetime) -> DraftDetail:
    """What's behind a draft: the signals and touches a rep wants beside the words."""
    card = await card_of(session, draft_id)
    context = await context_service.for_contact(session, card.contact.id, now) or {}
    draft = await session.get(_d, draft_id)
    return DraftDetail(card=card, signals=(context.get("signals") or [])[:_SHOWN_SIGNALS], touches=(context.get("touches") or [])[:_SHOWN_TOUCHES], inputs=draft.inputs if draft else None)


def rep_for(actor: Actor, rep_id: uuid.UUID | None) -> uuid.UUID:
    if rep_id and rep_id != actor.user_id:
        if not actor.is_admin:
            raise Forbidden("You can only see your own.")
        return rep_id
    return actor.user_id


async def held_accounts(session: AsyncSession, rep: uuid.UUID, now: datetime) -> list[AccountHoldView]:
    return [
        AccountHoldView(id=hold.id, company_id=hold.company_id, company_name=name, reason=hold.reason, reason_label=PAUSE_REASONS.get(hold.reason, hold.reason), comment=hold.comment, resume_on=hold.resume_on, created_at=hold.created_at, review_status=hold.review_status)
        for hold, name in await holds.open_for(session, rep, now.date())
    ]


async def build(session: AsyncSession, actor: Actor, rep_id: uuid.UUID | None, tz_name: str | None, now: datetime) -> ReviewPage:
    rep = rep_for(actor, rep_id)
    person = await session.get(UserRecord, rep)
    if person is None:
        raise NotFound("That person doesn't exist.")
    start = timing.day_start(now, timing.zone(tz_name))
    end = start + timedelta(days=1)
    # A send that failed needs someone, until they try again or skip it.
    needs_someone = or_(_d.status.in_(OPEN_DRAFT), and_(_d.status == "failed", _d.bounced_at.is_(None), RunRecord.status == "attention"))
    # An answer to a reply waits here whatever's become of the campaign.
    # Nothing for someone on a deleted or merged account shows (accounts.gone): it's held, and isn't anyone's work.
    live = gone.not_gone(_e.contact_id)
    rows = (await session.execute(_select().where(_e.sender_id == rep, workspace.mine(_e.workspace), live, or_(_e.status == "active", _d.channel.in_(REPLY_CHANNELS)), SequenceRecord.reviewed.is_(True), needs_someone).order_by(func.coalesce(RunRecord.due_at, _d.created_at)))).all()
    sent = (await session.execute(_select().where(_e.sender_id == rep, workspace.mine(_e.workspace), live, SequenceRecord.reviewed.is_(True), or_(_d.status == "sent", _d.bounced_at.is_not(None)), _d.sent_at >= start).order_by(_d.sent_at.desc()))).all()
    totals = await _totals(session, [*rows, *sent])
    sends = await linkedin_views.statuses_for(session, [row[0].id for row in [*rows, *sent]], now)
    checks = await _email_checks(session, rows, rep, now)
    going = await _how_it_goes(session, [*rows, *sent], now)
    notes = await meeting_note.for_cards(session, [(row[2], row[3]) for row in rows], now)
    running = await linkedin_states.running_reps(session, [rep], now)
    tags = await linkedin_tags.for_drafts(session, [row[0] for row in [*rows, *sent]])
    loops = await linkedin_loop.for_drafts(session, [row[0] for row in [*rows, *sent]])
    # Steps to a Not a fit account or a rejected person never go (fit_hold), so the rep closes them from Needs you, before or after approving.
    held = await fit_hold.notes_for(session, {row[1].id for row in rows if row[0].channel not in REPLY_CHANNELS})
    past_optout = await stops.past_optout(session, {row[1].id for row in rows})
    hints = await address_hints.hints_for(session, [row[2].id for row in rows if row[0].channel in LINKEDIN_CHANNELS and not row[2].linkedin_url])
    groups: dict[str, list[DraftCard]] = {"replies": [], "due_today": [], "overdue": [], "approved": [], "upcoming": [], "watchtower": [], "needs_you": []}
    for row in rows:
        if fit_hold.is_account_level(held.get(row[1].id)) and row[0].channel not in REPLY_CHANNELS:
            continue  # The account has one card (fit_accounts), not one for each person and step.
        card = _card(row, totals, sends, checks, going, notes, running, tags, loops)
        card.contact.email_sendable = rules.can_be_emailed(row[2], row[1].id in past_optout)
        card.address_hint = hints.get(row[2].id)
        if (note := held.get(row[1].id)) and card.channel not in REPLY_CHANNELS and card.status != "checking" and card.delivery_state != delivery.NEEDS_YOU:
            card.delivery_state, card.delivery_reason, card.reason_code = delivery.NEEDS_YOU, note, fit_hold.CODE
        due = row[4].due_at if row[4] is not None else row[0].created_at
        if card.delivery_state == delivery.NEEDS_YOU:
            groups["needs_you"].append(card)
        elif card.status == "checking" or (card.status == "approved" and card.watchtower == "Waiting"):
            groups["watchtower"].append(card)
        elif card.status == "approved" and card.linkedin_state == linkedin_states.WAITING:
            # Opened on LinkedIn but not confirmed and not marked sent: still the rep's to finish, so it keeps asking (Rakesh, 12 Nov) until Watchtower confirms, Mark sent, or it's held.
            groups["overdue" if due is not None and due < start else "due_today"].append(card)
        elif card.status in ("approved", "scheduled"):
            groups["approved"].append(card)
        elif card.channel in REPLY_CHANNELS:
            groups["replies"].append(card)
        elif due is not None and due < start:
            groups["overdue"].append(card)
        elif due is None or due < end:
            groups["due_today"].append(card)
        else:
            groups["upcoming"].append(card)
    # What's going next comes first, and anything with no time yet comes last.
    groups["approved"].sort(key=lambda card: (card.scheduled_for is None, card.scheduled_for or now))
    queued = (await session.execute(
        select(_e.id, ProspectRecord, AccountRecord.name, ProspectRecord.company_id, SequenceRecord.status, SequenceRecord.name, _e.start_after, _e.start_reason, _e.enrolled_at, _e.enrolled_by).join(ProspectRecord, ProspectRecord.id == _e.contact_id)
        .join(SequenceRecord, SequenceRecord.id == _e.sequence_id).outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .where(_e.sender_id == rep, workspace.mine(_e.workspace), live, _e.status == "queued").order_by(_e.enrolled_at, _e.id)
    )).all()  # fmt: skip
    conf = await engine.settings(session)
    able = await capacity.daily_capacity(session, rep, conf, now)
    waiting, waiting_held, starting_later, waiting_summary = await waiting_split(session, rep, conf, now, queued)
    starts, starts_waiting = await campaign.starts_for(session, actor, rep)
    return ReviewPage(
        paused=await pauses.open_for_rep(session, rep), holds=await held_accounts(session, rep, now), fit_accounts=await fit_accounts.for_rep(session, rep, now), reply_decisions=await replies.for_rep(session, rep),
        rep=PersonRef(id=person.id, name=person.name), can_choose_rep=actor.is_admin, starts=starts, starts_waiting=starts_waiting, finished=await campaign.finished_for(session, rep), replies=groups["replies"], due_today=groups["due_today"], overdue=groups["overdue"],
        approved=groups["approved"], upcoming=groups["upcoming"][:SHOWN_UPCOMING], sent_today=[_card(row, totals, sends, None, going, None, running, tags, loops) for row in sent], waiting_for_watchtower=groups["watchtower"], needs_you=groups["needs_you"], watchtower_on=await linkedin_settings.sending_on(session, rep), watchtower_sends=await linkedin_settings.sends_for(session, rep), verify_mark_sent=await linkedin_verify.is_on(session), waiting_for_room=waiting, waiting_summary=waiting_summary, waiting_held=waiting_held, starting_later=starting_later, inbox_note=None if able else "None of these inboxes can send today, so emails and new campaigns wait. Connect one or check its warm-up in Settings → My outreach inboxes.",
    )  # fmt: skip


async def hand_touches_for(session: AsyncSession, actor: Actor, tz_name: str | None, now: datetime) -> int:
    """WhatsApp, iMessage and Video pitch steps waiting on this rep on Review & send (due today or earlier): they make no task, so My Day says so in a line."""
    end = timing.day_start(now, timing.zone(tz_name)) + timedelta(days=1)
    return await session.scalar(
        select(func.count()).select_from(_d).join(_e, _e.id == _d.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).outerjoin(RunRecord, RunRecord.id == _d.run_id)
        .where(_e.sender_id == actor.user_id, workspace.mine(_e.workspace), _e.status == "active", SequenceRecord.reviewed.is_(True), _d.status == "draft", _d.channel.in_(HAND_CHANNELS), func.coalesce(RunRecord.due_at, _d.created_at) < end)
    ) or 0  # fmt: skip


async def count_for(session: AsyncSession, actor: Actor, tz_name: str | None, now: datetime) -> int:
    """The sidebar's number: what's waiting on this rep today."""
    end = timing.day_start(now, timing.zone(tz_name)) + timedelta(days=1)
    drafts = await session.scalar(
        select(func.count()).select_from(_d).join(_e, _e.id == _d.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).outerjoin(RunRecord, RunRecord.id == _d.run_id)
        .where(_e.sender_id == actor.user_id, workspace.mine(_e.workspace), or_(_e.status == "active", _d.channel.in_(REPLY_CHANNELS)), SequenceRecord.reviewed.is_(True), _d.status == "draft", func.coalesce(RunRecord.due_at, _d.created_at) < end)
    ) or 0  # fmt: skip
    tasks = campaign.tasks
    decisions = await session.scalar(select(func.count()).select_from(tasks).where(tasks.c.source == campaign.TASK_SOURCE, tasks.c.status == "open", tasks.c.assigned_to_id == actor.user_id, workspace.mine(tasks.c.workspace), or_(tasks.c.recommended_action.in_((campaign.START_ACTION, campaign.FINISHED_ACTION)), tasks.c.system_key.like(f"{REPLY_KEY}%")))) or 0
    return drafts + decisions
