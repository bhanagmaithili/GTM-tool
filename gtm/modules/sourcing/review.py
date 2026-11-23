"""What a reviewer decides about a researched account: approve, ignore or comment, one at a time or in bulk.

Every decision is saved at once and queued for Studio, so a reviewer never waits on it (``loop`` delivers it). A spoken
comment reaches Studio once it's transcribed, because Studio reads the words.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import motion as account_motion
from gtm.modules.intent.models import IntentScoreRecord
from gtm.modules.sourcing import import_accounts, settings as sourcing_settings
from gtm.modules.sourcing.known import add_months
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing.models import CommentAudioRecord, GateAnswerRecord, ReviewCommentRecord, SourcingAccountRecord
from gtm.modules.sourcing.vocabulary import AGENCY_REVIEW, OPEN_STATUSES, RETURNS_TO
from gtm.platform.errors import Forbidden, NotFound, Unprocessable

_a = SourcingAccountRecord
# A transcription still pending after this has lost its worker, and says so rather than spinning forever.
_TRANSCRIPT_STALE_MINUTES = 30


@dataclass
class Outcome:
    changed: int = 0
    skipped: list[dict[str, str]] = field(default_factory=list)


async def locked_rows(session: AsyncSession, allowed: set[str], ids: list[uuid.UUID]) -> list[SourcingAccountRecord]:
    """The rows, locked, once the person is known to be allowed every one. It's all or nothing, so a bulk action can't half-apply."""
    rows = list((await session.scalars(select(_a).where(_a.id.in_(ids)).order_by(_a.id).with_for_update())).all())
    if not rows:
        raise NotFound("Those sourced accounts don't exist.")
    if any(row.section not in allowed for row in rows):
        raise Forbidden("This sourcing section isn't part of your role.")
    return rows


def _why_not(row: SourcingAccountRecord) -> str | None:
    if row.is_test:
        return "Test runs aren't reviewed"
    if row.status not in OPEN_STATUSES:
        return f"Already {row.status.replace('_', ' ')}"
    return None


def _mark_reviewed(row: SourcingAccountRecord, actor_id: uuid.UUID, now: datetime) -> None:
    row.reviewed_by_id, row.reviewed_at, row.updated_at = actor_id, now, now


def note_on(session: AsyncSession, row: SourcingAccountRecord, actor_id: uuid.UUID, text: str, purpose: str, now: datetime) -> None:
    session.add(ReviewCommentRecord(sourcing_account_id=row.id, author_id=actor_id, type="text", purpose=purpose, text=text, transcript_status="none", round=row.review_round, created_at=now))


async def _checked_score(session: AsyncSession, domain: str) -> int | None:
    return await session.scalar(select(IntentScoreRecord.score).where(IntentScoreRecord.domain == domain, IntentScoreRecord.score.is_not(None)).order_by(IntentScoreRecord.created_at.desc()).limit(1))


async def carry_and_fill_motion(session: AsyncSession, row: SourcingAccountRecord, actor_id: uuid.UUID, now: datetime) -> None:
    """The row's motion becomes the account's unless a person set one; an account still without a motion then gets the respective one."""
    unset = import_accounts.motion_unset(row)  # an imported row sits under its queue tab: that is not a decision, so the fill rule picks the motion
    if not unset:
        await account_motion.carry_from_sourcing(session, row, actor_id, now)
    await _fill_motion(session, row, actor_id, now, offered=None if unset else row.motion)


async def _fill_motion(session: AsyncSession, row: SourcingAccountRecord, actor_id: uuid.UUID, now: datetime, offered: str | None) -> None:
    """A Sales account still without a motion after approval gets the respective one, else a note says why not (never over an existing motion; Partnerships rows are not touched)."""
    if row.section != "sales" or row.is_test or not row.company_id:
        return
    company = await session.get(AccountRecord, row.company_id)
    if company is None:
        return
    _, note = await account_motion.fill_if_empty(session, company, offered=offered, by=actor_id, why="market research", now=now)
    if note:
        note_on(session, row, actor_id, note, "note", now)


async def approve(session: AsyncSession, actor_id: uuid.UUID, allowed: set[str], ids: list[uuid.UUID], now: datetime) -> Outcome:
    outcome = Outcome()
    for row in await locked_rows(session, allowed, ids):
        agency = row.status == AGENCY_REVIEW and not row.is_test
        reason = None if agency else _why_not(row)
        if reason:
            outcome.skipped.append({"company": row.company_name, "reason": reason})
            continue
        if agency:
            # It came here on its intent check, so that's the score it ranks by in the backlog, not the one company research wrote over it.
            score = await _checked_score(session, row.domain)
            row.intent = row.intent if score is None else score
        row.status, row.backlog_at = "approved", now
        _mark_reviewed(row, actor_id, now)
        outcome.changed += 1
        if row.channel == "event":  # an event's company with no account yet: the approval makes it (events/accounts_new_companies.py)
            from gtm.modules.events import accounts_new_companies as event_rows

            await event_rows.link_on_approval(session, row, now)
        elif row.channel == import_accounts.CHANNEL:  # an imported company with no account yet: same flow, the approval makes it (sourcing/import_accounts.py)
            await import_accounts.link_on_approval(session, row, now)
        await carry_and_fill_motion(session, row, actor_id, now)  # the row's motion becomes the account's, unless a person set one; else the respective one
        if row.company_id:
            # A returning account the qualifier said Needs review: Annie's approval qualifies it (sourcing/returning.py).
            from gtm.modules.sourcing import returning

            await returning.annie_approved(session, [row.company_id], actor_id, now)
    await session.commit()
    return outcome


async def review_after_for(session: AsyncSession, reason: str, chosen: date | None, today: date) -> date | None:
    """Not a fit waits the workspace's window. Review later waits the chosen date, or that window. Duplicate and Other don't come back on their own."""
    windows = sourcing_settings.windows_of(await sourcing_settings.load(session))
    if reason == "not_a_fit":
        return add_months(today, windows["not_a_fit"])
    if reason == "review_later":
        if chosen is not None and chosen <= today:
            raise Unprocessable("The review date has to be in the future.")
        return chosen or add_months(today, windows["review_later"])
    return None


async def ignore(
    session: AsyncSession, actor_id: uuid.UUID, allowed: set[str], ids: list[uuid.UUID], reason: str, chosen: date | None, note: str | None, now: datetime,
) -> Outcome:  # fmt: skip
    review_after = await review_after_for(session, reason, chosen, now.date())
    outcome = Outcome()
    for row in await locked_rows(session, allowed, ids):
        why_not = _why_not(row)
        if why_not:
            outcome.skipped.append({"company": row.company_name, "reason": why_not})
            continue
        row.status, row.ignore_reason, row.review_after = "ignored", reason, review_after
        _mark_reviewed(row, actor_id, now)
        if note and note.strip():
            note_on(session, row, actor_id, note.strip(), "note", now)
        outcome.changed += 1
    await session.commit()
    return outcome


async def settle_duplicate(session: AsyncSession, actor_id: uuid.UUID, allowed: set[str], row_id: uuid.UUID, merge: bool, now: datetime) -> Outcome:
    """Someone looked. It's the same company: the row closes on the account already there. It isn't: the flag goes, and the row carries on."""
    outcome = Outcome()
    for row in await locked_rows(session, allowed, [row_id]):
        if merge and row.duplicate_of_id is None:
            outcome.skipped.append({"company": row.company_name, "reason": "There's no account in the CRM to merge it into."})
            continue
        if merge:
            row.company_id, row.status, row.ignore_reason, row.review_after = row.duplicate_of_id, "ignored", "duplicate", None
            _mark_reviewed(row, actor_id, now)
        row.possible_duplicate = False if not merge else row.possible_duplicate
        outcome.changed += 1
    await session.commit()
    return outcome


async def comment(session: AsyncSession, actor_id: uuid.UUID, allowed: set[str], ids: list[uuid.UUID], text: str, now: datetime) -> Outcome:
    said = text.strip()
    if not said:
        raise Unprocessable("Write what should change.")
    outcome = Outcome()
    for row in await locked_rows(session, allowed, ids):
        # An Agency account has only its intent check to go on, so it can ask for research, and comes back to the same decision.
        waiting = row.status == AGENCY_REVIEW and not row.is_test
        reason = None if waiting else _why_not(row)
        if reason:
            outcome.skipped.append({"company": row.company_name, "reason": reason})
            continue
        if waiting:
            row.routing_notes = [*(row.routing_notes or []), {RETURNS_TO: AGENCY_REVIEW, "at": now.isoformat()}]
        row.status = "rework_requested"
        _mark_reviewed(row, actor_id, now)
        note_on(session, row, actor_id, said, "comment", now)
        outcome.changed += 1
    await session.commit()
    return outcome


async def add_voice(
    session: AsyncSession, actor_id: uuid.UUID, allowed: set[str], ids: list[uuid.UUID], data: bytes, content_type: str, purpose: str, now: datetime,
) -> tuple[uuid.UUID | None, Outcome]:  # fmt: skip
    """Keep the recording and start one comment per account. The caller queues its transcription; there's no audio id when nothing could take it."""
    outcome = Outcome()
    rows = await locked_rows(session, allowed, ids)
    accepted = []
    for row in rows:
        reason = _why_not(row) if purpose == "comment" else None
        if reason:
            outcome.skipped.append({"company": row.company_name, "reason": reason})
        else:
            accepted.append(row)
    if not accepted:
        await session.commit()
        return None, outcome
    audio = CommentAudioRecord(content_type=content_type or "audio/webm", size_bytes=len(data), data=data, uploaded_by_id=actor_id, created_at=now)
    session.add(audio)
    await session.flush()
    for row in accepted:
        session.add(ReviewCommentRecord(sourcing_account_id=row.id, author_id=actor_id, type="voice", purpose=purpose, audio_id=audio.id, transcript_status="pending", round=row.review_round, created_at=now))
        if purpose == "comment":
            row.status = "rework_requested"
            _mark_reviewed(row, actor_id, now)
        outcome.changed += 1
    await session.commit()
    return audio.id, outcome


async def _has_other_request(session: AsyncSession, row: SourcingAccountRecord, comment_id: uuid.UUID) -> bool:
    c = ReviewCommentRecord
    return bool(await session.scalar(select(exists().where(
        c.sourcing_account_id == row.id, c.id != comment_id, c.purpose == "comment", c.round == row.review_round, c.transcript_status.in_(("none", "done", "pending")),
    ))))  # fmt: skip


async def finish_transcript(session: AsyncSession, audio_id: uuid.UUID, text: str | None, error: str | None, now: datetime) -> int:
    """Put the words on every comment this recording backs. Without words nothing reaches Studio, and the account goes back to waiting for a person."""
    said = (text or "").strip()
    comments = list((await session.scalars(select(ReviewCommentRecord).where(ReviewCommentRecord.audio_id == audio_id, ReviewCommentRecord.transcript_status == "pending").with_for_update())).all())
    for found in comments:
        row = await session.get(_a, found.sourcing_account_id, with_for_update=True, populate_existing=True)
        if said:
            found.text, found.transcript_status = said, "done"
            if found.purpose == "comment" and row.status == "rework_requested":
                    continue
        found.transcript_status, found.transcript_error = "failed", error or "No speech was heard in this recording."
        if found.purpose == "comment" and row.status == "rework_requested" and not await _has_other_request(session, row, found.id):
            row.status, row.updated_at = "pending_review", now
    await session.commit()
    return len(comments)


async def fail_stale_transcripts(session: AsyncSession, now: datetime) -> None:
    stale = (await session.scalars(
        select(ReviewCommentRecord.audio_id).where(
            ReviewCommentRecord.transcript_status == "pending", ReviewCommentRecord.audio_id.is_not(None), ReviewCommentRecord.created_at < now - timedelta(minutes=_TRANSCRIPT_STALE_MINUTES),
        ).distinct()
    )).all()  # fmt: skip
    for audio_id in stale:
        await finish_transcript(session, audio_id, None, "Transcription didn't finish. The recording is kept; please type the comment.", now)


async def thread(session: AsyncSession, account_id: uuid.UUID) -> list[ReviewCommentRecord]:
    return list((await session.scalars(select(ReviewCommentRecord).where(ReviewCommentRecord.sourcing_account_id == account_id).order_by(ReviewCommentRecord.created_at, ReviewCommentRecord.id))).all())


async def deliveries(session: AsyncSession, account_id: uuid.UUID) -> list[GateAnswerRecord]:
    return list((await session.scalars(select(GateAnswerRecord).where(GateAnswerRecord.sourcing_account_id == account_id).order_by(GateAnswerRecord.created_at, GateAnswerRecord.id))).all())
