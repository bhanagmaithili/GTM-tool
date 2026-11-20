"""Review & send and Settings → Outreach."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field
from fastapi import APIRouter, status

from gtm.modules.outreach import waiting_actions, actions, address_finder, campaign, draft_check, draft_now, from_choice, holds, linkedin_address, own_mailbox, page, replies, send_back, tone_read, deal_stage_rule
from gtm.modules.outreach.address_schemas import AddressAnswer, AddressFinding
from gtm.modules.outreach.alias_schemas import FromChange
from gtm.modules.outreach.hold_schemas import AccountHoldView
from gtm.modules.outreach import settings as outreach_settings_module
from gtm.modules.outreach.settings_change import OutreachSettingsChange
from gtm.modules.outreach.send_later import ApproveLater
from gtm.modules.outreach.schemas import (
    BulkApprove, BulkResult, DraftCard, DraftDetail, DraftEdit, DraftNow, FinishedChoice, MessageCheck, MessageToCheck, ToneReadResult, ReplyChoice, OutreachSettingsView, ManualSend, RegenerateDraft, ResumeBody, ReviewCount, ReviewPage, SendBackResult, StartCampaign, StartResult,
)  # fmt: skip
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import CurrentActor, CurrentActorMayWriteWhileViewingAs
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/outreach", tags=["outreach"])


@router.get("/review", response_model=ReviewPage)
async def get_review_page(session: DbSession, actor: CurrentActor, tz: str | None = None, rep_id: uuid.UUID | None = None) -> ReviewPage:
    """One rep's Review & send: yours, or for an admin, anyone's."""
    return await page.build(session, actor, rep_id, tz, utc_now_naive())


@router.post("/message-check", response_model=MessageCheck)
async def check_message(body: MessageToCheck, session: DbSession, actor: CurrentActor) -> MessageCheck:
    """How a rep's own typing reads, from their own mailbox. It spends nothing and changes nothing: the fix is theirs to take."""
    contact = await session.get(ProspectRecord, body.prospect_id) if body.prospect_id else None
    sender = await session.get(UserRecord, actor.user_id)
    signs = await own_mailbox.main_signatures(session, [actor.user_id])
    checked = draft_check.check_words(body.body, body.channel, contact.first_name if contact else None, sender.name if sender else None, signed=actor.user_id in signs)
    return draft_check.read_out(checked, body.body, edited=True)


@router.post("/message-tone", response_model=ToneReadResult)
async def read_message_tone(body: MessageToCheck, session: DbSession, actor: CurrentActor) -> ToneReadResult:
    """The AI's read of a rep's own words, when they press Send. It can't stop the send, and it won't keep them long."""
    contact = await session.get(ProspectRecord, body.prospect_id) if body.prospect_id else None
    sender = await session.get(UserRecord, actor.user_id)
    checked = draft_check.check_words(body.body, body.channel, contact.first_name if contact else None, sender.name if sender else None)
    found = await tone_read.read(session, user_id=actor.user_id, words=body.body, kind=draft_check.kind_of(body.channel), known=checked.flags)
    await session.commit()
    return ToneReadResult(ran=found.ran, flags=list(found.flags), note=found.note)


@router.get("/review/count", response_model=ReviewCount)
async def get_review_count(session: DbSession, actor: CurrentActor, tz: str | None = None) -> ReviewCount:
    now = utc_now_naive()
    return ReviewCount(count=await page.count_for(session, actor, tz, now), hand_touches=await page.hand_touches_for(session, actor, tz, now))


@router.post("/drafts/{draft_id}/open", response_model=DraftDetail)
async def open_outreach_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DraftDetail:
    """Read it. A draft has to have been opened before it can be bulk approved."""
    return await actions.open_draft(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/tone-read", response_model=ToneReadResult)
async def read_outreach_draft_tone(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ToneReadResult:
    return await actions.read_tone(session, actor, draft_id, utc_now_naive())


@router.patch("/drafts/{draft_id}", response_model=DraftCard)
async def edit_outreach_draft(draft_id: uuid.UUID, body: DraftEdit, session: DbSession, actor: CurrentActor) -> DraftCard:
    return await actions.edit(session, actor, draft_id, body, utc_now_naive())


@router.post("/drafts/send-back-to-review", response_model=SendBackResult)
async def send_outreach_back_to_review(session: DbSession, actor: CurrentActor) -> SendBackResult:
    """The signed-in rep's LinkedIn steps waiting for Watchtower go back to drafts on Review & send, words kept. Nothing is sent or logged; approving again undoes it."""
    return await send_back.send_back_to_review(session, actor, utc_now_naive())


@router.post("/drafts/approve", response_model=BulkResult)
async def bulk_approve_outreach_drafts(body: BulkApprove, session: DbSession, actor: CurrentActor) -> BulkResult:
    """Approve several of one step type, each opened first."""
    return await actions.bulk_approve(session, actor, body, utc_now_naive())


@router.post("/drafts/{draft_id}/approve", response_model=DraftCard)
async def approve_outreach_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DraftCard:
    return await actions.approve(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/approve-later", response_model=DraftCard)
async def approve_outreach_draft_later(draft_id: uuid.UUID, body: ApproveLater, session: DbSession, actor: CurrentActor) -> DraftCard:
    """Send later: approve an email to go at the time the rep picked or after. Every check runs when it is due. Unapprove takes it back."""
    return await actions.approve(session, actor, draft_id, utc_now_naive(), body.send_after)


@router.post("/drafts/{draft_id}/unapprove", response_model=DraftCard)
async def unapprove_outreach_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DraftCard:
    return await actions.unapprove(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/regenerate", response_model=DraftCard, status_code=status.HTTP_202_ACCEPTED)
async def regenerate_outreach_draft(draft_id: uuid.UUID, body: RegenerateDraft, session: DbSession, actor: CurrentActor) -> DraftCard:
    """Studio rewrites it, within a minute, following this instruction."""
    return await actions.regenerate(session, actor, draft_id, body, utc_now_naive())


@router.post("/drafts/{draft_id}/skip", status_code=status.HTTP_204_NO_CONTENT)
async def skip_outreach_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await actions.skip(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/discard", status_code=status.HTTP_204_NO_CONTENT)
async def discard_outreach_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await actions.discard(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/linkedin-opened", response_model=DraftCard)
async def outreach_draft_linkedin_opened(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DraftCard:
    """The rep pressed Open link on a LinkedIn step: the card says it is waiting for Watchtower to confirm it. Repeating it changes nothing."""
    return await actions.linkedin_opened(session, actor, draft_id, utc_now_naive())


@router.get("/holds", response_model=list[AccountHoldView])
async def list_account_holds(company_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[AccountHoldView]:
    """The holds in force on one account, for its page: why nobody there can be added to a campaign, since when, and who placed it. Read only."""
    return await holds.on_account(session, company_id, utc_now_naive().date())


@router.post("/holds/{hold_id}/resume", status_code=status.HTTP_204_NO_CONTENT)
async def resume_account_hold(hold_id: uuid.UUID, body: ResumeBody, session: DbSession, actor: CurrentActor) -> None:
    """The rep (or an admin) lifts an account hold: they can start campaigns there again."""
    await holds.resume(session, actor, hold_id, body.comment, utc_now_naive())


class LinkedInAddress(BaseModel):
    linkedin_url: str = Field(max_length=500, description="Their public LinkedIn profile address, linkedin.com/in/<name>. Anything else is refused, and the rest is tidied.")


@router.post("/drafts/{draft_id}/linkedin-address", response_model=DraftCard)
async def outreach_draft_linkedin_address(draft_id: uuid.UUID, body: LinkedInAddress, session: DbSession, actor: CurrentActor) -> DraftCard:
    """A LinkedIn step whose prospect has no LinkedIn address: the rep who sends it (or an admin) adds it from the card, and Open link works from then on."""
    return await linkedin_address.save(session, actor, draft_id, body.linkedin_url, utc_now_naive())


@router.post("/drafts/{draft_id}/find-linkedin", response_model=AddressFinding)
async def outreach_draft_find_linkedin(draft_id: uuid.UUID, session: DbSession, actor: CurrentActorMayWriteWhileViewingAs) -> AddressFinding:
    """The rep presses Find their LinkedIn on a step with no address: one web search for their profile, kept so pressing again isn't billed again. No daily cap.
    An admin viewing as the rep can press it too: it changes no campaign or prospect, and the search is booked to the admin. Accept and Reject stay the rep's."""
    return await address_finder.find(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/find-linkedin/not-found", response_model=DraftCard)
async def outreach_draft_find_linkedin_not_found(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DraftCard:
    """The rep says they can't find this person: remembered, so no card asks again (the paste box stays)."""
    return await address_finder.not_found(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/find-linkedin/{suggestion_id}/answer", response_model=DraftCard)
async def outreach_draft_find_linkedin_answer(draft_id: uuid.UUID, suggestion_id: uuid.UUID, body: AddressAnswer, session: DbSession, actor: CurrentActor) -> DraftCard:
    """Yes saves the suggested address on the prospect (never replacing one they have). No remembers that page isn't them."""
    return await address_finder.answer(session, actor, draft_id, suggestion_id, body.answer == "yes", utc_now_naive())


@router.post("/drafts/{draft_id}/mark-connect-sent", status_code=status.HTTP_204_NO_CONTENT)
async def mark_outreach_connect_sent(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """A connection request the rep says they already sent: Watchtower checks LinkedIn for it and sends nothing: if it isn't there, the rep sends it."""
    await actions.mark_connect_sent(session, actor, draft_id, utc_now_naive())


class MarkSent(BaseModel):
    note: str | None = Field(None, max_length=200, description="When or how it went, e.g. \"sent on 28 Oct\".")


@router.post("/drafts/{draft_id}/mark-sent", status_code=status.HTTP_204_NO_CONTENT)
async def mark_outreach_draft_sent(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor, body: MarkSent | None = None) -> None:
    """A step sent by hand: it's logged, and the campaign moves on. With LinkedIn checking on, a LinkedIn step waits for Watchtower to find it first."""
    await actions.mark_sent(session, actor, draft_id, utc_now_naive(), note=body.note if body else None)


@router.post("/campaign-starts/{task_id}", response_model=StartResult)
async def start_outreach_campaign(task_id: uuid.UUID, body: StartCampaign, session: DbSession, actor: CurrentActor) -> StartResult:
    return await campaign.start(session, actor, task_id, body, utc_now_naive())


@router.post("/campaign-starts/{task_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
async def dismiss_outreach_campaign(task_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await campaign.dismiss_start(session, actor, task_id, utc_now_naive())


@router.post("/draft-now", response_model=DraftCard, status_code=status.HTTP_201_CREATED)
async def draft_outreach_now(body: DraftNow, session: DbSession, actor: CurrentActor) -> DraftCard:
    """An admin's test of the drafter: one contact, at any hour. It writes a draft and sends nothing."""
    return await draft_now.draft_now(session, actor, body.email, utc_now_naive())


@router.post("/replies/{task_id}/decide", status_code=status.HTTP_204_NO_CONTENT)
async def decide_outreach_reply(task_id: uuid.UUID, body: ReplyChoice, session: DbSession, actor: CurrentActor) -> None:
    """What happens to a campaign now that they've replied. Only the rep it's assigned to, or an admin."""
    await replies.decide(session, actor, task_id, body, utc_now_naive())


@router.post("/finished/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def decide_finished_campaign(task_id: uuid.UUID, body: FinishedChoice, session: DbSession, actor: CurrentActor) -> None:
    """Nurture brings them back in 90 days. Close leaves it there."""
    await campaign.decide_finished(session, actor, task_id, body.choice, utc_now_naive())


@router.get("/settings", response_model=OutreachSettingsView)
async def get_outreach_settings(session: DbSession, actor: CurrentActor) -> OutreachSettingsView:
    return await outreach_settings_module.view(session, actor)


@router.get("/deal-stage-rule", response_model=deal_stage_rule.WouldAffect)
async def get_deal_stage_rule(session: DbSession, actor: CurrentActor) -> deal_stage_rule.WouldAffect:
    """Admins only: whether the demo and Qualified lead rule (R1.2) is on, and how many campaigns it would pause, end or ask about if it ran now. Read only: it changes nothing, and nothing here turns the rule on."""
    if not actor.is_admin:
        raise Forbidden("Only an admin sees this.")
    return await deal_stage_rule.would_affect(session)


@router.put("/settings", response_model=OutreachSettingsView)
async def save_outreach_settings(body: OutreachSettingsChange, session: DbSession, actor: CurrentActor) -> OutreachSettingsView:
    """Only the fields sent are stored (gtm.modules.outreach.settings.save)."""
    return await outreach_settings_module.save(session, actor, body)


@router.post("/drafts/{draft_id}/send-manually", response_model=ManualSend)
async def send_outreach_draft_manually(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ManualSend:
    """Open Gmail with it filled in, when the inboxes are full today. The copy that leaves the inbox is linked back to it."""
    return await actions.send_manually(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/retry", response_model=DraftCard)
async def retry_outreach_draft(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> DraftCard:
    return await actions.retry(session, actor, draft_id, utc_now_naive())


@router.post("/drafts/{draft_id}/from", response_model=DraftCard)
async def choose_outreach_draft_from(draft_id: uuid.UUID, body: FromChange, session: DbSession, actor: CurrentActor) -> DraftCard:
    """Override the From rotation picked (spec 49.6): this card, and later emails to someone with no earlier thread."""
    return await from_choice.choose(session, actor, draft_id, body.inbox_id, utc_now_naive())


@router.post("/waiting/end", response_model=waiting_actions.WaitingResult)
async def outreach_waiting_end(body: waiting_actions.WaitingItems, session: DbSession, actor: CurrentActor) -> waiting_actions.WaitingResult:
    """End campaigns on people who haven't started, as the rep's own click (one, or a whole group after a count confirm). Anyone whose reason has changed since the page was read is left alone."""
    return await waiting_actions.end(session, actor, body, utc_now_naive())


@router.post("/waiting/keep", response_model=waiting_actions.WaitingResult)
async def outreach_waiting_keep(body: waiting_actions.WaitingItems, session: DbSession, actor: CurrentActor) -> waiting_actions.WaitingResult:
    """Keep waiting: hide these lines until their reason changes."""
    return await waiting_actions.keep(session, actor, body, utc_now_naive())
