"""What the connected-mailbox sync logs, now that it is the only way email reaches the CRM.

Zippy CC is retired (owner decision, 2026-10-27): nobody CCs a shared address to file an email
any more, so the sync reads each rep's own Gmail and decides from the message itself. The rules
follow what the CRMs that log from connected mailboxes do (HubSpot's never-log list, Salesforce
Einstein Activity Capture's matching, Attio's internal-mail rule):

- Only mail people exchanged. An unsent draft or a chat never is. From outside the team, mail
  Gmail files under Promotions, Social or Forums isn't, nor is anything whose headers say a list,
  a bulk send or an auto-responder sent it. Our own outreach is kept whatever its headers say:
  the tool that sent it may add list headers of its own.
- The never-log list: an email with any participant whose address or domain is on it is not
  logged. Rows with no person apply to every mailbox; a person's rows apply only to theirs.
- A reply follows its thread: when an earlier message it answers is filed on a deal, so is it.
- A send from the CRM is logged as it goes out, under Gmail's id for it. When the sync meets the
  sent copy, that row takes the real Message-ID instead of the email being logged a second time.
- A prospect answering an email we sent has replied: it ends their sequence, as an Instantly
  reply does, and the email counts as a reply wherever replies are counted.
- A test prospect's answer comes from their plain mailbox with no tag (Gmail drops it), so one in a
  thread that went to their test address is put back as coming from that address.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import String, and_, column, func, or_, select, table, update
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.gmail_inbox import EmailMessage
from app.models.activity import Activity
from app.models.contact import Contact
from app.models.deal import Deal
from gtm.platform.domains import could_play_a_prospect, tagged_address_for

logger = logging.getLogger(__name__)

UNSENT_LABELS = frozenset({"DRAFT", "CHAT"})
BULK_CATEGORIES = frozenset({"CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"})
REPLY_REASON = "mailbox reply"

_never_log = table("email_never_log", column("value", String), column("user_id", PG_UUID(as_uuid=True)))


def not_exchanged(msg: EmailMessage, *, from_team: bool) -> str | None:
    """Why this isn't mail a person exchanged with someone, or None when it is."""
    labels = set(msg.labels or [])
    unsent = labels & UNSENT_LABELS
    if unsent:
        return sorted(unsent)[0].lower()
    if from_team:
        return None
    category = labels & BULK_CATEGORIES
    if category:
        return sorted(category)[0].lower()
    return msg.bulk_reason or None


async def never_log(session: AsyncSession, user_id: UUID | None) -> frozenset[str]:
    """The addresses and domains whose email this person's mailbox never logs."""
    who = _never_log.c.user_id.is_(None) if user_id is None else or_(_never_log.c.user_id.is_(None), _never_log.c.user_id == user_id)
    return frozenset((await session.execute(select(_never_log.c.value).where(who))).scalars().all())


def blocked(addresses: Iterable[str], values: frozenset[str]) -> str | None:
    """The never-log entry one of these addresses matches (a domain covers its subdomains), or None."""
    if not values:
        return None
    for address in addresses:
        addr = (address or "").strip().lower()
        if addr in values:
            return addr
        domain = addr.rpartition("@")[2]
        while domain:
            if domain in values:
                return domain
            domain = domain.partition(".")[2]
    return None


async def adopt_crm_send(session: AsyncSession, msg: EmailMessage, user_id: UUID) -> bool:
    """True when this is the sent copy of an email the CRM logged under Gmail's id; that row takes the Message-ID."""
    if not msg.gmail_id or not msg.message_id or msg.message_id == msg.gmail_id:
        return False
    found = (await session.execute(
        select(Activity.id).where(Activity.email_message_id == msg.gmail_id, Activity.created_by_id == user_id).limit(1)
    )).first()  # fmt: skip
    if found is None:
        return False
    await session.execute(update(Activity).where(Activity.id == found[0]).values(email_message_id=msg.message_id))
    return True


def thread_ids(msg: EmailMessage) -> list[str]:
    """The Message-IDs this one answers, nearest first."""
    ids = [msg.in_reply_to, *reversed(msg.references or [])]
    return [i for i in dict.fromkeys(ids) if i and i != msg.message_id]


async def tag_test_prospect_reply(session: AsyncSession, msg: EmailMessage, mailbox: str) -> bool:
    """rakesh@beacon.li answering mail sent to rakesh+tp1@beacon.li is the test prospect talking. Only on such a thread: anything else he sends is his own."""
    if not could_play_a_prospect(msg.from_addr):
        return False
    on_thread = []
    if ids := thread_ids(msg):
        on_thread.append(Activity.email_message_id.in_(ids))
    if msg.thread_id:
        # Gmail's thread ids are per mailbox, so this only finds what this mailbox logged or sent.
        on_thread.append(and_(Activity.event_metadata["gmail_thread_id"].astext == msg.thread_id, func.lower(Activity.event_metadata["synced_by_email"].astext) == mailbox.lower()))
    if not on_thread:
        return False
    plus = f"{msg.from_addr.strip().lower().partition('@')[0]}+"
    went_there = or_(func.lower(Activity.email_to).contains(plus, autoescape=True), func.lower(Activity.email_cc).contains(plus, autoescape=True))
    rows = (await session.execute(select(Activity.email_to, Activity.email_cc).where(or_(*on_thread), went_there).order_by(Activity.created_at.desc()))).all()
    for row in rows:
        if tagged := tagged_address_for(f"{row.email_to or ''}, {row.email_cc or ''}", msg.from_addr):
            msg.from_addr = tagged
            return True
    return False


async def thread_deal(session: AsyncSession, msg: EmailMessage) -> UUID | None:
    """The deal the thread this message answers is filed on (its latest filing), if any."""
    ids = thread_ids(msg)
    if not ids:
        return None
    row = (await session.execute(
        select(Activity.deal_id).join(Deal, Deal.id == Activity.deal_id)
        .where(Activity.email_message_id.in_(ids), Deal.deleted_at.is_(None))
        .order_by(Activity.created_at.desc()).limit(1)
    )).first()  # fmt: skip
    return row[0] if row else None


async def answers_our_email(session: AsyncSession, msg: EmailMessage, team_domains: Iterable[str]) -> bool:
    """True when this message answers an email someone on the team sent."""
    ids = thread_ids(msg)
    domains = sorted({d.lower() for d in team_domains if d})
    if not ids or not domains:
        return False
    sender_domain = func.split_part(func.lower(Activity.email_from), "@", 2)
    row = (await session.execute(
        select(Activity.id).where(Activity.email_message_id.in_(ids), sender_domain.in_(domains)).limit(1)
    )).first()  # fmt: skip
    return row is not None


async def record_reply(session: AsyncSession, contact_id: UUID, msg: EmailMessage | None = None) -> int:
    """A prospect replied from a mailbox thread: end their sequence, mark them replied, and have the agent read it for an opt-out. Returns enrollments ended."""
    from app.services.disposition_effects import _should_advance
    from app.services.sequences import stop_contact_enrollments
    from gtm.modules.outreach import replies_elsewhere

    stopped = await stop_contact_enrollments(session, contact_id=contact_id, reason=REPLY_REASON)
    contact = await session.get(Contact, contact_id)
    if contact is not None and _should_advance(contact.sequence_status, "replied"):
        contact.sequence_status = "replied"
        contact.updated_at = datetime.now(UTC).replace(tzinfo=None)
        session.add(contact)
    if msg is not None:
        await replies_elsewhere.read_from_mailbox(session, contact_id, message_id=msg.message_id, subject=msg.subject, sender=msg.from_addr, now=datetime.now(UTC).replace(tzinfo=None))
    return stopped


async def sequence_mail(session: AsyncSession, msg: EmailMessage) -> bool:
    """A bounce of, or an out-of-office answer to, one of our sequence emails: the sequence reacts (stopped and the
    address marked, or paused until they're back) and the notice itself isn't logged. False for anything else."""
    from gtm.modules.sequences import inbound

    if inbound.is_bounce(msg.from_addr, msg.subject):
        await inbound.on_bounce(session, message_ids=inbound.original_ids(msg.in_reply_to, msg.references, msg.body_text),
                                addresses=inbound.bounced_addresses(msg.body_text))  # fmt: skip
        return True
    if inbound.is_auto_reply(msg.subject, msg.bulk_reason):
        contact_id = await inbound.our_contact_for(session, thread_ids(msg))
        if contact_id is not None:
            await inbound.on_auto_reply(session, contact_id, back=inbound.return_date(f"{msg.subject}\n{msg.body_text}", datetime.now(UTC).date()))
            return True
    return False


async def alias_mail(session: AsyncSession, msg: EmailMessage, user_id: UUID) -> bool:
    """Mail about one of this person's send-as aliases (spec 49.5) is the alias's: a reply, a manual send or a bounce, handled as an
    outreach inbox's own would be. True when it was, so the mailbox sync leaves it alone."""
    from gtm.integrations.gmail import MailMessage
    from gtm.modules.outreach import alias_sync

    headers = {key.lower(): value for key, value in (msg.headers or {}).items()}
    headers.setdefault("from", msg.from_addr)
    headers.setdefault("to", ", ".join(msg.to_addrs))
    headers.setdefault("subject", msg.subject)
    headers.setdefault("message-id", msg.message_id)
    message = MailMessage(id=msg.gmail_id, thread_id=msg.thread_id or None, labels=list(msg.labels or []), headers=headers, text=msg.full_text or msg.body_text)
    return await alias_sync.from_main_mailbox(session, user_id, message, datetime.now(UTC).replace(tzinfo=None))
