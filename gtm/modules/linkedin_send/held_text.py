"""Text held for the rep's answer (R20 delta, Rakesh 14 Nov 2026).

A conversation matched only by name is not stored (replies_in.py). When the read also left an open "Is this them?" question for that address, what the other person wrote in it is HELD
so the rep can tell who it is: one row per message in linkedin_held_message, tied to the question, visible only on that rep's own card as "What they wrote".

* Held: received messages only, at most 10 per question, deduped by a hash of day and text, text up to 4000. Not held: anything the rep sent, a group chat, or a conversation with no open question.
* Yes: the rows become the confirmed prospect's `reply_received` activities (dated by their labels, deduped with later reads), the usual consequences run once for the newest, and the rows go.
* No, or the question ending in any other way (superseded, the prospect or rep gone): the rows are deleted. The foreign key cascades, and ``discard`` does it at once on an answer.
* Expiry: 14 days after the last message held, never more than 21 days after the question was opened. ``sweep`` (every tick) deletes expired rows and clears what a read showed on a question that
  is still open after 21 days, so an unanswered question keeps nothing for good.
* While held the text is in no activity, timeline, intake log, notification or reply agent run; the intake log and logger never see it.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import labels, names, replies_in
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.linkedin_send.models_match import LinkedInHeldMessageRecord as _H, LinkedInSuggestionRecord as _S
from gtm.modules.linkedin_send.read_schemas import MonitorConversation
from gtm.modules.prospects.models import ProspectRecord

MAX_HELD = 10  # per question
HOLD_DAYS = 14  # after the last message held
CAP_DAYS = 21  # after the question was opened


def _hash(rep_id: uuid.UUID, suggestion_id: uuid.UUID, label: str | None, words: str) -> str:
    return hashlib.sha256("|".join((str(rep_id), str(suggestion_id), " ".join((label or "").lower().split()), " ".join(words.split()))).encode()).hexdigest()


async def hold(session: AsyncSession, rep_id: uuid.UUID, address_key: str | None, conversation: MonitorConversation, now: datetime) -> int:
    """Hold what the other person wrote in this read for each of the rep's open questions about this address. Returns how many rows were added (a count: never the text)."""
    if not address_key or names.looks_like_group(conversation.person_name):
        return 0
    received = replies_in.received_of(conversation)
    if not received:
        return 0
    questions = (await session.execute(select(_S.id, _S.first_seen_at).where(_S.rep_user_id == rep_id, _S.address_key == address_key[:500], _S.status == "pending"))).all()
    added = 0
    for suggestion_id, opened in questions:
        expires = min(now + timedelta(days=HOLD_DAYS), opened + timedelta(days=CAP_DAYS))
        if expires <= now:
            continue  # open for more than 21 days: nothing more is held
        room = MAX_HELD - await session.scalar(select(func.count()).select_from(_H).where(_H.suggestion_id == suggestion_id))
        new = 0
        for label, words in received:
            if room <= 0:
                break
            stored = await session.execute(
                insert(_H).values(id=uuid.uuid4(), suggestion_id=suggestion_id, rep_user_id=rep_id, label=(label or "")[:60], text=replies_in.clip(words), text_hash=_hash(rep_id, suggestion_id, label, words), created_at=now, expires_at=expires)
                .on_conflict_do_nothing(index_elements=["suggestion_id", "text_hash"]).returning(_H.id)
            )  # fmt: skip
            if stored.first() is not None:
                room, new = room - 1, new + 1
        if new:
            await session.execute(update(_H).where(_H.suggestion_id == suggestion_id).values(expires_at=expires))
        added += new
    return added


async def held_for(session: AsyncSession, suggestion_ids: list[uuid.UUID], now: datetime) -> dict[uuid.UUID, list[tuple[str, str]]]:
    """(label, text) of the held lines of each question, oldest first. Only what has not expired."""
    if not suggestion_ids:
        return {}
    found: dict[uuid.UUID, list[tuple[str, str]]] = {}
    for suggestion_id, label, words in (await session.execute(select(_H.suggestion_id, _H.label, _H.text).where(_H.suggestion_id.in_(suggestion_ids), _H.expires_at > now).order_by(_H.created_at, _H.id))).all():
        found.setdefault(suggestion_id, []).append((label, words))
    return found


async def discard(session: AsyncSession, rep_id: uuid.UUID, address_key: str, suggestion_id: uuid.UUID | None = None) -> None:
    """Delete the held rows of this rep's questions about an address (all of them: once the rep has answered one, the conversation is settled), and of ``suggestion_id`` in any case."""
    ids = select(_S.id).where(_S.rep_user_id == rep_id, _S.address_key == address_key[:500])
    await session.execute(delete(_H).where(_H.rep_user_id == rep_id, _H.suggestion_id.in_(ids)))
    if suggestion_id is not None:
        await session.execute(delete(_H).where(_H.suggestion_id == suggestion_id))


async def release(session: AsyncSession, rep_id: uuid.UUID, suggestion: _S, now: datetime) -> int:
    """Yes: the held lines of this question become the prospect's replies, then every held row of the address is deleted. Returns how many replies were recorded."""
    from gtm.modules.linkedin_send import conversation as conversation_messages  # conversation imports replies_in, which this module imports

    rows = (await session.execute(select(_H.label, _H.text, _H.created_at).where(_H.suggestion_id == suggestion.id).order_by(_H.created_at, _H.id))).all()
    contact = await session.get(ProspectRecord, suggestion.contact_id)
    rep = await session.get(LinkedInSendRepRecord, rep_id)
    recorded = 0
    if rows and contact is not None and rep is not None:
        received: list[tuple[str | None, str]] = []
        for label, words, held_at in rows:
            day: date | None = labels.day_of(label, held_at)  # the label counted from the read that held it
            if day is not None:
                received.append((f"{day:%b} {day.day}, {day.year}", words))
        recorded = await replies_in.record(session, rep, contact, received, now, now, lambda: conversation_messages._may_act(session, contact))
    await discard(session, rep_id, suggestion.address_key, suggestion.id)
    return recorded


async def sweep(session: AsyncSession, now: datetime) -> int:
    """Expired rows go; a question still open after 21 days keeps nothing a read showed. Returns how many rows were deleted."""
    gone = await session.execute(delete(_H).where(_H.expires_at <= now))
    await session.execute(
        update(_S).where(_S.status == "pending", _S.first_seen_at < now - timedelta(days=CAP_DAYS), (_S.read_name.is_not(None)) | (_S.read_headline.is_not(None)) | (_S.read_company.is_not(None)))
        .values(read_name=None, read_headline=None, read_company=None)
    )  # fmt: skip
    return gone.rowcount or 0
