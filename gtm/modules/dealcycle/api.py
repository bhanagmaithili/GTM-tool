"""The deal cycle's pages (spec 33): the Deal cycle tab, the deal page, My day, the Day review."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Query, Response

from gtm.modules.dealcycle import acknowledge, commitments, dayreview, drafts, ignored, notes, recipients, set_aside, stages, store, views
from gtm.modules.dealcycle.schemas import (
    CommitmentChange, CycleCount, CyclePage, CycleSettings, CycleSettingsChange, DayReview, DealCycleView, LossReview, MyDealCycle, OwnerChoice, PastedNotes, QualifiedDecision,
)  # fmt: skip
from gtm.modules.dealcycle.vocabulary import REFRESH
from gtm.modules.outreach import rep_learning, send_slots
from gtm.modules.outreach.send_later import ApproveLater
from gtm.modules.outreach.send_slots import SendSlots
from gtm.modules.deals.models import DealRecord
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/deal-cycle", tags=["deal-cycle"])
_NO_CONTENT: dict[str, Any] = {"status_code": 204, "response_class": Response}


@router.get("/review", response_model=CyclePage)
async def get_deal_cycle_review(session: DbSession, actor: CurrentActor, rep: uuid.UUID | None = Query(default=None)) -> CyclePage:
    return await views.page(session, actor, rep_id=rep, now=utc_now_naive())


@router.get("/ignored", response_model=ignored.IgnoredNudgesPage)
async def get_ignored_nudges(session: DbSession, actor: CurrentActor, person: uuid.UUID | None = Query(default=None)) -> ignored.IgnoredNudgesPage:
    """The nudges ignored, with who, when and why. A rep sees their own, an admin everyone's (and the per-person counts)."""
    return await ignored.listing(session, actor, person, utc_now_naive())


@router.post("/ignored/{kind}/{card_id}/restore", **_NO_CONTENT)
async def restore_ignored_nudge(kind: Literal["draft", "document"], card_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await ignored.restore(session, actor, kind, card_id, utc_now_naive())


@router.get("/review/count", response_model=CycleCount)
async def get_deal_cycle_count(session: DbSession, actor: CurrentActor) -> CycleCount:
    count, to_acknowledge = await views.count_for(session, actor)
    return CycleCount(count=count, to_acknowledge=to_acknowledge)


@router.patch("/drafts/{draft_id}", **_NO_CONTENT)
async def edit_deal_draft(draft_id: uuid.UUID, body: drafts.CycleDraftEdit, session: DbSession, actor: CurrentActor) -> None:
    await drafts.edit(session, actor, draft_id, body, utc_now_naive())


async def _learn(session: DbSession, draft_id: uuid.UUID) -> None:
    """What the rep changed is kept for their own writing style. Never raises, so it can't turn an approve into an error."""
    await rep_learning.capture_deal(session, draft_id, utc_now_naive())
    await session.commit()


@router.post("/drafts/{draft_id}/approve", **_NO_CONTENT)
async def approve_deal_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await drafts.approve(session, actor, draft_id, utc_now_naive())
    await _learn(session, draft_id)


@router.post("/drafts/{draft_id}/approve-later", **_NO_CONTENT)
async def approve_deal_draft_later(draft_id: uuid.UUID, body: ApproveLater, session: DbSession, actor: CurrentActor) -> None:
    """Send later: approve the email to go at the time the rep picked or after."""
    await drafts.approve(session, actor, draft_id, utc_now_naive(), body.send_after)
    await _learn(session, draft_id)


@router.get("/drafts/{draft_id}/send-slots", response_model=SendSlots)
async def get_deal_draft_send_slots(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor, tz: str | None = Query(None, max_length=64, description="Your time zone.")) -> SendSlots:
    """A few times inside working hours for Send later: theirs when we know it, else yours, each in both clocks."""
    row, _ = await drafts._draft(session, actor, draft_id)  # noqa: SLF001 - the same access rule as every action on a draft
    return await send_slots.for_deal_draft(session, row.sender_id or actor.user_id, row.to_emails, tz, utc_now_naive())


@router.get("/drafts/{draft_id}/recipients", response_model=recipients.RecipientOptions)
async def get_deal_draft_recipients(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> recipients.RecipientOptions:
    """The people the card's To and Copy fields can pick from: the deal's people, the meeting's invitees and the deal's team, each with why they can't be picked."""
    row, deal = await drafts._draft(session, actor, draft_id)  # noqa: SLF001 - the same access rule as every action on a draft
    return await recipients.options(session, row, deal)


@router.post("/drafts/{draft_id}/cancel-send-later", **_NO_CONTENT)
async def cancel_deal_draft_send_later(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """Take back an approval that is waiting for the time the rep picked."""
    await drafts.cancel_send_later(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/acknowledge", **_NO_CONTENT)
async def acknowledge_deal_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """The deal's AE has read the SDR's draft (spec 52). It stays the SDR's to send."""
    await acknowledge.acknowledge(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/skip", **_NO_CONTENT)
async def skip_deal_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await drafts.skip(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/reopen", **_NO_CONTENT)
async def reopen_deal_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """Put back a draft that an email from the rep's own mailbox took as done."""
    await drafts.reopen(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/approve-pricing", **_NO_CONTENT)
async def approve_deal_draft_pricing(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await drafts.approve_pricing(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/regenerate", **_NO_CONTENT)
async def regenerate_deal_draft(draft_id: uuid.UUID, body: drafts.CycleRegenerate, session: DbSession, actor: CurrentActor) -> None:
    await drafts.regenerate(session, actor, draft_id, body, utc_now_naive())


@router.post("/documents/{document_id}/approve", **_NO_CONTENT)
async def approve_deal_document(document_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await drafts.approve_document(session, actor, document_id, utc_now_naive())


@router.post("/drafts/{draft_id}/ignore", **_NO_CONTENT)
async def ignore_deal_draft(draft_id: uuid.UUID, body: set_aside.IgnoreBody, session: DbSession, actor: CurrentActor) -> None:
    """Ignore, with the reason: it leaves the tab for good."""
    await set_aside.ignore_draft(session, actor, draft_id, body, utc_now_naive())


@router.post("/drafts/{draft_id}/snooze", **_NO_CONTENT)
async def snooze_deal_draft(draft_id: uuid.UUID, body: set_aside.SnoozeBody, session: DbSession, actor: CurrentActor) -> None:
    """Snooze to a day, with an optional remark: it is back on the tab then."""
    await set_aside.snooze_draft(session, actor, draft_id, body, utc_now_naive())


@router.post("/documents/{document_id}/ignore", **_NO_CONTENT)
async def ignore_deal_document(document_id: uuid.UUID, body: set_aside.IgnoreBody, session: DbSession, actor: CurrentActor) -> None:
    await set_aside.ignore_document(session, actor, document_id, body, utc_now_naive())


@router.post("/documents/{document_id}/snooze", **_NO_CONTENT)
async def snooze_deal_document(document_id: uuid.UUID, body: set_aside.SnoozeBody, session: DbSession, actor: CurrentActor) -> None:
    await set_aside.snooze_document(session, actor, document_id, body, utc_now_naive())


@router.post("/documents/{document_id}/skip", **_NO_CONTENT)
async def skip_deal_document(document_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await drafts.skip_document(session, actor, document_id, utc_now_naive())


@router.post("/documents/{document_id}/approve-pricing", **_NO_CONTENT)
async def approve_deal_document_pricing(document_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await drafts.approve_document_pricing(session, actor, document_id, utc_now_naive())


@router.post("/documents/{document_id}/regenerate", **_NO_CONTENT)
async def regenerate_deal_document(document_id: uuid.UUID, body: drafts.CycleRegenerate, session: DbSession, actor: CurrentActor) -> None:
    await drafts.regenerate_document(session, actor, document_id, body, utc_now_naive())


@router.get("/deals/{deal_id}", response_model=DealCycleView)
async def get_deal_cycle(deal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DealCycleView:
    return await views.deal_view(session, actor, deal_id, utc_now_naive())


async def _own_deal(session: DbSession, actor: CurrentActor, deal_id: uuid.UUID) -> DealRecord:
    deal = await session.get(DealRecord, deal_id)
    if deal is None or deal.deleted_at is not None:
        raise NotFound("That deal isn't there any more.")
    if actor.user_id not in (deal.assigned_to_id, deal.sdr_id) and not actor.is_admin:
        raise Forbidden("Only the deal's AE or SDR can do this.")
    return deal


@router.post("/deals/{deal_id}/refresh", **_NO_CONTENT)
async def refresh_deal_cycle(deal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """Refresh deal: a run reads it all again."""
    deal = await _own_deal(session, actor, deal_id)
    run = await store.queue_run(session, deal, REFRESH, utc_now_naive(), started_by=actor.user_id)
    if run is None:
        raise Conflict("A run's already going on this deal, or the deal_cycle slot has no webhook yet.")
    await session.commit()


@router.post("/deals/{deal_id}/qualified", **_NO_CONTENT)
async def decide_deal_qualified(deal_id: uuid.UUID, body: QualifiedDecision, session: DbSession, actor: CurrentActor) -> None:
    await stages.decide_qualified(session, actor, deal_id, qualified=body.qualified, reason=body.reason, stage=body.stage, now=utc_now_naive())
    await session.commit()


@router.post("/deals/{deal_id}/ask-update", **_NO_CONTENT)
async def ask_deal_update(deal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await dayreview.ask_for_update(session, actor, deal_id, utc_now_naive())


@router.post("/deals/{deal_id}/owner", **_NO_CONTENT)
async def set_deal_owner(deal_id: uuid.UUID, body: OwnerChoice, session: DbSession, actor: CurrentActor) -> None:
    """Set owner, on a deal with nobody on it (spec 45.2)."""
    await dayreview.set_owner(session, actor, deal_id, body.user_id, utc_now_naive())


@router.post("/deals/{deal_id}/loss-review", **_NO_CONTENT)
async def confirm_deal_loss_review(deal_id: uuid.UUID, body: LossReview, session: DbSession, actor: CurrentActor) -> None:
    await stages.confirm_loss_review(session, actor, deal_id, body.text, utc_now_naive())
    await session.commit()


@router.post("/deals/{deal_id}/updates/{update_id}/{decision}", **_NO_CONTENT)
async def decide_deal_update(deal_id: uuid.UUID, update_id: str, decision: str, session: DbSession, actor: CurrentActor) -> None:
    """One click on what the agent suggests. A stage goes through the usual move dialog first, so its gates still apply."""
    if decision not in ("accept", "dismiss"):
        raise Unprocessable("Accept or dismiss.")
    deal = await _own_deal(session, actor, deal_id)
    state = await store.state_of(session, deal.id)
    found = next((item for item in state.suggested_updates or [] if item.get("id") == update_id), None)
    if found is None:
        raise NotFound("That suggestion isn't there any more.")
    now = utc_now_naive()
    if decision == "accept":
        await stages.apply_update(deal, found, now)
        if found.get("field") == "next_step" and deal.next_step:
            await dayreview.log_next_step(session, deal, actor.user_id, now)
    state.suggested_updates = [{**item, "status": "accepted" if decision == "accept" else "dismissed"} if item.get("id") == update_id else item for item in state.suggested_updates or []]
    await session.commit()


@router.patch("/commitments/{commitment_id}", **_NO_CONTENT)
async def change_deal_commitment(commitment_id: uuid.UUID, body: CommitmentChange, session: DbSession, actor: CurrentActor) -> None:
    await commitments.set_status(session, commitment_id, body.status, utc_now_naive())
    await session.commit()


@router.post("/meetings/{meeting_id}/notes", **_NO_CONTENT)
async def add_meeting_notes(meeting_id: uuid.UUID, body: PastedNotes, session: DbSession, actor: CurrentActor) -> None:
    """Pasted, typed or spoken (spec 33.6)."""
    if body.audio_id:
        await notes.dictated(session, actor, meeting_id, body.audio_id)
    else:
        await notes.paste(session, actor, meeting_id, body.text or "", utc_now_naive())
    await session.commit()


@router.post("/meetings/{meeting_id}/no-show", **_NO_CONTENT)
async def mark_meeting_no_show(meeting_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await notes.no_show(session, actor, meeting_id, utc_now_naive())
    await session.commit()


@router.get("/mine", response_model=MyDealCycle)
async def get_my_deal_cycle(session: DbSession, actor: CurrentActor) -> MyDealCycle:
    return await views.mine(session, actor, utc_now_naive())


@router.get("/day-review", response_model=DayReview)
async def get_day_review(session: DbSession, actor: CurrentActor) -> DayReview:
    if not await dayreview.can_view(session, actor):
        raise Forbidden("The day review is for Rakesh, John and admins.")
    return await dayreview.build(session, utc_now_naive())


def _settings_view(row: Any, can_edit: bool) -> CycleSettings:
    return CycleSettings(can_edit=can_edit, ladder=list(row.ladder or []), john_email=row.john_email, rakesh_email=row.rakesh_email, pricing_approvers=list(row.pricing_approvers or []), document_editors=list(row.document_editors or []), clear_on_activity=bool(row.clear_on_activity), ownership_flag_on=bool(row.ownership_flag_on))


@router.get("/settings", response_model=CycleSettings)
async def get_deal_cycle_settings(session: DbSession, actor: CurrentActor) -> CycleSettings:
    return _settings_view(await store.settings_of(session), actor.is_admin)


@router.put("/settings", response_model=CycleSettings)
async def save_deal_cycle_settings(body: CycleSettingsChange, session: DbSession, actor: CurrentActor) -> CycleSettings:
    """The reminder ladder and who's on it, from Settings → Notifications (spec 33.8)."""
    if not actor.is_admin:
        raise Forbidden("Only an admin can change these.")
    if body.ladder != sorted(body.ladder) or body.ladder[0] < 1:
        raise Unprocessable("The reminder days have to go up, from day 1.")
    row = await store.settings_of(session)
    row.ladder, row.john_email, row.rakesh_email, row.pricing_approvers = body.ladder, (body.john_email or "").strip().lower() or None, (body.rakesh_email or "").strip().lower() or None, [email.strip().lower() for email in body.pricing_approvers if "@" in email]
    row.document_editors = [email.strip().lower() for email in body.document_editors if "@" in email]
    if body.clear_on_activity is not None:
        row.clear_on_activity = body.clear_on_activity
    if body.ownership_flag_on is not None:
        row.ownership_flag_on = body.ownership_flag_on
    await session.commit()
    return _settings_view(row, True)
