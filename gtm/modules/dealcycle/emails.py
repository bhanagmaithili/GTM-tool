"""An email filed on a deal clears the deal-cycle item it completes, with the email kept as proof (P0, 4 Nov: the Anaqua case).

A rep who answers from Gmail shouldn't be reminded about it. On every email sent or received on a deal:

- Ours: a waiting draft to the same people (or on the same thread) is marked sent from Gmail. It names the email, and the rep can
  reopen it in one click. "A buyer is waiting on us", "gone quiet" and "nobody has started" are answered, unless they've written
  again since.
- Theirs: "gone quiet" and "nobody has started" are answered.
- Either side: an open commitment on the sender's side ("We said: send the security pack") is done when a yes/no AI read
  (``kept``) says the email does it. When the read can't run, it stays open. Only clearly mapped mail is read for it.

Each cleared reminder keeps the email (``resolved_by_activity_id``), and its bells are dismissed. The email shown as proof
follows mailboxes.privacy: mail not clearly an account's shows its subject only to the people on it. Nothing is sent. With
``apply=False`` it only says what it would clear: the tool for what was already open (gtm/tools/clear_done_by_email.py) uses that.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, cast, column, func, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import kept, tell
from gtm.modules.dealcycle.models import CommitmentRecord, DealDraftRecord, ReminderRecord
from gtm.modules.dealcycle.vocabulary import BEACON, DONE, EMAIL, ITEM_COMMITMENT, ITEM_DRAFT, ITEM_TAG, LADDER_TAGS, OPEN, OPEN_DRAFTS, PROSPECT, SENT_GMAIL
from gtm.modules.engagement import answer
from gtm.modules.engagement.rules import email_side
from gtm.modules.mailboxes import privacy
from gtm.platform.domains import addresses, is_bulk, is_ours

activities = table(
    "activities",
    column("id", UUID), column("deal_id", UUID), column("type", String), column("source", String), column("created_at", DateTime),
    column("created_by_id", UUID), column("contact_id", UUID), column("email_from", String), column("email_to", Text), column("email_cc", Text),
    column("email_bcc", Text), column("email_subject", String), column("content", Text), column("metadata", JSONB),
)  # fmt: skip
# A reply from them answers these; any email of ours answers every one.
_THEIRS_ANSWER = frozenset({LADDER_TAGS["gone_quiet"], LADDER_TAGS["not_started"]})
Check = Callable[..., Awaitable[bool | None]]
Read = Callable[..., Awaitable[bool | None]]


@dataclass(frozen=True)
class Proof:
    """The email that did it, as the deal's Emails tab opens it."""

    activity_id: uuid.UUID
    subject: str | None
    at: datetime


async def proofs(session: AsyncSession, ids: set[uuid.UUID], viewer_id: uuid.UUID | None) -> dict[uuid.UUID, Proof]:
    """Each email as ``viewer_id`` may see it (mailboxes.privacy): clearly mapped mail shows to everyone, the rest only to the
    people on it. To anyone else it's there with its date, and no subject. No viewer sees only the clearly mapped."""
    if not ids:
        return {}
    v, mapped = await privacy.viewer(session, viewer_id), await privacy.mapped_emails(session, ids)
    a = activities.c
    rows = await session.execute(select(a.id, a.type, a.email_subject, a.created_at, a.created_by_id, a.metadata, a.email_from, a.email_to, a.email_cc, a.email_bcc).where(a.id.in_(list(ids))))
    return {row.id: Proof(row.id, row.email_subject if privacy.sees_email(v, row._asdict(), mapped) else None, row.created_at) for row in rows}


@dataclass(frozen=True)
class Cleared:
    kind: str  # draft, commitment, answered
    item_id: str
    label: str


async def _resolve(session: AsyncSession, item_type: str, item_id: str, activity_id: uuid.UUID, reason: str, now: datetime, apply: bool) -> None:
    row = await session.scalar(select(ReminderRecord).where(ReminderRecord.item_type == item_type, ReminderRecord.item_id == item_id, ReminderRecord.resolved_at.is_(None)))
    if row is None or not apply:
        return
    row.resolved_at, row.resolved_by_activity_id, row.resolved_reason = now, activity_id, reason
    await tell.clear_bells(session, f"ladder:{row.id}:", now)


def _recipients(row: Any) -> set[str]:
    return {address.lower() for address in (*addresses(row.email_to), *addresses(row.email_cc), *addresses(row.email_bcc))}


async def _drafts(session: AsyncSession, row: Any, now: datetime, apply: bool) -> list[Cleared]:
    thread = (row.metadata or {}).get("gmail_thread_id") if isinstance(row.metadata, dict) else None
    sent_to = _recipients(row)
    found = (await session.scalars(select(DealDraftRecord).where(
        DealDraftRecord.deal_id == row.deal_id, DealDraftRecord.status.in_(OPEN_DRAFTS), DealDraftRecord.channel == EMAIL, DealDraftRecord.created_at <= row.created_at,
    ))).all()  # fmt: skip
    out = []
    for draft in found:
        if not ((thread and draft.thread_id == thread) or {address.lower() for address in draft.to_emails or []} & sent_to):
            continue
        out.append(Cleared("draft", str(draft.id), f"Draft waiting: {draft.subject or draft.prompt_key}"))
        if apply:
            draft.status, draft.cleared_by_activity_id, draft.updated_at = SENT_GMAIL, row.id, now
            await tell.clear_bells(session, f"pricing:{draft.id}", now)
        await _resolve(session, ITEM_DRAFT, str(draft.id), row.id, "draft", now, apply)
    return out


async def _commitments(session: AsyncSession, row: Any, side: str, now: datetime, check: Check, apply: bool) -> list[Cleared]:
    owner = BEACON if side == "rep" else PROSPECT
    found = (await session.scalars(select(CommitmentRecord).where(
        CommitmentRecord.deal_id == row.deal_id, CommitmentRecord.status == OPEN, CommitmentRecord.owner_side == owner, CommitmentRecord.created_at <= row.created_at,
    ))).all()  # fmt: skip
    out = []
    for commitment in found:
        if await check(session, commitment.text, f"Subject: {row.email_subject or ''}\n\n{row.content or ''}", user_id=row.created_by_id) is not True:
            continue  # not kept, or it couldn't be read: it stays open
        out.append(Cleared("commitment", str(commitment.id), f"{'We' if owner == BEACON else 'They'} said: {commitment.text}"))
        if apply:
            commitment.status, commitment.done_activity_id, commitment.updated_at = DONE, row.id, now
        await _resolve(session, ITEM_COMMITMENT, str(commitment.id), row.id, "commitment", now, apply)
    return out


async def _answered(session: AsyncSession, row: Any, side: str, now: datetime, apply: bool) -> list[Cleared]:
    reminder = await session.scalar(select(ReminderRecord).where(ReminderRecord.item_type == ITEM_TAG, ReminderRecord.item_id == str(row.deal_id), ReminderRecord.resolved_at.is_(None)))
    if reminder is None or (side == "client" and reminder.label not in _THEIRS_ANSWER):
        return []
    if side == "rep":
        # Not when they've written since: then it's waiting on us again.
        theirs = (await session.execute(select(activities.c.email_from).where(activities.c.deal_id == row.deal_id, activities.c.type == "email", activities.c.created_at > row.created_at))).scalars().all()
        if any(sender and not is_ours(sender) and not is_bulk(sender) for sender in theirs):
            return []
    await _resolve(session, ITEM_TAG, str(row.deal_id), row.id, "answered", now, apply)
    return [Cleared("answered", str(row.deal_id), reminder.label)]


async def _note_needs_answer(session: AsyncSession, row: Any, now: datetime, read: Read, *, reread: bool = False) -> None:
    """A client's email is read once for whether it needs an answer from us, and the answer kept on it (gtm.modules.engagement.answer).
    Not read again, and nothing is kept when it can't be read: the engagement rule then uses its plain-text reading."""
    if answer.stored(row.metadata) is not None and not reread:
        return
    needed = await read(session, row.email_subject, row.content)
    if needed is None:
        return
    await session.execute(update(activities).where(activities.c.id == row.id).values(metadata=func.coalesce(activities.c.metadata, cast({}, JSONB)).op("||")(cast(answer.record(needed, now), JSONB))))


async def on_email(session: AsyncSession, activity_id: uuid.UUID, now: datetime, *, check: Check = kept.check, apply: bool = True, read: Read = answer.read, reread: bool = False) -> list[Cleared]:
    """What this email completes on its deal, cleared (or, without ``apply``, only found). The caller commits."""
    row = (await session.execute(select(activities).where(activities.c.id == activity_id))).one_or_none()
    if row is None or row.deal_id is None or (row.type or "").lower() != "email":
        return []
    side = email_side(row)
    if side is None:
        return []
    out = await _drafts(session, row, now, apply) if side == "rep" else []
    # Mail not clearly an account's still maps (drafts, the answered tags), but no AI reads what it says (mailboxes.privacy).
    if row.id in await privacy.mapped_emails(session, [row.id]):
        out += await _commitments(session, row, side, now, check, apply)
        if side == "client" and apply:
            await _note_needs_answer(session, row, now, read, reread=reread)
    return out + await _answered(session, row, side, now, apply)
