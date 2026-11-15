"""What the pages read: the Deal cycle tab, the deal page and My day."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.dealcycle import acknowledge, contract, emails, momentum, qualification, reading, repoint, set_aside, store
from gtm.modules.dealcycle.senders import sender_for
from gtm.modules.dealcycle.models import CommitmentRecord, DealDocumentRecord, DealDraftRecord, DealStateRecord, MeetingStateRecord
from gtm.modules.dealcycle.schemas import (
    CommitmentView, CycleAttachment, CycleCard, CyclePage, DealCycleView, EmailProof, MeetingView, MyDeal, MyDealCycle, MyDecision, MyMeddpicc, MyMeeting, MyMoveAsk, MyMissingNotes, SuggestedUpdate,
)  # fmt: skip
from gtm.modules.dealcycle.vocabulary import ACTIVE_RUN_STATES, DOC_FAILED, DOC_PENDING, DOC_READY, EMAIL, FIRST_MEETING_STAGES, HELD_OF_EITHER, HELD_STAGE, MISSING, OPEN, OPEN_DRAFTS, PUSH_TAGS, SENT, SENT_GMAIL, UNLISTED_PROMPTS, WHOLE_SLOTS, slot_for
from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.meetings.work import hidden_ids, hold_ids
from gtm.modules.deals.models import DealRecord
from gtm.modules.meddpicc import readiness
from gtm.modules.meetings.repo import meetings
from gtm.modules.outreach import draft_check, own_mailbox, writing_rules, writing_store
from gtm.modules.outreach.schemas import SendingFrom
from gtm.modules.prompts.versions import info_of
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_d = DealDraftRecord
_doc = DealDocumentRecord
SHOW_SENT = 15
MEDDPICC_SHOWN = 30
MOVE_ASKS_SHOWN = 10
DOC_OPEN = (DOC_PENDING, DOC_READY, DOC_FAILED)


def _title(key: str) -> str:
    if key in UNLISTED_PROMPTS:
        return UNLISTED_PROMPTS[key][0]
    info = info_of(key)
    return info.title if info else key


def _yours_to_approve(email: str, approvers: list[str], first_at: datetime | None) -> bool:
    """Whoever's next. The final approver can give it at any point, and anyone before them only once."""
    return email in approvers and (email == approvers[-1] or first_at is None)


async def _names_of(session: AsyncSession, emails: list[str]) -> dict[str, str]:
    rows = (await session.execute(select(UserRecord.email, UserRecord.name).where(func.lower(UserRecord.email).in_(emails)))).all() if emails else []
    return {email.lower(): name for email, name in rows}


def _waiting_on(approvers: list[str], first_at: datetime | None, names: dict[str, str]) -> str | None:
    if not approvers:
        return None
    who = approvers[-1] if first_at is not None else approvers[0]
    return names.get(who, who)


def _proof(found: emails.Proof | None) -> EmailProof | None:
    return EmailProof(activity_id=found.activity_id, subject=found.subject, at=found.at) if found else None


def _mine(actor_id: uuid.UUID):
    return or_(DealRecord.assigned_to_id == actor_id, DealRecord.sdr_id == actor_id)


def _to_move(actor_id: uuid.UUID):
    """The deal's AE, or its SDR when it has no AE: someone who's only the SDR on another AE's deal isn't chased for it."""
    return func.coalesce(DealRecord.assigned_to_id, DealRecord.sdr_id) == actor_id


def _from(row: DealDraftRecord, deal: DealRecord) -> uuid.UUID | None:
    """A waiting draft goes from its sender now; one on its way or gone, from whoever it went from."""
    return sender_for(deal, row.prompt_key) if row.status in OPEN_DRAFTS else row.sender_id


def _flags(row: DealDraftRecord, who: uuid.UUID | None, names: dict[Any, str], rules: writing_rules.Rules) -> list[str]:
    flags = list(row.flags or [])
    # The agent's own words are held to the writing rules, as flags only. Once a rep has changed it, it's theirs. No word cap: these aren't cold emails.
    if row.channel == EMAIL and not row.edited and row.status in OPEN_DRAFTS:
        flags.extend(item.flag for item in writing_rules.problems(row.body, "deal_email", rules))
    if who != row.sender_id:
        old = names.get(row.sender_id, "someone who's left") if row.sender_id else "nobody"
        flags.append(repoint.changed_note(old, names.get(who, "nobody"), "SDR" if row.prompt_key in repoint.SDR_SENDS else "AE"))
    return flags


async def page(session: AsyncSession, actor: Actor, *, rep_id: uuid.UUID | None, now: datetime) -> CyclePage:
    """Each card with the deal, why it's there, the draft and its attachments. John and Rakesh also see whatever's waiting on them."""
    pipeline = await pipeline_settings.load(session)
    can_choose = actor.is_admin
    person = rep_id if rep_id and can_choose else actor.user_id
    approvers = store.approvers_in_order(await store.settings_of(session))
    approver_names = await _names_of(session, approvers)
    email = actor.email.lower()
    approver = email in approvers
    draft_filter = and_(_d.status.in_(OPEN_DRAFTS), set_aside.awake(_d, now))
    who = _mine(person)
    query = select(_d, DealRecord).join(DealRecord, DealRecord.id == _d.deal_id).where(DealRecord.deleted_at.is_(None), draft_filter, or_(who, _d.status == "needs_pricing") if approver and person == actor.user_id else who).order_by(_d.created_at.desc()).limit(100)
    drafts = (await session.execute(query)).all()
    failed = (await session.execute(select(_d, DealRecord).join(DealRecord, DealRecord.id == _d.deal_id).where(DealRecord.deleted_at.is_(None), _d.status.in_(("approved", "sending", "failed")), who).order_by(_d.updated_at.desc()).limit(30))).all()
    docs = (await session.execute(select(_doc, DealRecord).join(DealRecord, DealRecord.id == _doc.deal_id).where(DealRecord.deleted_at.is_(None), _doc.status.in_(DOC_OPEN), set_aside.awake(_doc, now), who).order_by(_doc.created_at.desc()).limit(50))).all()
    sent = (await session.execute(select(_d, DealRecord).join(DealRecord, DealRecord.id == _d.deal_id).where(DealRecord.deleted_at.is_(None), _d.status.in_((SENT, SENT_GMAIL, "resolved")), who).order_by(func.coalesce(_d.sent_at, _d.resolved_at, _d.updated_at).desc()).limit(SHOW_SENT))).all()
    proof = await emails.proofs(session, {row.cleared_by_activity_id for row, _ in sent if row.cleared_by_activity_id}, actor.user_id)
    # The SDR's drafts are theirs to send: once the AE has seen one, or it's on its way, it leaves the AE's queue (spec 52).
    drafts = [(row, deal) for row, deal in drafts if not (row.acknowledged_at and deal.assigned_to_id == person and acknowledge.sdr_sends(row, deal))]
    failed = [(row, deal) for row, deal in failed if not (deal.assigned_to_id == person and acknowledge.sdr_sends(row, deal))]
    companies = {deal.company_id for rows in (drafts, failed, docs, sent) for _, deal in rows if deal.company_id}
    accounts = dict((await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_(companies)))).tuples().all()) if companies else {}
    people = {_from(row, deal) for rows in (drafts, failed, sent) for row, deal in rows if _from(row, deal)} | {row.sender_id for rows in (drafts, failed, sent) for row, _ in rows if row.sender_id} | {row.acknowledged_by_id for rows in (drafts, sent) for row, _ in rows if row.acknowledged_by_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(people | {person})))).tuples().all())
    mains = await own_mailbox.main_addresses(session, people)
    signs = await own_mailbox.main_signatures(session, people)
    rules = await writing_store.load(session)
    greeted = await reading.first_names(session, {row.to_emails[0].strip().lower() for rows in (drafts, failed) for row, _ in rows if row.to_emails and len(row.to_emails) == 1})

    def draft_card(row: DealDraftRecord, deal: DealRecord) -> CycleCard:
        is_email = row.channel == EMAIL
        # Who it goes from now (repoint.py). Looking writes nothing: approving it re-points it.
        who = _from(row, deal)
        # A stored draft reads as it will go, and takes that at Approve, so nothing's written just by looking.
        checked = reading.check_body(row.body, reading.greeted(row.to_emails, greeted), names.get(who), row.prompt_key, signed=who in signs, edited=row.edited) if is_email and row.status in OPEN_DRAFTS and (row.body or "").strip() else None
        shown = row.body if checked is None or row.edited else checked.text
        reads = draft_check.read_out(checked, row.body, edited=row.edited) if checked is not None else None
        only_reads = acknowledge.read_only_for(actor, row, deal)
        sdr_first = (names.get(who) or "Your SDR").split(" ")[0]
        address = mains.get(who) if who else None
        return CycleCard(
            sending_from=SendingFrom(kind=own_mailbox.OWN_KIND, email=address, note=None if address else "That person's Gmail isn't connected, so this can't go yet.", signature=signs.get(who)) if is_email else None, message_check=reads,
            id=row.id, type=row.channel, deal_id=deal.id, deal_name=deal.name, stage=deal.stage, stage_label=pipeline.label(deal.stage), account=accounts.get(deal.company_id), account_id=deal.company_id, why=row.why, prompt_key=row.prompt_key, prompt_title=_title(row.prompt_key), prompt_version=row.prompt_version, status=row.status,
            sender=PersonRef(id=who, name=names.get(who, "Former teammate")) if who else None, to=row.to_emails or [], cc=row.cc_emails or [], subject=row.subject, body=shown, edited=row.edited, attachments=[CycleAttachment(**item) for item in row.attachments or []],
            ae_checklist=row.ae_checklist or [], flags=_flags(row, who, names, rules), invite=row.invite, error=row.error, rewriting=row.drafting_run_id is not None, send_after=row.send_after, pricing_required=row.pricing_required, pricing_approved=row.pricing_approved_at is not None, pricing_first_approved=row.pricing_first_at is not None, pricing_waiting_on=_waiting_on(approvers, row.pricing_first_at, approver_names) if row.status == "needs_pricing" else None, can_approve_pricing=row.status == "needs_pricing" and _yours_to_approve(email, approvers, row.pricing_first_at),
            can_act=not only_reads and (actor.is_admin or actor.user_id in (deal.assigned_to_id, deal.sdr_id, who)), created_at=row.created_at,
            acknowledge_only=only_reads, copied_note=f"{sdr_first} sends this; you're copied" if only_reads else None,
            acknowledged_by=names.get(row.acknowledged_by_id) if row.acknowledged_by_id else None, acknowledged_at=row.acknowledged_at,
            cleared_by=_proof(proof.get(row.cleared_by_activity_id)) if row.cleared_by_activity_id else None, resolved_note=row.resolved_reason if row.status == "resolved" else None,
        )  # fmt: skip

    def doc_card(row: DealDocumentRecord, deal: DealRecord) -> CycleCard:
        return CycleCard(
            id=row.id, type=row.kind, deal_id=deal.id, deal_name=deal.name, stage=deal.stage, stage_label=pipeline.label(deal.stage), account=accounts.get(deal.company_id), account_id=deal.company_id, why=row.why, prompt_key=row.prompt_key, prompt_title=_title(row.prompt_key), prompt_version=row.prompt_version, status=row.status,
            sender=None, subject=row.title, edited=row.edited, ae_checklist=row.ae_checklist or [], flags=row.flags or [], url=row.url, error=row.error, rewriting=row.drafting_run_id is not None, pricing_required=row.pricing_required, pricing_approved=row.pricing_approved_at is not None,
            pricing_first_approved=row.pricing_first_at is not None, pricing_waiting_on=_waiting_on(approvers, row.pricing_first_at, approver_names) if row.pricing_required and row.pricing_approved_at is None else None,
            can_approve_pricing=row.pricing_required and row.pricing_approved_at is None and _yours_to_approve(email, approvers, row.pricing_first_at), can_act=actor.is_admin or actor.user_id in (deal.assigned_to_id, deal.sdr_id, row.owner_id), created_at=row.created_at,
        )  # fmt: skip

    cards = [*[draft_card(row, deal) for row, deal in drafts], *[draft_card(row, deal) for row, deal in failed], *[doc_card(row, deal) for row, deal in docs]]
    cards.sort(key=lambda card: card.created_at, reverse=True)
    return CyclePage(rep=PersonRef(id=person, name=names.get(person, "Former teammate")), can_choose_rep=can_choose, cards=cards, sent=[draft_card(row, deal) for row, deal in sent], count=len(cards))


async def count_for(session: AsyncSession, actor: Actor, now: datetime | None = None) -> tuple[int, int]:
    """What you can act on, and, apart from it, your SDR's drafts you're copied on and haven't acknowledged (spec 52)."""
    who, now = _mine(actor.user_id), now or utc_now_naive()
    open_drafts = select(func.count()).select_from(_d).join(DealRecord, DealRecord.id == _d.deal_id).where(DealRecord.deleted_at.is_(None), _d.status.in_(OPEN_DRAFTS), set_aside.awake(_d, now), who)
    reads = acknowledge.ae_only_reads(actor.user_id)
    drafts = await session.scalar(open_drafts if actor.is_admin else open_drafts.where(not_(reads))) or 0
    to_acknowledge = 0 if actor.is_admin else await session.scalar(open_drafts.where(and_(reads, _d.acknowledged_at.is_(None)))) or 0
    docs = await session.scalar(select(func.count()).select_from(_doc).join(DealRecord, DealRecord.id == _doc.deal_id).where(DealRecord.deleted_at.is_(None), _doc.status == DOC_READY, set_aside.awake(_doc, now), who)) or 0
    return drafts + docs, to_acknowledge


async def deal_view(session: AsyncSession, actor: Actor, deal_id: uuid.UUID, now: datetime) -> DealCycleView:
    deal = await session.get(DealRecord, deal_id)
    if deal is None or deal.deleted_at is not None:
        raise NotFound("That deal isn't there any more.")
    state = await session.get(DealStateRecord, deal_id)
    commitments = (await session.scalars(select(CommitmentRecord).where(CommitmentRecord.deal_id == deal_id).order_by(CommitmentRecord.status, CommitmentRecord.due_at.asc().nulls_last()))).all()
    users = {row.user_id for row in commitments if row.user_id}
    contacts = {row.owner_contact_id for row in commitments if row.owner_contact_id}
    user_names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(users)))).tuples().all()) if users else {}
    contact_names = {row.id: row.name for row in (await session.scalars(select(ProspectRecord).where(ProspectRecord.id.in_(contacts)))).all()} if contacts else {}
    meeting_rows = (await session.execute(select(MeetingStateRecord, meetings.c.title).join(meetings, meetings.c.id == MeetingStateRecord.meeting_id).where(MeetingStateRecord.deal_id == deal_id).order_by(MeetingStateRecord.scheduled_at.desc()).limit(10))).all()
    kept_by = await emails.proofs(session, {row.done_activity_id for row in commitments if row.done_activity_id}, actor.user_id)
    open_drafts = await session.scalar(select(func.count()).select_from(_d).where(_d.deal_id == deal_id, _d.status.in_(OPEN_DRAFTS), set_aside.awake(_d, now))) or 0
    open_docs = await session.scalar(select(func.count()).select_from(_doc).where(_doc.deal_id == deal_id, _doc.status == DOC_READY, set_aside.awake(_doc, now))) or 0
    running = await session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot.in_(WHOLE_SLOTS), StudioRunRecord.status.in_(ACTIVE_RUN_STATES), StudioRunRecord.request["deal_id"].astext == str(deal_id)).limit(1))
    slot = await session.get(StudioJobSlotRecord, slot_for(deal.workspace))
    reading = (await momentum.live(session, now, [deal]))[deal_id]
    return DealCycleView(
        deal_id=deal_id, watch_flags=reading.flags, note=state.deal_note if state else None, note_at=state.note_at if state else None,
        brief=state.brief if state else None, highlights=state.highlights if state else None, attendees=(state.attendees or []) if state else [], brief_at=state.brief_at if state else None, assessment=state.assessment if state else None, assessed_at=state.assessed_at if state else None,
        suggested_updates=[SuggestedUpdate(**item) for item in (state.suggested_updates or []) if item.get("status") == "open"] if state else [], prep=contract.unwrap_prep(state.prep) if state else None, answers=contract.newest_answers(state.answers or []) if state else [], alerts=(state.alerts or []) if state else [],
        commitments=[CommitmentView(
            id=row.id, owner_side=row.owner_side, owner=user_names.get(row.user_id) if row.user_id else contact_names.get(row.owner_contact_id), text=row.text, due_at=row.due_at, status=row.status, overdue=row.status == OPEN and row.due_at is not None and row.due_at < now, source=row.source,
            done_by=_proof(kept_by.get(row.done_activity_id)) if row.done_activity_id else None,
        ) for row in commitments],
        meetings=[MeetingView(meeting_id=row.meeting_id, title=title, scheduled_at=row.scheduled_at, notes_state=row.notes_state, notes_source=row.notes_source, notes_url=row.notes_url, can_add_notes=row.notes_state in (MISSING,) or (row.notes_state == "waiting" and row.ends_at <= now)) for row, title in meeting_rows],
        qualified_status=state.qualified_status if state else None, qualified_due_at=state.qualified_due_at if state else None, qualified_reason=state.qualified_reason if state else None, loss_review=state.loss_review if state else None, loss_review_confirmed_at=state.loss_review_confirmed_at if state else None,
        open_cards=open_drafts + open_docs, refreshing=running is not None, can_refresh=actor.is_admin or actor.user_id in (deal.assigned_to_id, deal.sdr_id), studio_ready=bool(slot is not None and slot.ready),
    )  # fmt: skip


def _next_action(note: dict[str, Any] | None) -> str | None:
    return str(note.get("next_action") or note.get("next_best_action") or "") or None if note else None


async def _move_asks(session: AsyncSession, deals: list[DealRecord], now: datetime) -> list[tuple[DealRecord, uuid.UUID, datetime]]:
    """The AE's deals still in Demo scheduled with a meeting marked held that's ended: the demo happened, so My day asks to move it.
    The move itself is the usual one, with its MEDDPICC check. The latest held meeting each, most recent first."""
    waiting = {deal.id: deal for deal in deals if deal.stage in FIRST_MEETING_STAGES}
    if not waiting:
        return []
    rows = (await session.execute(
        select(meetings.c.deal_id, meetings.c.id, meetings.c.scheduled_at).distinct(meetings.c.deal_id)
        .where(meetings.c.deal_id.in_(list(waiting)), meetings.c.status == "completed", meetings.c.is_internal.is_not(True), meetings.c.scheduled_at < now, func.coalesce(meetings.c.ends_at, meetings.c.scheduled_at) <= now)
        .order_by(meetings.c.deal_id, meetings.c.scheduled_at.desc())
    )).all()  # fmt: skip
    return sorted(((waiting[row.deal_id], row.id, row.scheduled_at) for row in rows), key=lambda ask: ask[2], reverse=True)[:MOVE_ASKS_SHOWN]


async def mine(session: AsyncSession, actor: Actor, now: datetime) -> MyDealCycle:
    """For My day: briefs for what's coming up, notes it's waiting on, decisions due, and buyers to re-engage."""
    s = MeetingStateRecord
    upcoming = (await session.execute(
        select(s, DealRecord.name, meetings.c.title, DealStateRecord.highlights, DealStateRecord.brief).join(DealRecord, DealRecord.id == s.deal_id).join(meetings, meetings.c.id == s.meeting_id).outerjoin(DealStateRecord, DealStateRecord.deal_id == s.deal_id)
        .where(_mine(actor.user_id), s.scheduled_at > now, s.notes_state == "waiting", s.meeting_id.not_in(hidden_ids()), DealRecord.deleted_at.is_(None)).order_by(s.scheduled_at).limit(8)
    )).all()  # fmt: skip
    missing = (await session.execute(
        select(s, DealRecord.name, meetings.c.title).join(DealRecord, DealRecord.id == s.deal_id).join(meetings, meetings.c.id == s.meeting_id).where(_to_move(actor.user_id), s.notes_state == MISSING, s.meeting_id.not_in(hidden_ids()), s.meeting_id.not_in(hold_ids()), DealRecord.deleted_at.is_(None)).order_by(s.scheduled_at.desc()).limit(10)
    )).all()  # fmt: skip
    pending = (await session.execute(select(DealStateRecord, DealRecord.name).join(DealRecord, DealRecord.id == DealStateRecord.deal_id).where(_to_move(actor.user_id), DealStateRecord.qualified_status == "pending", DealRecord.deleted_at.is_(None)).order_by(DealStateRecord.qualified_due_at).limit(10))).all()
    my_deals = list((await session.scalars(select(DealRecord).where(_to_move(actor.user_id), DealRecord.deleted_at.is_(None)))).all())
    readings = await momentum.live(session, now, my_deals)
    to_push = sorted((deal for deal in my_deals if momentum.tag_of(readings[deal.id]) in PUSH_TAGS), key=lambda deal: PUSH_TAGS.index(momentum.tag_of(readings[deal.id])))[:10]
    notes = {row.deal_id: row.deal_note for row in (await session.scalars(select(DealStateRecord).where(DealStateRecord.deal_id.in_([deal.id for deal in to_push])))).all()}
    theirs = [deal for deal in my_deals if deal.assigned_to_id == actor.user_id]  # MEDDPICC is the AE's to keep, not the SDR's.
    gates = await readiness.load(session)
    weak = sorted(((deal, short) for deal in theirs if (short := readiness.pending(deal.qualification, gates, deal.stage))), key=lambda row: (-gates.order.index(row[0].stage), row[0].name.lower()))
    asks = await _move_asks(session, theirs, now)
    return MyDealCycle(
        briefs=[MyMeeting(meeting_id=row.meeting_id, deal_id=row.deal_id, deal_name=name, title=title, scheduled_at=row.scheduled_at, highlights=highlights, brief_ready=bool(brief)) for row, name, title, highlights, brief in upcoming],
        missing_notes=[MyMissingNotes(meeting_id=row.meeting_id, deal_id=row.deal_id, deal_name=name, title=title, scheduled_at=row.scheduled_at) for row, name, title in missing],
        decisions=[MyDecision(deal_id=row.deal_id, deal_name=name, due_at=row.qualified_due_at, overdue=bool(row.qualified_due_at and row.qualified_due_at < now)) for row, name in pending],
        deals=[MyDeal(deal_id=deal.id, deal_name=deal.name, engagement=readings[deal.id].engagement, next_action=_next_action(notes.get(deal.id))) for deal in to_push],
        meddpicc=[MyMeddpicc(deal_id=deal.id, deal_name=deal.name, stage_label=gates.label(deal.stage), happened=f"Moved to {gates.label(deal.stage)}", at=deal.stage_entered_at or deal.created_at,
                             looked_at=qualification.last_looked(deal.qualification), gaps=[item.problem() for item in short]) for deal, short in weak[:MEDDPICC_SHOWN]],
        to_move=[MyMoveAsk(deal_id=deal.id, deal_name=deal.name, meeting_id=meeting_id, held_at=held_at, stage=deal.stage, stage_label=gates.label(deal.stage), to_stage=HELD_OF_EITHER.get(deal.stage, HELD_STAGE), to_stage_label=gates.label(HELD_OF_EITHER.get(deal.stage, HELD_STAGE))) for deal, meeting_id, held_at in asks],
    )  # fmt: skip
