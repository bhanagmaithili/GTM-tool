"""The history import itself (spec 48.3): who may import, the config Watchtower polls, and taking in a batch.

Only conversations with people already in the CRM are kept, matched on their LinkedIn address as 11.3 normalizes it. Anything
else is dropped on arrival: only how many is counted. A kept message is an activity on the person and so their account, as
context only: no task, draft, campaign change, cap count or intent signal. A received message that reads as an opt-out asks the
rep to confirm it; it never sets do not contact by itself. A test import keeps what it found apart, off everyone's activity.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import UUID, insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_history.models import HistoryKeyRecord, HistoryRunRecord, HistoryTestItemRecord
from gtm.modules.linkedin_history.schemas import HistoryBatch, HistoryBatchResult, HistoryConfig
from gtm.modules.linkedin_history.vocabulary import (
    BATCH_SIZE, DONE, MAX_CONVERSATIONS, MAX_MESSAGES_PER_THREAD, MAX_TEXT, MIN_CLIENT, OPEN, OPT_OUT, PAUSED, PAUSES, REQUESTED, RUNNING, SOURCE, STOPPED, SWITCH,
)  # fmt: skip
from gtm.modules.linkedin_send.models import LinkedInSendSettingsRecord
from gtm.modules.linkedin_send.versions import number_of, older_than
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.watchtower.matching import contacts_by_person, person_key
from gtm.platform import workspace

_activities = table(
    "activities",
    column("id", UUID), column("type", String), column("medium", String), column("source", String), column("content", Text),
    column("created_at"), column("created_by_id", UUID), column("contact_id", UUID), column("metadata", JSON),
)  # fmt: skip


class Refused(Exception):
    """An answer to Watchtower with a code it acts on (the contract's error table)."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


async def switched_on(session: AsyncSession) -> bool:
    row = await session.get(LinkedInSendSettingsRecord, 1)
    return bool((row.settings or {}).get(SWITCH)) if row is not None else False


async def set_switch(session: AsyncSession, actor_id: uuid.UUID, on: bool, now: datetime) -> None:
    row = await session.get(LinkedInSendSettingsRecord, 1) or LinkedInSendSettingsRecord(id=1, settings={})
    row.settings, row.updated_by_id, row.updated_at = {**(row.settings or {}), SWITCH: on}, actor_id, now
    session.add(row)
    await session.commit()


async def open_run(session: AsyncSession, user_id: uuid.UUID) -> HistoryRunRecord | None:
    return await session.scalar(select(HistoryRunRecord).where(HistoryRunRecord.user_id == user_id, HistoryRunRecord.status.in_(OPEN)).order_by(HistoryRunRecord.requested_at.desc()).limit(1))


async def for_them(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """Switched on, and a sales rep: the partnerships team doesn't import for now (Rakesh 4 Nov)."""
    return await switched_on(session) and not await workspace.on_partnerships_team(session, user_id)


async def config_for(session: AsyncSession, user_id: uuid.UUID) -> HistoryConfig:
    run = await open_run(session, user_id)
    done_at = await session.scalar(select(HistoryRunRecord.done_at).where(HistoryRunRecord.user_id == user_id, HistoryRunRecord.status == DONE, HistoryRunRecord.test.is_(False)).order_by(HistoryRunRecord.done_at.desc()).limit(1))
    return HistoryConfig(
        enabled=await for_them(session, user_id), run_id=run.id if run else None, requested_at=run.requested_at if run else None, done_at=done_at, test=bool(run and run.test),
        max_conversations=MAX_CONVERSATIONS, max_messages_per_thread=MAX_MESSAGES_PER_THREAD, batch_size=BATCH_SIZE,
    )  # fmt: skip


async def request(session: AsyncSession, user_id: uuid.UUID, by: uuid.UUID, now: datetime, *, test: bool = False) -> HistoryRunRecord:
    """A new import for this rep, or the one already open: asking twice doesn't start two."""
    if not await switched_on(session):
        raise Refused(403, "disabled", "LinkedIn history import is switched off in Settings > Watchtower.")
    if await workspace.on_partnerships_team(session, user_id):
        raise Refused(403, "disabled", "LinkedIn history import is for sales reps for now.")
    run = await open_run(session, user_id)
    if run is None:
        run = HistoryRunRecord(id=uuid.uuid4(), user_id=user_id, requested_by_id=by, requested_at=now, test=test, status=REQUESTED)
        session.add(run)
    await session.commit()
    return run


def _normal_thread(url: str) -> str:
    return url.strip().lower().split("?")[0].rstrip("/")


def _normal_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def message_key(thread_url: str, direction: str, text: str, nth: int) -> str:
    """The rep's copy of one message: its thread, its direction, its words and which time those words came up there. The date is an
    estimate from LinkedIn's day label, which drifts between reads, so it isn't part of it."""
    words = hashlib.sha256(_normal_text(text).encode()).hexdigest()
    return hashlib.sha256(f"{_normal_thread(thread_url)}|{direction}|{words}|{nth}".encode()).hexdigest()


def _check_limits(body: HistoryBatch) -> None:
    too_big = (
        len(body.conversations) > BATCH_SIZE
        or any(len(conversation.messages) > MAX_MESSAGES_PER_THREAD for conversation in body.conversations)
        or any(len(message.text) > MAX_TEXT for conversation in body.conversations for message in conversation.messages)
    )
    if too_big:
        raise Refused(413, "too_large", f"At most {BATCH_SIZE} conversations, {MAX_MESSAGES_PER_THREAD} messages each and {MAX_TEXT} characters a message.")


async def take_in(session: AsyncSession, user_id: uuid.UUID, body: HistoryBatch, client: str | None, now: datetime) -> HistoryBatchResult:
    if number_of(client) is None or older_than(client, MIN_CLIENT):
        raise Refused(426, "client_too_old", f"History import needs Watchtower {MIN_CLIENT} or newer.")
    if not await for_them(session, user_id):
        raise Refused(403, "disabled", "LinkedIn history import is switched off in Settings > Watchtower.")
    run = await open_run(session, user_id)
    if run is None:
        raise Refused(409, "no_request", "There's no import to run: it starts only when someone asks for one.")
    if run.id != body.run_id:
        raise Refused(409, "run_mismatch", "That isn't the import that's open for you.")
    if body.test != run.test:
        raise Refused(409, "test_mismatch", "This import's test setting doesn't match the request.")
    _check_limits(body)
    result = HistoryBatchResult(run_id=run.id, batch=body.batch.n, matched=0, imported=0, skipped_unmatched=0, skipped_duplicate=0, flagged_opt_out=0, done=False)
    people = await contacts_by_person(session, {key for conversation in body.conversations if (key := person_key(conversation.person_url))})
    for conversation in body.conversations:
        hit = people.get(person_key(conversation.person_url) or "")
        if hit is None:
            result.skipped_unmatched += 1  # Nothing about them is kept.
            continue
        result.matched += 1
        seen: dict[tuple[str, str], int] = {}
        for message in conversation.messages:
            text = message.text.strip()
            if not text:
                continue
            words = (message.direction, _normal_text(text))
            seen[words] = seen.get(words, 0) + 1
            key = message_key(conversation.thread_url, message.direction, text, seen[words])
            sent_at = min(message.sent_at.replace(tzinfo=None), now)
            flags = message.direction == "received" and bool(OPT_OUT.search(text))
            fresh = await session.execute(
                insert(HistoryKeyRecord).values(user_id=user_id, key=key, test=run.test, created_at=now).on_conflict_do_nothing().returning(HistoryKeyRecord.key)
            )
            if fresh.first() is None:
                result.skipped_duplicate += 1
                continue
            result.imported += 1
            if run.test:
                session.add(HistoryTestItemRecord(run_id=run.id, user_id=user_id, contact_id=hit.id, person_name=conversation.person_name, direction=message.direction, sent_at=sent_at, text=text, would_flag=flags))
                continue
            await _keep(session, user_id, hit.id, conversation, message, text, sent_at, run.id, key)
            if flags and await _flag(session, hit.id, text, now):
                result.flagged_opt_out += 1
    _record(run, body, result, client, now)
    await session.commit()
    return result


async def _keep(session: AsyncSession, user_id: uuid.UUID, contact_id: uuid.UUID, conversation: Any, message: Any, text: str, sent_at: datetime, run_id: uuid.UUID, key: str) -> None:
    activity_id = uuid.uuid4()
    metadata = {
        "event_type": "linkedin_message", "direction": message.direction, "thread_url": conversation.thread_url, "sent_label": message.sent_label,
        "run_id": str(run_id), "rep_user_id": str(user_id), "via": "watchtower_history",
    }  # fmt: skip
    await session.execute(_activities.insert().values(id=activity_id, type="linkedin", medium="linkedin", source=SOURCE, content=text, created_at=sent_at, created_by_id=user_id, contact_id=contact_id, metadata=metadata))
    await session.execute(HistoryKeyRecord.__table__.update().where(HistoryKeyRecord.user_id == user_id, HistoryKeyRecord.key == key, HistoryKeyRecord.test.is_(False)).values(activity_id=activity_id))


async def _flag(session: AsyncSession, contact_id: uuid.UUID, text: str, now: datetime) -> bool:
    """For the rep to confirm. Someone already marked do not contact, or already flagged, isn't flagged again."""
    contact = await session.get(ProspectRecord, contact_id)
    if contact is None or contact.do_not_contact or contact.optout_review_at is not None:
        return False
    contact.optout_review_at, contact.optout_review_text = now, text[:1000]
    return True


def _record(run: HistoryRunRecord, body: HistoryBatch, result: HistoryBatchResult, client: str | None, now: datetime) -> None:
    run.batches_in = max(run.batches_in, body.batch.n)
    run.batches_total = body.batch.of
    run.conversations += len(body.conversations)
    run.matched += result.matched
    run.unmatched += result.skipped_unmatched
    run.imported += result.imported
    run.duplicates += result.skipped_duplicate
    run.flagged += result.flagged_opt_out
    run.client, run.last_at = (client or "")[:100] or run.client, now
    if body.stopped is not None:
        run.status = PAUSED if body.stopped.reason in PAUSES else STOPPED
        run.stop_reason, run.stop_detail = body.stopped.reason, body.stopped.detail
    elif body.batch.n >= body.batch.of:
        run.status, run.done_at, run.stop_reason, run.stop_detail = DONE, now, None, None
        result.done = True
    else:
        run.status = RUNNING
