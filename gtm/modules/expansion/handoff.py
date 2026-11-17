"""Accepting a play card hands it to the account's owner (D42-3): an expansion deal, and a draft email waiting on their Review & send.

Marketing side only. The deal is a Sales deal on the customer's account (tagged ``expansion``, no origin, the first active stage of the Sales pipeline) for the
account's AE; with no AE nothing is made and the accept is refused, because a deal nobody owns is what the ownership check flags. The email is a plain
template, never written by a model and never sent: it is a draft the owner edits and approves, like any other on Review & send. Partnerships has no
expansion deals yet (parity, for Rakesh to decide).
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.advocacy.test_lead_guard import marked_address
from gtm.modules.dealcycle.closed import closed_stages
from gtm.modules.dealcycle.models import DealDraftRecord
from gtm.modules.dealcycle.vocabulary import DRAFT, EMAIL
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealContactRecord, DealRecord, StageHistoryRecord
from gtm.modules.expansion import service
from gtm.modules.expansion.models import ExpansionPlayRecord as Play
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import is_test_lead
from gtm.platform.types import utc_now_naive

PROMPT_KEY = "expansion_play"
TAG = "expansion"
NO_OWNER = "This customer has no AE, so there is nobody to hand the expansion to. Give the account an AE first (the ownership check lists these)."
NO_STAGE = "The Sales pipeline has no active stage to start an expansion deal in."


async def first_active_stage(session: AsyncSession) -> str:
    for stage in (await deal_stages.load_for(session, workspace.SALES)).stages:
        if stage.group == "active":
            return stage.id
    raise Unprocessable(NO_STAGE)


async def _contact(session: AsyncSession, account_id: uuid.UUID) -> ProspectRecord | None:
    """Someone at the customer who can be written to: has an address and hasn't asked not to be contacted. The first by name, so it is the same one each time."""
    p = ProspectRecord
    rows = (await session.scalars(select(p).where(p.company_id == account_id, p.email.is_not(None), p.email != "", p.do_not_contact.is_not(True)).order_by(p.last_name, p.first_name, p.id))).all()
    return next((row for row in rows if not is_test_lead(row) and not marked_address(row.email)), None)  # a test lead (or a marked test address) is never the recipient


def template(account: str, person: ProspectRecord | None, owner: UserRecord) -> tuple[str, str]:
    hello = f"Hi {person.first_name}," if person is not None and person.first_name else "Hi,"
    subject = f"{account}: what's next after go-live"
    body = (
        f"{hello}\n\nNow that {account} is live, I would like to hear how it is going and where else Beacon could help your team.\n\n"
        f"Do you have 20 minutes in the next couple of weeks?\n\n{owner.name}"
    )
    return subject, body


async def open_expansion(session: AsyncSession, play: Play, actor: Actor) -> None:
    """Make the expansion deal and the draft email for the account's AE, and record both on the play. Call after the play is accepted; raises before anything is added."""
    account = await session.get(AccountRecord, play.account_id)
    if account is None or account.deleted_at is not None or account.merged_into_id is not None:
        raise Unprocessable("That customer account is gone.")
    if account.assigned_to_id is None:
        raise Unprocessable(NO_OWNER)
    owner = await session.get(UserRecord, account.assigned_to_id)
    if owner is None or not owner.is_active:
        raise Unprocessable(NO_OWNER)
    already = await session.scalar(select(DealRecord.id).where(DealRecord.company_id == account.id, DealRecord.workspace == workspace.SALES, DealRecord.deleted_at.is_(None), DealRecord.tags.contains([TAG]), DealRecord.stage.not_in(await closed_stages(session))).limit(1))
    if already is not None:
        raise Conflict("This customer already has an open expansion deal. Work that one, or close it, before accepting another play.")
    stage, now, deal_id = await first_active_stage(session), utc_now_naive(), uuid.uuid4()
    deal = DealRecord(
        id=deal_id, company_id=account.id, name=f"{account.name} - Expansion", pipeline_type="deal", workspace=workspace.SALES, stage=stage, assigned_to_id=owner.id, sdr_id=account.sdr_id,
        stage_entered_at=now, days_in_stage=0, description=f"Expansion play accepted by {actor.name} from the go-live '{play.title}'.", email_cc_alias=f"deal-{deal_id.hex[:12]}",
        tags=[TAG], use_case=[], created_at=now, updated_at=now)  # fmt: skip
    session.add(deal)
    await session.flush()
    session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal_id, from_stage=None, to_stage=stage, changed_by_id=actor.user_id, changed_at=now, reason="Expansion play accepted.", source="expansion_play"))
    person = await _contact(session, account.id)
    if person is not None:
        session.add(DealContactRecord(deal_id=deal_id, contact_id=person.id, role="Customer contact", added_at=now, added_by_user_id=actor.user_id))
    subject, body = template(account.name, person, owner)
    draft = DealDraftRecord(
        id=uuid.uuid4(), deal_id=deal_id, prompt_key=PROMPT_KEY, channel=EMAIL, why="A play card for this customer was accepted: a first note to open the expansion conversation." + ("" if person else " Add who to write to before you send it."),
        sender_id=owner.id, to_emails=[person.email] if person is not None else [], cc_emails=[], subject=subject, body=body, generated_body=body, status=DRAFT, attachments=[], ae_checklist=[], flags=[], created_at=now, updated_at=now)  # fmt: skip
    session.add(draft)
    await session.flush()
    play.deal_id, play.draft_id = deal_id, draft.id
    service.log(session, "play", play.id, actor, "handed_off", f"expansion deal made for {owner.name}; a draft email is waiting on their Review & send. Nothing was sent.")
