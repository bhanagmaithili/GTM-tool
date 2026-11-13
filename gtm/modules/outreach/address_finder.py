"""Find their LinkedIn, from a LinkedIn step whose prospect has no address (Rakesh, 14 Nov 2026).

Only when a rep presses the button: never a background pass. It reuses the Sales Navigator profile finder as it is (Google through treg, then Exa; the same strict name and
company match) on the prospect's name and account. The result is kept as a suggestion, so pressing again isn't billed again, and each call is logged in ai_calls (feature
draft_profile). A rep has 25 finds in 24 hours and the workspace 300, counted from the suggestion rows. The rep's Yes saves the address through the same save as a pasted one and never replaces
an address the prospect has; a No is kept for that prospect and page. Nothing runs unless TREG_TOKEN is set; if Exa fails the answer is Google's alone.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import treg
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_watch import profile_finder
from gtm.modules.outreach import actions, linkedin_address
from gtm.modules.outreach.address_schemas import AddressFinding
from gtm.modules.outreach.models import AddressSuggestionRecord
from gtm.modules.outreach.schemas import DraftCard
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import ai
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable

log = logging.getLogger(__name__)
FEATURE = "draft_profile"
REP_DAILY_CAP = 25
WORKSPACE_DAILY_CAP = 300
_s = AddressSuggestionRecord
_BILLED = ("google", "exa", "none")


async def _sender_draft(session: AsyncSession, actor: Actor, draft_id: uuid.UUID):
    draft, enrollment = await actions._draft(session, actor, draft_id)
    if draft.channel not in LINKEDIN_CHANNELS:
        raise Unprocessable("Only a LinkedIn step needs a LinkedIn address.")
    if not (actor.is_admin or actor.user_id == enrollment.sender_id):
        raise Forbidden("Only whoever sends this step, or an admin, can find their LinkedIn address.")
    contact = await session.get(ProspectRecord, draft.contact_id)
    if contact is None:
        raise Unprocessable("That prospect isn't there any more.")
    await session.refresh(contact)
    return draft, contact


def _name(contact: ProspectRecord) -> str:
    return f"{contact.first_name or ''} {contact.last_name or ''}".strip()


def _finding(contact: ProspectRecord, company: str, state: str, row: _s | None = None, message: str | None = None) -> AddressFinding:
    url = row.url if row is not None and row.status == "open" else None
    return AddressFinding(
        state="found" if url else state, suggestion_id=row.id if url and row else None, url=url, via=row.via if url and row else None, name=_name(contact), company=company,
        message=message,
    )  # fmt: skip


async def _used(session: AsyncSession, now: datetime, rep: uuid.UUID | None = None) -> int:
    query = select(func.count()).select_from(_s).where(_s.created_at >= now - timedelta(days=1), _s.via.in_(_BILLED))
    if rep is not None:
        query = query.where(_s.requested_by == rep)
    return await session.scalar(query) or 0


async def find(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime, web: treg.TregClient | None = None) -> AddressFinding:
    draft, contact = await _sender_draft(session, actor, draft_id)
    company = (await session.scalar(select(AccountRecord.name).where(AccountRecord.id == contact.company_id))) or ""
    if contact.linkedin_url:
        return _finding(contact, company, "has_address", message="They already have a LinkedIn address.")
    earlier = (await session.scalars(select(_s).where(_s.contact_id == contact.id).order_by(_s.created_at.desc()))).all()
    # Pressing again within a day shows the same answer and bills nothing; after that a new search is allowed.
    recent = next((row for row in earlier if row.created_at >= now - timedelta(days=1) and row.status != "kept"), None)
    if recent is not None:
        return _finding(contact, company, "none", recent, "Nothing sure turned up for them. Paste the address instead.")
    if await _used(session, now, actor.user_id) >= REP_DAILY_CAP or await _used(session, now) >= WORKSPACE_DAILY_CAP:
        return _finding(contact, company, "limit", message="Daily limit reached, paste the address instead.")
    name = _name(contact)
    if web is None:
        from gtm.modules.research import web as research_web

        web = research_web.client({"feature": FEATURE})
    if web is None:
        return _finding(contact, company, "unavailable", message="Finding it isn't available right now, paste the address instead.")
    if len(name.split()) < 2 or not company:
        return _finding(contact, company, "none", message="There isn't enough to search on (a first and last name, and a company). Paste the address instead.")
    try:
        url, via, calls = await profile_finder.find(web, name, company)
    except Exception:  # noqa: BLE001 - a search provider's failure must not break the card; the rep can still paste.
        log.exception("address finder: the search failed")
        return _finding(contact, company, "unavailable", message="The search didn't answer, paste the address instead.")
    for call in calls:
        ai.log_spend(session, user_id=actor.user_id, feature=FEATURE, service=f"treg:{call.endpoint}", cost=call.cost, latency_ms=call.latency_ms, outcome="ok" if call.ok else "error")
    if calls and not any(call.ok for call in calls):
        await session.commit()  # the spend log, nothing else; nothing is kept, so trying again later asks again
        return _finding(contact, company, "unavailable", message="The search didn't answer, paste the address instead.")
    rejected = {row.url for row in earlier if row.status == "no"}
    if url in rejected:
        url, via = None, "none"  # They said no to this page before.
    row = _s(id=uuid.uuid4(), contact_id=contact.id, requested_by=actor.user_id, url=url, via=via, status="open" if url else "none", created_at=now)
    session.add(row)
    await session.commit()
    return _finding(contact, company, "none", row, "Nothing sure turned up for them. Paste the address instead.")


async def answer(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, suggestion_id: uuid.UUID, yes: bool, now: datetime) -> DraftCard:
    draft, contact = await _sender_draft(session, actor, draft_id)
    row = await session.get(_s, suggestion_id)
    if row is None or row.contact_id != contact.id:
        raise NotFound("That suggestion isn't there any more.")
    if row.status == "open" and row.url:
        row.answered_at = now
        if not yes:
            row.status = "no"
        elif contact.linkedin_url:
            row.status = "kept"  # They gained an address meanwhile: never replaced.
        else:
            card = await linkedin_address.save(session, actor, draft_id, row.url, now)  # same checks and same effect as a pasted address
            row.status = "yes"
            await session.commit()
            return card
        await session.commit()
    return await actions._card(session, draft)
