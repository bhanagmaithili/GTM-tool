"""Mark sent on LinkedIn, checked by Watchtower before the campaign moves on (Rakesh, 3 Nov 2026: "it should validate if that
action is properly done", so nobody skips a step by saying they sent it).

Behind ``verify_mark_sent`` in LinkedIn sending settings, off until Watchtower acks verify items. Off, Mark sent is as it was.
On, Mark sent on a draft, held or approved LinkedIn card puts the card in ``checking`` and asks the rep's Watchtower to look:
a connection is there when the profile shows the rep's pending invitation or a connection, and a message when the rep's thread
with them has a message from the rep since the step came due. A check never sends anything.

* confirmed: the touch is logged on the day Watchtower saw it, with the rep's note or "Sent on LinkedIn outside the CRM,
  confirmed by Watchtower" (never the drafted words, which may not be what went), and the campaign moves on.
* not_found: the card is back on Review & send with why, the rep hears, and it's counted for admins.
* cant_check: it stays checking and is asked again, until the 48 hours below are up.
* No answer within 48 clock hours of Mark sent (Rakesh, 5 Nov 2026): it's done on the rep's word, logged as "Marked sent by <rep>;
  not checked by Watchtower within 48 hours", and the campaign moves on. Only a not_found inside the 48 hours sends it back.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func, or_, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.dealcycle import tell
from gtm.modules.linkedin_send import confirmations, diag, loop_mark, queue, settings as send_settings, versions
from gtm.modules.linkedin_send.models import LinkedInConfirmationRecord, LinkedInSendRepRecord
from gtm.modules.outreach import delivery, linkedin_touch
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.watchtower.matching import person_key
from gtm.platform.db import Base
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import UtcDatetime, utc_now_naive

CHECKING = "checking"
MARKABLE = ("draft", "held", "approved")
Action = Literal["connect", "message"]
Result = Literal["confirmed", "not_found", "cant_check"]
CHECKING_NOTE = "Watchtower is checking LinkedIn. Open LinkedIn with Watchtower so it can check."
NOT_FOUND_NOTE = "Watchtower didn't find it on LinkedIn. Send it there and press Mark sent again, or pause the campaign."
EXPIRE_AFTER = timedelta(hours=48)
UNCHECKED = "unchecked"  # done on the rep's word: Watchtower didn't answer in time
CONFIRMED_TEXT = "Sent on LinkedIn outside the CRM, confirmed by Watchtower"
NOT_FOUND_BELL = "linkedin_not_found"
VERIFIED_VIA = "verified"  # activity metadata "marked"; the link source stays "watchtower" (varchar(12))
COUNT_WINDOW = timedelta(days=7)
# Claude, 4 Nov 2026 (the verify contract): Watchtower 0.3.6 reads verify items, at most 10 a poll; unacked ones come back.
MIN_VERSION = "0.3.6"
PER_POLL = 10
# Each item is served at most once in 10 minutes (Claude's floor is 5, and Rakesh's rule is no waiting), so a Watchtower that is slow to answer
# doesn't get the same 10 on every poll (Data's check, 5 Nov). Watchtower 0.3.9 says nothing when it can't answer, so there is no cap.
SERVE_EVERY = timedelta(minutes=10)
# A Watchtower that only reads (0.3.9+) answers from what it already holds and opens no page, so it can be asked every poll and for many at once: the "no waiting" answer it
# makes right after a report has to find its items, which the 10 minutes above made it miss (12 Nov).
READ_ONLY_SERVE_EVERY = timedelta(seconds=30)
READ_ONLY_PER_POLL = 50
# A rep whose Watchtower is running (0.3.9, heard from in 3 days) isn't settled on the 48 hours: only after a week with no answer (Rakesh, 5 Nov).
SAFETY_NET = timedelta(days=7)
NO_WATCHTOWER_NOTE = "Watchtower isn't running for you, so this is done on your word after 48 hours. Install Watchtower 0.3.9 to have it confirmed from your screen."
SEEN_TEXT = "Sent on LinkedIn, seen by Watchtower"
CANT_CHECK = ("profile_not_found", "linkedin_blocked", "not_logged_in", "thread_not_found", "rate_limited", "page_changed")
RETRY_LATER = ("rate_limited", "page_changed")  # Watchtower's usual reasons; every cant_check now stays checking until the 48 hours are up


class VerifyCheckRecord(Base):
    __tablename__ = "linkedin_verify_check"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    draft_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("outreach_draft.id", ondelete="CASCADE"))
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(16))
    profile_url: Mapped[str] = mapped_column(Text)
    since_at: Mapped[datetime] = mapped_column(DateTime)
    prev_status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default=CHECKING)
    detail: Mapped[str | None] = mapped_column(Text)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    watchtower_version: Mapped[str | None] = mapped_column(String(32))
    retries: Mapped[int] = mapped_column(Integer, default=0)
    last_served_at: Mapped[datetime | None] = mapped_column(DateTime)
    served: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)


class VerifyItem(BaseModel):
    id: uuid.UUID
    kind: Literal["verify"] = "verify"
    action: Action
    profile_url: str
    person_url: str = Field(description="The public /in/ profile address: a Sales Navigator one can't be answered, so such an item isn't served.")
    contact_name: str = Field(description="Watchtower finds the thread by name.")
    since_at: UtcDatetime
    created_at: UtcDatetime


class VerifyChecks(BaseModel):
    items: list[VerifyItem]


class VerifyResult(BaseModel):
    id: uuid.UUID
    result: Result
    seen_at: datetime | None = Field(None, description="When the invitation or message Watchtower found was sent.")
    checked_at: datetime | None = Field(None, description="When Watchtower looked (UTC).")
    watchtower_version: str | None = Field(None, description="Kept to 32 characters.")
    detail: str | None = Field(None, description="cant_check: profile_not_found, linkedin_blocked, not_logged_in, thread_not_found, rate_limited or page_changed. Kept to 200 characters.")

    # Too long is trimmed, never refused: a 4xx makes Watchtower warn and ask again (Claude, 5 Nov 2026).
    @field_validator("watchtower_version")
    @classmethod
    def _version(cls, value: str | None) -> str | None:
        return value[:32] if value else value

    @field_validator("detail")
    @classmethod
    def _detail(cls, value: str | None) -> str | None:
        return value[:200] if value else value


class VerifyAck(BaseModel):
    results: list[VerifyResult] = Field(max_length=200)


class VerifyAcked(BaseModel):
    taken: int


async def is_on(session: AsyncSession) -> bool:
    return bool((await send_settings.load(session)).get("verify_mark_sent"))


def _action(channel: str) -> Action:
    return "connect" if channel == "linkedin_connect" else "message"


async def request(session: AsyncSession, draft: OutreachDraftRecord, rep_id: uuid.UUID, note: str | None, now: datetime) -> VerifyCheckRecord:
    """The rep says it's sent: the card waits while their Watchtower looks. Nothing's logged or moved on yet."""
    if draft.channel not in LINKEDIN_CHANNELS:
        raise Unprocessable("Only a LinkedIn step is checked by Watchtower.")
    if draft.status not in MARKABLE:
        raise Unprocessable("It's already gone, or been skipped.")
    contact = await session.get(ProspectRecord, draft.contact_id)
    profile = (contact.linkedin_url or "").strip() if contact else ""
    if not profile:
        raise Unprocessable("They have no LinkedIn profile on file, so Watchtower can't check it. Add it, then mark it sent.")
    check = VerifyCheckRecord(
        id=uuid.uuid4(), draft_id=draft.id, rep_user_id=rep_id, action=_action(draft.channel), profile_url=profile, since_at=draft.created_at or now,
        prev_status=draft.status, note=" ".join((note or "").split())[:200] or None, status=CHECKING, created_at=now,
    )  # fmt: skip
    session.add(check)
    rep = await session.get(LinkedInSendRepRecord, rep_id)
    live = versions.running_read_only(rep.watchtower_seen_at if rep else None, (rep.watchtower_version or rep.last_client) if rep else None, now)
    draft.status, draft.send_note, draft.updated_at = CHECKING, CHECKING_NOTE if live else NO_WATCHTOWER_NOTE, now
    return check


def _public(profile_url: str | None) -> str | None:
    """The /in/ address Watchtower can answer by, or None for one it can't (a Sales Navigator lead, a company)."""
    key = person_key(profile_url)
    return f"https://www.linkedin.com{key}" if key and key.startswith("/in/") else None


async def checks_for(session: AsyncSession, rep_id: uuid.UUID, client: str | None = None, now: datetime | None = None) -> VerifyChecks:
    """Up to 10 open checks for a Watchtower that reads them (0.3.6 on), none while the rep is paused, each served at most once in 10 minutes,
    the least recently served first, and only those with a public /in/ address."""
    now = now or utc_now_naive()
    rep = await send_settings.rep_of(session, rep_id)
    rep.watchtower_seen_at = now  # any call from their Watchtower counts as heard from
    send_settings.note_client(rep, client)
    quiet = versions.reads_only(client)
    every, per_poll = (READ_ONLY_SERVE_EVERY, READ_ONLY_PER_POLL) if quiet else (SERVE_EVERY, PER_POLL)
    if not versions.may_send(client, MIN_VERSION) or send_settings.active_pause(rep, now):
        await session.commit()
        return VerifyChecks(items=[])
    _c = VerifyCheckRecord
    rows = (await session.execute(
        select(_c, ProspectRecord.first_name, ProspectRecord.last_name).join(OutreachDraftRecord, OutreachDraftRecord.id == _c.draft_id)
        .join(ProspectRecord, ProspectRecord.id == OutreachDraftRecord.contact_id, isouter=True)
        .where(_c.rep_user_id == rep_id, _c.status == CHECKING, or_(_c.last_served_at.is_(None), _c.last_served_at <= now - every))
        .order_by(_c.last_served_at.asc().nulls_first(), _c.created_at).limit(per_poll * 4)
    )).all()  # fmt: skip
    rows = [(row, first, last) for row, first, last in rows if _public(row.profile_url)][:per_poll]
    for row, _first, _last in rows:
        row.last_served_at, row.served = now, row.served + 1
    await session.commit()
    return VerifyChecks(items=[
        VerifyItem(id=row.id, action=row.action, profile_url=row.profile_url, person_url=_public(row.profile_url) or "", contact_name=f"{first or ''} {last or ''}".strip(), since_at=row.since_at, created_at=row.created_at)
        for row, first, last in rows
    ])  # type: ignore[arg-type]  # fmt: skip


async def confirm(session: AsyncSession, check: VerifyCheckRecord, draft: OutreachDraftRecord, rep_id: uuid.UUID, seen: datetime, now: datetime, source: str, *, record: bool = True, counted_as: uuid.UUID | None = None, count: bool = True) -> None:
    """Watchtower saw it: the touch is logged on the day it was seen, and the campaign moves on. Never the drafted words, which may not be what went."""
    check.status, check.seen_at, check.resolved_at = "confirmed", seen, now
    await linkedin_touch.record_sent(session, draft, rep_id, seen, via="watchtower", content=check.note or CONFIRMED_TEXT, extra={"marked": VERIFIED_VIA}, counted_as=counted_as, count=count)
    delivery.mark(draft, delivery.DONE_BY_HAND, None, None, now)
    draft.linkedin_confirmed_at = now
    await loop_mark.confirmed(session, draft.id, now)
    if record:  # not when it is settled from a confirmation that is already on file
        confirmations.add(session, rep_id, draft.contact_id, "connect" if draft.channel == "linkedin_connect" else "message", source, now)


async def _back(session: AsyncSession, check: VerifyCheckRecord, draft: OutreachDraftRecord, status: str, note: str, now: datetime) -> None:
    check.status, check.resolved_at = status, now
    draft.status = check.prev_status
    await queue.back_to_rep(session, draft, note, now)


def _naive(at: datetime | None) -> datetime | None:
    if at is None:
        return None
    return at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at


async def acknowledge(session: AsyncSession, rep_id: uuid.UUID, body: VerifyAck, now: datetime) -> int:
    """What the rep's Watchtower found. Only their own open checks are taken."""
    taken = 0
    for result in body.results:
        check = await session.get(VerifyCheckRecord, result.id, with_for_update=True)
        # The CRM kept nothing about an ack it refused: now each is a Watchtower event Annie can see (5 Nov).
        refusal = "unknown_check" if check is None else "not_yours" if check.rep_user_id != rep_id else "already_resolved" if check.status != CHECKING else None
        if refusal:
            diag.log(session, rep_id, "verify_ack", None, "refused", f"{refusal} {result.result}", result.watchtower_version, now)
            continue
        draft = await session.get(OutreachDraftRecord, check.draft_id)
        if draft is None or draft.status != CHECKING:
            diag.log(session, rep_id, "verify_ack", None, "refused", f"draft_gone {result.result}", result.watchtower_version, now)
            check.status, check.resolved_at = "gone", now
            continue
        check.detail = result.detail
        check.checked_at = _naive(result.checked_at) or now
        check.watchtower_version = result.watchtower_version
        if result.result == "cant_check":
            check.retries, check.served = check.retries + 1, 0  # Still checking: asked again in 6 hours, and not counted, until the 48 hours are up.
            taken += 1
            continue
        if result.result == "confirmed":
            await confirm(session, check, draft, rep_id, _naive(result.seen_at) or now, now, "verify")
        else:
            await _back(session, check, draft, "not_found", NOT_FOUND_NOTE, now)
            await tell.bell(session, rep_id, NOT_FOUND_BELL, "Not found on LinkedIn", NOT_FOUND_NOTE, None, now, dedupe=f"{NOT_FOUND_BELL}:{check.id}", side=draft.workspace)
        taken += 1
    await session.commit()
    return taken


async def settle_by_word(
    session: AsyncSession, draft: OutreachDraftRecord, rep_id: uuid.UUID, at: datetime, now: datetime, words: str, *,
    check: VerifyCheckRecord | None = None, counted_as: uuid.UUID | None = None, count: bool = True,
) -> None:
    """One step done on the rep's word: its Mark sent check closed (unchecked), its queue row cancelled, the touch logged on ``at`` with ``words``, and the campaign moves on.
    ``counted_as`` / ``count`` are as in linkedin_touch.record_sent: a connect already on file for them is not logged twice."""
    if check is not None:
        check.status, check.resolved_at = UNCHECKED, now
    await queue.cancel_for_draft(session, draft.id, now)
    await linkedin_touch.record_sent(session, draft, rep_id, at, content=words, extra={"marked": UNCHECKED}, counted_as=counted_as, count=count)
    delivery.mark(draft, delivery.DONE_BY_HAND, None, None, now)


async def expire(session: AsyncSession, now: datetime) -> int:
    """No answer within 48 clock hours of Mark sent: done on the rep's word, said so honestly, and the campaign moves on. A rep whose Watchtower
    is running (0.3.9, heard from in 3 days) waits for it a week instead (Rakesh, 5 Nov)."""
    rows = (await session.execute(
        select(VerifyCheckRecord, UserRecord.name, LinkedInSendRepRecord).outerjoin(UserRecord, UserRecord.id == VerifyCheckRecord.rep_user_id)
        .outerjoin(LinkedInSendRepRecord, LinkedInSendRepRecord.user_id == VerifyCheckRecord.rep_user_id)
        .where(VerifyCheckRecord.status == CHECKING, VerifyCheckRecord.created_at <= now - EXPIRE_AFTER)
    )).all()  # fmt: skip
    done = 0
    for check, rep_name, rep in rows:
        draft = await session.get(OutreachDraftRecord, check.draft_id)
        if draft is None or draft.status != CHECKING:
            check.status, check.resolved_at = "gone", now
            continue
        # A rep whose Watchtower is running gets it confirmed from their screen: only a week of silence settles it on their word.
        # Not when the rep never opened it from the CRM (13 Nov): Watchtower had no tab to watch, so waiting a week gains nothing, and the 48 hours stand.
        if rep is not None and draft.linkedin_clicked_at is not None and versions.running_read_only(rep.watchtower_seen_at, rep.watchtower_version or rep.last_client, now) and check.created_at > now - SAFETY_NET:
            continue
        words = f"Marked sent by {rep_name or 'the rep'}; not checked by Watchtower within 48 hours" + (f". {check.note}" if check.note else "")
        await settle_by_word(session, draft, check.rep_user_id, check.created_at, now, words, check=check)
        done += 1
    await session.flush()
    return done


async def reconcile(session: AsyncSession, now: datetime) -> int:
    """Each minute: a check whose draft is gone is closed at once, and a check Watchtower has already confirmed some other way (the Pending flip, the Sent invitations or
    Connections page, the monitor) is settled from that confirmation: the same rep, person and kind since the step was made. Neither waits for a week of silence."""
    rows = (await session.execute(select(VerifyCheckRecord).where(VerifyCheckRecord.status == CHECKING))).scalars().all()
    settled = 0
    for check in rows:
        draft = await session.get(OutreachDraftRecord, check.draft_id)
        if draft is None or draft.status != CHECKING:
            check.status, check.resolved_at = "gone", now
            settled += 1
            continue
        _k = LinkedInConfirmationRecord
        seen = await session.scalar(select(_k).where(_k.rep_user_id == check.rep_user_id, _k.contact_id == draft.contact_id, _k.kind == check.action, _k.at >= check.since_at).order_by(_k.at).limit(1))
        if seen is not None:
            await confirm(session, check, draft, check.rep_user_id, seen.at, now, seen.source, record=False)
            settled += 1
    await session.flush()
    return settled


async def not_found_counts(session: AsyncSession, now: datetime) -> dict[Any, int]:
    """Marked sent and not found on LinkedIn, per rep, over the last 7 days (for admins)."""
    rows = await session.execute(select(VerifyCheckRecord.rep_user_id, func.count()).where(VerifyCheckRecord.status == "not_found", VerifyCheckRecord.resolved_at >= now - COUNT_WINDOW).group_by(VerifyCheckRecord.rep_user_id))
    return dict(rows.tuples().all())
