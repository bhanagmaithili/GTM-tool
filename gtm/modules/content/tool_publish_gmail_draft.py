"""Publish to a tool, the Gmail draft (B21-2: analysts and press): the final approval of a pitch makes a draft in its author's own mailbox, and the author sends it from Gmail.

The CRM never sends this mail: there is no send call here and no button for it. It learns "sent" when the draft is gone and the thread holds a sent message, and "replied" by reading that
thread for 30 days after. A draft is never made for an address the CRM knows must not be contacted. The mailbox's token is used for the Gmail calls only: it is never put in a note, in the
row's details, or in a log.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import gmail_drafts
from gtm.integrations.gmail import GmailClient, GmailError, build_raw, gmail_client
from gtm.modules.content import image_push
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish import Adapter, Call, NotConnected, Outcome, ToolSaysNo
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.modules.outreach import main_mailbox
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.rules import contact_stop
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import is_test_lead

SLOT = "marketing.mail_draft"
WATCH_DAYS = 30  # how long after it was sent the thread is read for an answer
NO_MAILBOX = "Its author has no mailbox connected to the CRM."
NO_DRAFT_PERMISSION = gmail_drafts.NEEDS_DRAFT_PERMISSION
RECONNECT = "Its author's mailbox has to be connected to the CRM again."
NEEDS_TO = "Say who it goes to first (one email address)."
DELETED = "The draft was deleted in Gmail. Try again makes a new one."
_ADDRESS = re.compile(r"^[^@\s,;<>\"()]+@[^@\s,;<>\"()]+\.[^@\s,;<>\"().]+$")
_NO_MORE = {"do_not_contact": "has asked not to be contacted", "unsubscribed": "has opted out of email"}  # the stops of sequences.rules.contact_stop that hold for any mail, not only a campaign


@dataclass(frozen=True)
class Mailbox:
    """The author's mailbox for one call. The token stays out of anything printed."""

    gmail: Any
    token: str = field(repr=False)
    sender: str
    name: str | None = None


def gmail() -> GmailClient:
    """The Gmail client. Tests put a fake here."""
    return gmail_client()


async def connect(session: AsyncSession, piece: Piece, settings: dict[str, Any], now: datetime) -> Mailbox:
    """The sender is the piece's author, through the first mailbox they connected."""
    mailbox = await main_mailbox.of(session, piece.author_id) if piece.author_id else None
    if mailbox is None or not mailbox.email:
        raise NotConnected(NO_MAILBOX)
    if not mailbox.healthy:
        raise NotConnected(RECONNECT)
    if not gmail_drafts.can_draft(mailbox.scopes):
        raise NotConnected(NO_DRAFT_PERMISSION)
    client = gmail()
    try:
        token = await main_mailbox.access_token(session, client, piece.author_id, now, mailbox.id)
    except GmailError:
        raise NotConnected(RECONNECT) from None
    author = await session.get(UserRecord, piece.author_id)
    return Mailbox(gmail=client, token=token, sender=mailbox.email, name=(author.name or "").strip() or None if author else None)


def _to(row: Row) -> str:
    given = str((row.details or {}).get("to") or "").strip()
    if not _ADDRESS.match(given):
        raise ToolSaysNo(NEEDS_TO)
    return given

_MARKED_TEST = re.compile(r"^marketing\+zztest-[a-z0-9._-]+@beacon\.li$")  # the same narrow shape intake/test_identity.py accepts


async def must_not_contact(session: AsyncSession, address: str) -> str | None:
    """Why this address gets no mail, by the same rule campaigns stop on (contact_stop): marked do not contact, DND, or opted out of email. None when it may be written to."""
    if _MARKED_TEST.match(address.strip().lower()):
        return f"No draft was made: {address} is a test lead."  # the marked test address needs no prospect row to be refused
    people = (await session.scalars(select(ProspectRecord).where(func.lower(ProspectRecord.email) == address.lower()))).all()
    for person in people:
        if is_test_lead(person):
            return f"No draft was made: {address} is a test lead."
        if (why := _NO_MORE.get(contact_stop(person) or "")) is not None:
            return f"No draft was made: {address} {why}."
    return None


async def start(call: Call, piece: Piece, row: Row) -> Outcome | None:
    """On approval: one draft in the author's mailbox. Nothing is sent."""
    to = _to(row)
    if (refused := await must_not_contact(call.session, to)) is not None:
        raise ToolSaysNo(refused)
    if row.external_id:
        return Outcome(state="staged")  # its draft is already there: never a second one
    box: Mailbox = call.client
    subject = str((row.details or {}).get("subject") or "").strip() or piece.title
    raw = build_raw(from_email=box.sender, from_name=box.name, to=to, subject=subject, body=await image_push.words_for(call.session, piece.id, piece.body or ""))
    made = await gmail_drafts.create_draft(box.gmail, box.token, raw)
    return Outcome(state="staged", external_id=made["id"], details={"thread_id": made.get("thread_id"), "message_id": made.get("message_id"), "from": box.sender, "to": to})


def _when(message: dict[str, Any], fallback: datetime) -> datetime:
    """Gmail's internalDate (milliseconds) as naive UTC."""
    try:
        return datetime.fromtimestamp(int(message.get("internalDate")) / 1000, tz=timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError, OSError):
        return fallback


def _address(value: Any) -> str:
    return parseaddr(str(value or ""))[1].strip().lower()


def _labels(message: dict[str, Any]) -> set[str]:
    return set(message.get("labelIds") or [])


async def check(call: Call, piece: Piece, row: Row) -> Outcome | None:
    """Read-only. Staged: was the draft sent (or deleted)? Live and still watched: has anyone answered?"""
    box: Mailbox = call.client
    details = row.details or {}
    thread_id = details.get("thread_id")
    if row.state == "staged":
        if row.external_id and await gmail_drafts.draft_exists(box.gmail, box.token, row.external_id):
            return None
        messages = await gmail_drafts.thread_messages(box.gmail, box.token, thread_id) if thread_id else []
        sent = next((m for m in messages if "SENT" in _labels(m)), None)
        if sent is None:
            row.external_id = None  # so Try again makes a new draft
            return Outcome(state="failed", note=DELETED)
        to = _address(sent.get("to")) or details.get("to") or "its recipient"  # as it went: the author may have changed who it is to in Gmail
        return Outcome(state="live", at=_when(sent, call.now), note=f"Sent to {to}", details={"watch_until": (call.now + timedelta(days=WATCH_DAYS)).isoformat(), "sent_message_id": sent.get("id")})
    if row.state != "live" or not thread_id or details.get("replied_at") or not details.get("watch_until"):
        return None
    own = {box.sender.lower(), str(details.get("from") or "").lower()}
    for message in await gmail_drafts.thread_messages(box.gmail, box.token, thread_id):
        if not _labels(message) & {"SENT", "DRAFT"} and _address(message.get("from")) not in own:
            return Outcome(details={"replied_at": _when(message, call.now).isoformat(), "watch_until": None})
    return None


ADAPTER = Adapter(
    slot=SLOT, label="Gmail draft", kinds=("pitch",), first_state="staged", connect=connect, check=check, start=start, actions=(), why_not=None, setting_names=(),
    detail_names=("to", "subject"), words={"staged": "Draft in Gmail", "live": "Sent", "failed": "No draft"},
)  # fmt: skip
