"""What happens after a lead is accepted by the automation (R21 release 4): its company enters Sales sourcing tagged marketing, and the chat post.

Both are best effort and never undo the assignment: a failure is written to the lead's history. The chat post needs its own switch AND the
"Marketing leads" chat space (key marketing_leads, seeded off) set up and enabled in Settings > Notifications; it tags the SDR the rotation picked.
The sourcing row is the "company research hasn't run yet" kind (status agency_review), channel marketing: Annie reviews it in Sales sourcing, and approving and
assigning it in the Account Backlog creates the account the usual way (backlog.assign), which is where it moves to regular accounts. No account or prospect is written here.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import google_chat
from gtm.modules.intake import activity, side
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadAutomationRecord
from gtm.modules.notifications import audience
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationSettingsRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.vocabulary import AGENCY_REVIEW
from gtm.platform.identity import UserRecord

log = logging.getLogger(__name__)
SPACE_KEY = "marketing_leads"
TAG = "marketing"
TEST_LABEL = "[TEST] "  # a test lead's posts say so


async def add_to_research(session: AsyncSession, lead: Lead, now: datetime) -> str:
    """One Sales sourcing row for the lead's company, tagged marketing, unless it is already an account or already there."""
    if lead.is_test:  # a test lead never adds a company to Sales sourcing: Annie and the owners' lists stay clean
        activity.add(session, lead.id, "research_started", "[TEST] A test lead: no company was added to Sales sourcing.", agent="Lead automation", detail={"test": True})
        return "test"
    if lead.side == "partnership":
        return "partner"  # a partnership lead never enters Sales sourcing (intake/side.py makes its Partnerships row)
    domain = (lead.domain or "").strip().lower()
    if not domain:
        return "no_domain"
    motion = lead.motion if lead.side == "sales" and lead.motion in ("M1", "M2", "M4") else "M1"  # the qualifier's sales motion, else Enterprise as before
    from gtm.modules.intake import domain_match

    account = await domain_match.find_one(session, domain)  # an alias or a subdomain of an account we have is that account, never a new sourcing row
    if account is not None:
        activity.add(session, lead.id, "research_started", f"{account.name} is already an account, so no new Sales sourcing row was added.", agent="Lead automation", detail={"account_id": str(account.id)})
        return "account"
    row = await session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.section == "sales", SourcingAccountRecord.domain == domain, SourcingAccountRecord.is_test.is_(False)).limit(1))
    if row is not None:
        activity.add(session, lead.id, "research_started", f"{row.company_name} is already in Sales sourcing ({row.status.replace('_', ' ')}).", agent="Lead automation", detail={"sourcing_account_id": str(row.id)})
        return "exists"
    row = SourcingAccountRecord(
        id=uuid.uuid4(), section="sales", motion=motion, domain=domain, company_name=lead.company_name or domain, status=AGENCY_REVIEW, is_test=bool(lead.is_test), channel=TAG, source_id=f"lead:{lead.id}",
        research={"source": "marketing_lead", "lead_id": str(lead.id), "title": lead.title, "country": lead.country, "form": lead.form}, research_history=[], review_loop_state="none",
        routing_notes=[{"reason": "A marketing lead was accepted for this company; company research hasn't run yet.", "at": now.isoformat(), "routed_from": "marketing_lead"}], created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(row)
    activity.add(session, lead.id, "research_started", f"Added {row.company_name} to Sales sourcing, tagged marketing: company research hasn't run yet, and Annie reviews it there.", agent="Lead automation", detail={"sourcing_account_id": str(row.id)})
    return "added"


async def chat_post(session: AsyncSession, lead: Lead, person: UserRecord, cfg: LeadAutomationRecord, now: datetime) -> str:
    """"Marketing lead received, assigned to <SDR>", tagging them. Off until the switch and the space are both on."""
    if not cfg.chat_post_on:
        return "off"
    if lead.is_test and lead.side == "partnership":  # test data never reaches Partnerships or its chat; a Sales test lead posts to the Marketing leads chat marked [TEST]
        activity.add(session, lead.id, "chat_posted", "A test lead on the Partnership side: nothing was posted to the chat.", agent="Lead automation", detail={"ok": None, "test": True}, at=now.replace(tzinfo=UTC))
        return "test"
    from gtm.modules.notifications import service as notification_service

    space, on = await notification_service.post_space(session, "marketing_lead_received", None, SPACE_KEY)  # the rule's chosen space, else the Marketing leads space it has always used
    if not on:
        return "off"
    if notification_settings.can_post(space) is not None:
        return "no_space"
    url = notification_settings.webhook_of(space)
    if not url or not google_chat.allowed_here(url):
        return "not_allowed"
    settings = await session.scalar(select(NotificationSettingsRecord).limit(1))
    who = audience.mention_or_name(person.email, person.name, settings)  # a real tag only with their numeric Chat ID, else their name in plain words
    existing = ""
    try:  # a lead on an account we already have says so, with its status, and tags the account's AE too
        from gtm.modules.intake import account_state

        state = await account_state.of_lead(session, lead)
        if state.account_id is not None:
            existing = f" Existing account ({state.status.replace('_', ' ') if state.status else 'no status'})"
            if state.owner_id and state.owner_id != person.id and (ae := await session.get(UserRecord, state.owner_id)) is not None:
                existing += f", AE {audience.mention_or_name(ae.email, ae.name, settings)}"
            existing += "."
    except Exception:  # noqa: BLE001  the post goes out without it
        existing = ""
    name = " ".join(filter(None, [lead.first_name, lead.last_name])) or lead.email or "A lead"
    company = lead.company_name or lead.domain
    try:
        text = f"{TEST_LABEL if lead.is_test else ''}Marketing lead received: {name}{f' ({company})' if company else ''}, assigned to {who}.{existing}{side.importance_line(lead)}"
        await google_chat.post(url, text)
    except Exception as error:  # a chat problem never undoes the assignment
        log.warning("marketing lead chat post failed: %s", error)
        activity.add(session, lead.id, "chat_posted", f"The chat post failed: {str(error)[:200]}", agent="Lead automation", detail={"ok": False}, at=now.replace(tzinfo=UTC))
        return "failed"
    activity.add(session, lead.id, "chat_posted", f"{TEST_LABEL if lead.is_test else ''}Posted to the Marketing leads chat, tagging {person.name}. It said: {text}", agent="Lead automation", detail={"ok": True, "text": text}, at=now.replace(tzinfo=UTC))
    return "posted"


async def converted(session: AsyncSession, row: SourcingAccountRecord, actor_id: uuid.UUID | None, now: datetime) -> None:
    """Annie approved and assigned a marketing-tagged Sales sourcing row in the Account Backlog: its lead is Converted to a sales account."""
    source = row.source_id or ""
    if row.channel != TAG or not source.startswith("lead:"):
        return
    try:
        lead = await session.get(Lead, uuid.UUID(source.removeprefix("lead:")))
    except ValueError:
        return
    if lead is None or lead.status == "converted":
        return
    lead.status = "converted"
    from gtm.modules.intake import first_touch

    await first_touch.apply(session, lead, account_id=row.company_id, actor_id=actor_id)  # the account made by the approval gets the lead's first touch
    activity.add(session, lead.id, "annie_approved", "Approved in the Account Backlog and given to an AE.", actor_id=actor_id)
    activity.add(session, lead.id, "converted", "Converted to a sales account.", actor_id=actor_id, detail={"account_id": str(row.company_id) if row.company_id else None})
