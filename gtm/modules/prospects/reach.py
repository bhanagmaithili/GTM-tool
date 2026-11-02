"""Who a person can still be reached on, and how. One rule behind every Email, Call and LinkedIn button, and the check on a send.

It reads the sequence rule's own contact_stop. Two of its reasons stop a campaign but not a person: someone who replied is owed an
answer, and a booked meeting needs confirming, so those stay live with a note. Nothing here is a send: a person always presses it.
"""
from __future__ import annotations

import uuid
from email.utils import getaddresses
from types import SimpleNamespace
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.schemas import ChannelReach, ProspectReach
from gtm.modules.sequences.rules import contact_stop
from gtm.platform.errors import NotFound
from gtm.platform.outbound import BLOCKED_NOTE, may_reach

# No live button on any channel. To follow the rule to the letter, move "replied" and "meeting_booked" up here from NOTES.
OFF_EVERYWHERE = {"do_not_contact": "Marked do not contact.", "unsubscribed": "They opted out.", "not_interested": "Marked not interested."}
NOTES = {"replied": "They replied, so this is you answering them, outside any campaign.", "meeting_booked": "A meeting is booked with them."}
BOUNCED_ADDRESS = "Their email bounced, so this address won't reach them."
DND_ACCOUNT = "Their account is marked do not contact."
_LIVE = ChannelReach(live=True)


def _stop_beyond_the_bounce(contact: Any) -> str | None:
    """contact_stop answers "bounced" before it looks at the rest. A bad address says nothing about whether they want to hear from us."""
    def clear(value: str | None) -> str | None:
        return None if (value or "").lower() == "bounced" else value

    return contact_stop(SimpleNamespace(
        do_not_contact=getattr(contact, "do_not_contact", False), call_disposition=contact.call_disposition, account_status=contact.account_status,
        sequence_status=clear(contact.sequence_status), instantly_status=clear(contact.instantly_status), linkedin_status=contact.linkedin_status,
    ))  # fmt: skip


def reach_of(contact: Any, account: Any = None) -> ProspectReach:
    stop = _stop_beyond_the_bounce(contact)
    reason = OFF_EVERYWHERE.get(stop or "")
    if reason is None and account is not None and (account.account_status or "").lower() == "dnd":
        reason = DND_ACCOUNT
    if reason is not None:
        off = ChannelReach(live=False, reason=reason)
        return ProspectReach(email=off, call=off, linkedin=off)
    bounced = contact_stop(contact) == "bounced" or (contact.email_status or "").lower() == "bounced"
    return ProspectReach(email=ChannelReach(live=False, reason=BOUNCED_ADDRESS) if bounced else _LIVE, call=_LIVE, linkedin=_LIVE, note=NOTES.get(stop or ""))


async def for_prospect(session: AsyncSession, prospect_id: uuid.UUID) -> ProspectReach:
    contact = await session.get(ProspectRecord, prospect_id)
    if contact is None:
        raise NotFound("No such prospect.")
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    return reach_of(contact, account)


def addresses_in(*fields: str | None) -> list[str]:
    """The addresses in To and CC, lower-cased, without the names around them."""
    return sorted({address.strip().lower() for _, address in getaddresses([field for field in fields if field]) if "@" in address})


async def _people_at(session: AsyncSession, addresses: list[str]) -> list[ProspectRecord]:
    return list((await session.scalars(select(ProspectRecord).where(func.lower(ProspectRecord.email).in_(addresses)))).all())


async def send_refusal(session: AsyncSession, addresses: list[str]) -> str | None:
    """Why this email mustn't go, or None. Checked on the server, so it holds for an address typed by hand and for every page that sends."""
    if any(not may_reach(address) for address in addresses):
        return BLOCKED_NOTE
    for contact in await _people_at(session, addresses):
        account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
        state = reach_of(contact, account).email
        if not state.live:
            return f"Not sent: {contact.email}. {state.reason}"
    return None


async def person_at(session: AsyncSession, addresses: list[str]) -> uuid.UUID | None:
    """The one prospect this goes to, so the send lands on their timeline even when the page didn't say who."""
    people = await _people_at(session, addresses)
    return people[0].id if len(people) == 1 else None
