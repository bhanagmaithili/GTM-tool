"""Capturing emailed replies to an approval request as notes (OFF, and a note is all a reply ever is).

Two switches must both be on: ``approval_email_enabled`` (nothing is emailed without it, so there is nothing to reply to) and
``approval_email_reply_capture_enabled``. With either off, ``capture_replies`` returns before it touches the reader or the database.

A reply is matched to its request ONLY by the exact token ``[Approval #xxxxxxxx]`` the approval email carries (its subject and footer), never by
a similar subject. It counts only when its sender's address belongs to an ACTIVE teammate who is an approver in the request's order, the person
who asked, or someone copied on approval emails. Anyone else is counted and logged, nothing more. What is kept is the new text only (see
``approval_reply_text``), once per mail message, as one history line "Note by email from NAME". It NEVER approves, rejects or changes a request:
approving is a button on the request page. ``judge`` is the one decision, shared by the tick (``capture_replies``) and the admin's test (no writes).

The mailbox is behind ``ReplyReader``: gtm.modules.events.approval_reply_reader reads the Report Sender mailbox through the existing Gmail client.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parseaddr
from typing import Any, Protocol

from sqlalchemy import String, cast, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import MailMessage
from gtm.modules.events import approval_activity, approval_email, config
from gtm.modules.events.approval_reply_text import DECISION_HINT as DECISION_HINT_TEXT, clean_reply, looks_like_decision, token_in
from gtm.modules.events.models import EventApprovalActivityRecord, EventApprovalRecord
from gtm.platform.identity import UserRecord

DECISION_HINT = DECISION_HINT_TEXT
logger = logging.getLogger(__name__)
KIND = "email_reply"
_SKIPPED_LABELS = frozenset({"DRAFT", "SPAM", "TRASH", "SENT"})
_AUTO_HEADERS = ("x-autoreply", "x-autorespond", "x-auto-response-suppress")


class ReplyReader(Protocol):
    """Whatever can hand over the recent mail of the mailbox approval emails are sent from. Read only."""

    async def recent(self) -> list[MailMessage]: ...


@dataclass
class Judgment:
    """What would happen to one reply, and why. ``outcome`` is "captured" or the reason it is ignored."""

    outcome: str
    detail: str
    approval: EventApprovalRecord | None = None
    user: UserRecord | None = None
    text: str = ""
    decision_like: bool = False


@dataclass
class CaptureResult:
    switch_on: bool = False
    read: int = 0
    captured: int = 0
    ignored: Counter = field(default_factory=Counter)

    def as_dict(self) -> dict[str, Any]:
        return {"switch_on": self.switch_on, "read": self.read, "captured": self.captured, "ignored": dict(self.ignored)}


def switch_on(settings: dict[str, Any]) -> bool:
    """Reply capture works only while approval emails are on too."""
    return bool(settings.get("approval_email_enabled") and settings.get("approval_email_reply_capture_enabled"))


def _address(value: str) -> str:
    return parseaddr(value or "")[1].strip().lower()


def _automatic(message: MailMessage) -> bool:
    auto = message.header("auto-submitted").strip().lower()
    return bool((auto and auto != "no") or any(message.header(name) for name in _AUTO_HEADERS))


async def _approval_for(session: AsyncSession, short: str) -> EventApprovalRecord | None:
    """The one request whose id starts with the token's eight characters; two matching (never expected) is no match."""
    rows = (await session.scalars(select(EventApprovalRecord).where(cast(EventApprovalRecord.id, String).like(f"{short}%")).limit(2))).all()
    return rows[0] if len(rows) == 1 else None


async def _may_reply(session: AsyncSession, row: EventApprovalRecord, settings: dict[str, Any]) -> dict[str, UserRecord]:
    """address -> teammate, for the approvers in the request's order, whoever asked and whoever is copied. Active teammates only."""
    to, cc = await approval_email._people(session, row, settings.get("approval_email_cc") or [], None)
    people = {*to, *cc}
    asker = await session.get(UserRecord, row.requested_by_id) if row.requested_by_id else None
    if asker is not None and asker.is_active:
        people.add(asker)
    return {(u.email or "").strip().lower(): u for u in people if u.email}


async def judge(session: AsyncSession, *, subject: str, text: str, sender: str, settings: dict[str, Any]) -> Judgment:
    """Match, check who sent it, and clean it. No writes, no mailbox."""
    short = token_in(subject, text)
    if short is None:
        return Judgment("no_token", "The subject and footer carry no [Approval #...] token, so it isn't matched to a request.")
    row = await _approval_for(session, short)
    if row is None:
        return Judgment("no_request", f"No single request has the reference {short}.")
    user = (await _may_reply(session, row, settings)).get(_address(sender))
    if user is None:
        return Judgment("not_allowed", "The sender isn't an active teammate who is an approver on this request, the person who asked, or copied on approval emails.", approval=row)
    cleaned = clean_reply(text)
    if not cleaned:
        return Judgment("empty", "Nothing new is left after quoted text and the signature are removed.", approval=row, user=user)
    like = looks_like_decision(cleaned)
    return Judgment("captured", "Added to the request as a note." + (" It reads like a decision; it is still only a note." if like else ""), approval=row, user=user, text=cleaned, decision_like=like)


async def _already(session: AsyncSession, message_id: str) -> bool:
    return (await session.scalar(select(func.count()).select_from(EventApprovalActivityRecord).where(EventApprovalActivityRecord.kind == KIND, EventApprovalActivityRecord.ref["message_id"].astext == message_id))) > 0


async def capture_replies(session: AsyncSession, mailbox_reader: ReplyReader, now: datetime) -> CaptureResult:
    """One pass over the mailbox's recent mail. Idempotent: a message already captured adds nothing. The caller owns the transaction; this commits each line."""
    settings = await config.get(session)
    result = CaptureResult(switch_on=switch_on(settings))
    if not result.switch_on:
        return result
    for message in await mailbox_reader.recent():
        result.read += 1
        if set(message.labels) & _SKIPPED_LABELS:
            result.ignored["not_inbound"] += 1
            continue
        if _automatic(message):
            result.ignored["automatic"] += 1
            continue
        found = await judge(session, subject=message.header("subject"), text=message.text, sender=message.header("from"), settings=settings)
        if found.outcome != "captured" or found.approval is None or found.user is None:
            result.ignored[found.outcome] += 1
            continue
        if await _already(session, message.id):
            result.ignored["already_captured"] += 1
            continue
        try:
            async with session.begin_nested():
                await approval_activity.record(session, found.approval, KIND, found.text, found.user.id, now, {"message_id": message.id, **({"thread_id": message.thread_id} if message.thread_id else {})})
        except IntegrityError:
            result.ignored["already_captured"] += 1
            continue
        await session.commit()
        result.captured += 1
    logger.info("event approval replies: read %s, captured %s, ignored %s", result.read, result.captured, dict(result.ignored))
    return result
