"""Who a deal email can go to: the people on the deal, the meeting's attendees and the deal's team, for the card's To and Copy fields.

The picker offers people the rep may tick; one who can't be written to is listed with the reason. A typed address is allowed (the send path
sends to any address), but a person who has asked not to be contacted is refused whichever way they were added: when the draft is edited
and again at the send, for the copies as much as the To line (Rakesh, 12 Nov 2026).
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import column, func, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import copies
from gtm.modules.dealcycle.models import DealDraftRecord
from gtm.modules.deals.models import DealContactRecord, DealRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.meetings import repo as meeting_repo
from gtm.modules.sequences.rules import contact_stop
from gtm.platform.domains import is_internal_address
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

_meetings = table("meetings", column("id", UUID), column("attendees", JSONB))


class RecipientOption(BaseModel):
    name: str
    email: str | None
    role: str | None = None
    source: Literal["deal", "invite", "team"] = Field(description="On the deal, only on the meeting's invite, or the deal's own team.")
    attended: bool = Field(description="On the meeting's invite: the people a minutes email usually goes to.")
    selectable: bool
    reason: str | None = Field(None, description="Why they can't be picked.")
    unsubscribed: bool = Field(False, description="Opted out of outreach. Marked, not blocked: a one-to-one email about their deal may still go (Rakesh, 12 Nov 2026).")


class RecipientOptions(BaseModel):
    options: list[RecipientOption]
    attendees: list[str] = Field(description="The addresses of everyone from outside on the meeting's invite who can be written to: one click adds them all.")


def _name(first: str | None, last: str | None, fallback: str | None) -> str:
    return " ".join(part for part in (first, last) if part) or (fallback or "Someone")


def _refusal(person: Any) -> str | None:
    if person.do_not_contact:
        why = (getattr(person, "do_not_contact_reason", None) or "").strip().rstrip(".")
        return f"Has asked not to be contacted{f': {why}' if why else ''}."
    if (person.email_status or "").lower() in ("bounced", "invalid") or (person.sequence_status or "").lower() == "bounced":
        return "Their email address bounced."
    return None


async def blocked(session: AsyncSession, emails: list[str]) -> list[tuple[str, str]]:
    """The addresses among these of people who have asked not to be contacted, with what to say."""
    wanted = [email.strip().lower() for email in emails if email and email.strip()]
    if not wanted:
        return []
    rows = (await session.execute(select(ProspectRecord.email, ProspectRecord.do_not_contact_reason).where(ProspectRecord.do_not_contact.is_(True), func.lower(ProspectRecord.email).in_(wanted)))).all()
    return [(email, f"{email} has asked not to be contacted.") for email, _ in rows]


async def options(session: AsyncSession, row: DealDraftRecord, deal: DealRecord) -> RecipientOptions:
    sender_own = await copies.own_addresses(session, row.sender_id)
    deal_people = (await session.execute(
        select(ProspectRecord, DealContactRecord.role).join(DealContactRecord, DealContactRecord.contact_id == ProspectRecord.id).where(DealContactRecord.deal_id == deal.id)
    )).all()  # fmt: skip
    invited: list[dict[str, Any]] = []
    if row.meeting_id:
        raw = await session.scalar(select(_meetings.c.attendees).where(_meetings.c.id == row.meeting_id))
        invited = [item for item in (raw if isinstance(raw, list) else []) if isinstance(item, dict) and str(item.get("email") or "").strip()]
    internal = await meeting_repo.internal_domains(session)
    invited_emails = {str(item["email"]).strip().lower() for item in invited}
    out: list[RecipientOption] = []
    seen: set[str] = set()
    for person, role in deal_people:
        email = (person.email or "").strip().lower() or None
        reason = "No email address on file." if not email else _refusal(person)
        if email:
            seen.add(email)
        out.append(RecipientOption(name=_name(person.first_name, person.last_name, person.email), email=email, role=role or person.buying_role or person.title, source="deal",
                                   attended=bool(email and email in invited_emails), selectable=reason is None, reason=reason, unsubscribed=contact_stop(person) == "unsubscribed"))  # fmt: skip
    for item in invited:
        email = str(item["email"]).strip().lower()
        if email in seen or email in sender_own or "@" not in email or is_internal_address(email, internal):
            continue  # teammates come in through the deal's team, not the invite
        seen.add(email)
        known = await session.scalar(select(ProspectRecord).where(func.lower(ProspectRecord.email) == email).limit(1))
        reason = _refusal(known) if known is not None else None
        out.append(RecipientOption(name=str(item.get("name") or email), email=email, role=None, source="invite", attended=True, selectable=reason is None, reason=reason, unsubscribed=known is not None and contact_stop(known) == "unsubscribed"))
    team = (await session.execute(select(UserRecord.name, UserRecord.email).where(UserRecord.id.in_([i for i in (deal.assigned_to_id, deal.sdr_id) if i])))).all() if (deal.assigned_to_id or deal.sdr_id) else []
    for name, email in team:
        address = (email or "").strip().lower()
        if address and address not in sender_own and address not in seen:
            seen.add(address)
            out.append(RecipientOption(name=name or address, email=address, role="On the deal's team", source="team", attended=False, selectable=True))
    return RecipientOptions(options=out, attendees=[o.email for o in out if o.attended and o.selectable and o.email and o.source != "team"])


async def set_for(session: AsyncSession, row: DealDraftRecord, to: Iterable[str] | None, cc: Iterable[str] | None) -> None:
    """A rep's change to a draft's To and Copy: a field left out stays as it is, the sender is never copied, and nobody who has asked not to
    be contacted can be added (they may already be on what the agent drafted)."""
    before = {address.lower() for address in [*(row.to_emails or []), *(row.cc_emails or [])]}
    new_to = [email.strip().lower() for email in to if "@" in email] if to is not None else list(row.to_emails or [])
    new_cc = await copies.without_sender(session, row.sender_id, cc) if cc is not None else list(row.cc_emails or [])
    if refused := await blocked(session, [address for address in [*new_to, *new_cc] if address not in before]):
        raise Unprocessable(refused[0][1])
    row.to_emails, row.cc_emails = new_to, new_cc
