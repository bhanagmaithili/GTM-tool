"""Annie's review of a rep's pause (Rakesh, 4 Nov 2026). A rep's own Pause stops the campaign at once, so nothing goes while it
waits, and lands in "Pauses to review" for admins and the Head of Sales (by role, never by name). Approve: it stays paused. Send
back: the campaign carries on and its step comes back to the rep, with a bell. An admin's own pause is approved by themselves.
Automatic pauses (out of office, the reply agent, a meeting booked) never come here."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.inbox.service import NOTIFICATIONS
from gtm.modules.outreach import holds, pauses, system_tasks
from gtm.modules.outreach.pause_models import AccountHoldRecord, CampaignPauseRecord
from gtm.modules.outreach.pause_review_schemas import Approved, PausedPerson, PauseReviewBody, PauseReviewResult, PauseSkipped, PauseToReview
from gtm.modules.outreach.vocabulary import PAUSE_REASONS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.actions import enrollment_for
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

_p = CampaignPauseRecord
PENDING, APPROVED, SENT_BACK = "pending", "approved", "sent_back"
BELL_KIND = "pause_sent_back"


def _reviewer(actor: Actor) -> None:
    if not actor.is_admin:
        raise Forbidden("Reviewing pauses is for admins and the Head of Sales.")


async def pause(session: AsyncSession, actor: Actor, body: PauseReviewBody, now: datetime) -> PauseReviewResult:
    """One rep's Pause: this prospect's campaign, or every open campaign at one or several accounts. One item to review."""
    batch_id, skipped, paused, held = uuid.uuid4(), [], 0, 0
    if body.scope == "account":
        if not body.company_ids:
            raise Unprocessable("Pick at least one account.")
        for company_id in dict.fromkeys(body.company_ids):
            if await session.get(AccountRecord, company_id) is None:
                skipped.append(PauseSkipped(company_id=company_id, why="That account isn't in the CRM."))
                continue
            done = await pauses.pause_at(session, actor, company_id, body, now, batch_id=batch_id)
            paused += done.paused
            if not done.paused and done.skipped:  # Campaigns are running there, but none that this rep may pause.
                skipped.append(PauseSkipped(company_id=company_id, why="No running campaign there that you can pause."))
                continue
            # Pause account also holds the account, for every rep who works it (10 Nov 2026, Rakesh): nothing new starts or is written there, by anyone, until it's resumed.
            # Annie reviews it with the pause. An account already on hold has had its answer.
            if await holds.place(session, actor, company_id, body, now, review=pauses.review_of(actor), batch_id=batch_id) is not None:
                held += 1
            elif not done.paused:
                skipped.append(PauseSkipped(company_id=company_id, why="This account is already on hold."))
    else:
        if not body.enrollment_ids:
            raise Unprocessable("Pick the campaign to pause.")
        for enrollment_id in dict.fromkeys(body.enrollment_ids):
            enrollment = await enrollment_for(session, actor, enrollment_id)
            sequence = await session.get(SequenceRecord, enrollment.sequence_id)
            if enrollment.status != "active" or not (sequence and sequence.reviewed):
                skipped.append(PauseSkipped(enrollment_id=enrollment_id, why="Only a running campaign can be paused."))
                continue
            await pauses.pause_enrollment(session, actor, enrollment, body, now, review=True, batch_id=batch_id)
            paused += 1
    if not paused and not held:  # Nothing was written.
        raise Unprocessable(skipped[0].why if skipped else "Nothing to pause.")
    await session.commit()
    accounts = len(body.company_ids) - sum(1 for item in skipped if item.company_id) if body.scope == "account" else 0
    return PauseReviewResult(batch_id=batch_id, review_status=pauses.review_of(actor), paused=paused, accounts=accounts, held=held, skipped=skipped)


async def to_review(session: AsyncSession, actor: Actor) -> list[PauseToReview]:
    """What's waiting for Annie, oldest first: one item for each Pause a rep pressed."""
    _reviewer(actor)
    rows = (await session.execute(
        select(_p, ProspectRecord.first_name, ProspectRecord.last_name, SequenceRecord.name.label("campaign"), AccountRecord.name.label("account"), UserRecord.name.label("rep"))
        .outerjoin(ProspectRecord, ProspectRecord.id == _p.contact_id).outerjoin(EnrollmentRecord, EnrollmentRecord.id == _p.enrollment_id)
        .outerjoin(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id).outerjoin(AccountRecord, AccountRecord.id == _p.account_company_id)
        .outerjoin(UserRecord, UserRecord.id == _p.rep_user_id)
        .where(_p.review_status == PENDING).order_by(_p.created_at)
    )).all()  # fmt: skip
    items: dict[uuid.UUID, PauseToReview] = {}
    for row in rows:
        pause = row[0]
        key = pause.batch_id or pause.id
        item = items.get(key)
        if item is None:
            item = items[key] = PauseToReview(
                batch_id=key, scope=pause.scope, rep_id=pause.rep_user_id, rep_name=row.rep, reason=pause.reason, reason_label=PAUSE_REASONS.get(pause.reason, pause.reason),
                comment=pause.comment, resume_on=pause.resume_on.isoformat() if pause.resume_on else None, created_at=pause.created_at, accounts=[], people=[],
            )  # fmt: skip
        if row.account and row.account not in item.accounts:
            item.accounts.append(row.account)
        item.people.append(PausedPerson(pause_id=pause.id, contact_id=pause.contact_id, name=f"{row.first_name or ''} {row.last_name or ''}".strip(), campaign=row.campaign))
    # A hold has no campaign or person to list: it is the account, for that rep.
    for hold, account, rep in (await session.execute(
        select(AccountHoldRecord, AccountRecord.name, UserRecord.name).join(AccountRecord, AccountRecord.id == AccountHoldRecord.company_id).outerjoin(UserRecord, UserRecord.id == AccountHoldRecord.rep_user_id)
        .where(AccountHoldRecord.review_status == PENDING).order_by(AccountHoldRecord.created_at)
    )).all():  # fmt: skip
        key = hold.batch_id or hold.id
        item = items.get(key) or items.setdefault(key, PauseToReview(
            batch_id=key, scope="account", rep_id=hold.rep_user_id, rep_name=rep, reason=hold.reason, reason_label=PAUSE_REASONS.get(hold.reason, hold.reason), comment=hold.comment,
            resume_on=hold.resume_on.isoformat() if hold.resume_on else None, created_at=hold.created_at, accounts=[], people=[],
        ))  # fmt: skip
        if account not in item.accounts:
            item.accounts.append(account)
    return list(items.values())


async def _holds_of(session: AsyncSession, batch_id: uuid.UUID) -> list[AccountHoldRecord]:
    return list((await session.scalars(select(AccountHoldRecord).where((AccountHoldRecord.batch_id == batch_id) | (AccountHoldRecord.id == batch_id), AccountHoldRecord.review_status == PENDING).with_for_update())).all())


async def _batch(session: AsyncSession, actor: Actor, batch_id: uuid.UUID) -> list[CampaignPauseRecord]:
    _reviewer(actor)
    rows = list((await session.scalars(select(_p).where((_p.batch_id == batch_id) | (_p.id == batch_id), _p.review_status == PENDING).with_for_update())).all())
    if not rows and not await _holds_of(session, batch_id):
        raise NotFound("That pause isn't waiting for review any more.")
    return rows


async def approve(session: AsyncSession, actor: Actor, batch_id: uuid.UUID, note: str | None, now: datetime, *, mark_not_a_fit: bool = False) -> Approved:
    """It stays paused, as the rep asked. A resume date still brings it back to them. For a whole account, Annie can also mark it Not a fit with the rep's reason (people rejected, undoable by an admin); an account with a live deal is left and named."""
    pauses_here, holds_here = await _batch(session, actor, batch_id), await _holds_of(session, batch_id)
    for row in [*pauses_here, *holds_here]:
        row.review_status, row.reviewed_by, row.reviewed_at, row.review_note = APPROVED, actor.user_id, now, (note or "").strip() or None
    out = Approved()
    if mark_not_a_fit:
        whole = [*[row for row in pauses_here if row.scope == "account"], *holds_here]
        companies = list(dict.fromkeys(row.account_company_id if isinstance(row, _p) else row.company_id for row in whole))
        if companies and whole:
            result = await not_a_fit.mark_many(session, [c for c in companies if c], whole[0].comment.strip(), actor.user_id, now)
            out = Approved(marked=result.changed, people_rejected=result.prospects_rejected, left=[f"{skip.company}: {skip.reason}" for skip in result.skipped])
    await session.commit()
    return out


def _sent_back_payload(first, rows) -> dict:
    """Where the bell opens: Review & send for the people (their ids ride along), or the account for a hold with no people."""
    payload: dict = {"url": "/review-send", "batch_id": str(first.batch_id or first.id)}
    if rows:
        payload["contact_ids"] = list(dict.fromkeys(str(row.contact_id) for row in rows))[:50]
    else:
        payload["company_id"] = str(first.company_id)
    return payload


async def send_back(session: AsyncSession, actor: Actor, batch_id: uuid.UUID, note: str | None, now: datetime) -> None:
    """Not a reason to pause: the campaign carries on from where it stopped, its step comes back to the rep, and they get a bell."""
    rows = await _batch(session, actor, batch_id)
    words = (note or "").strip()
    conf = await engine.settings(session)
    # A hold is lifted: the rep can start campaigns there again.
    lifted = await _holds_of(session, batch_id)
    for hold in lifted:
        hold.review_status, hold.reviewed_by, hold.reviewed_at, hold.review_note = SENT_BACK, actor.user_id, now, words or None
        hold.resumed_at, hold.resumed_by, hold.resume_comment = now, actor.user_id, f"Sent back by {actor.name}" + (f": {words}" if words else "")
    for row in rows:
        row.review_status, row.reviewed_by, row.reviewed_at, row.review_note = SENT_BACK, actor.user_id, now, words or None
        enrollment = await session.get(EnrollmentRecord, row.enrollment_id)
        if row.resumed_at is None and enrollment is not None:
            await engine.resume(session, enrollment, conf)
            row.resumed_at, row.resumed_by, row.resume_comment = now, actor.user_id, f"Sent back by {actor.name}" + (f": {words}" if words else "")
            if enrollment.status == "active":
                await pauses.write_again(session, enrollment.id, now)
            await system_tasks.close(session, now=now, status="dismissed", system_key=f"campaign_resume:{row.id}")
    first = rows[0] if rows else lifted[0]
    if first.rep_user_id and first.rep_user_id != actor.user_id:
        who = ", ".join(sorted({name for name in (await session.scalars(select(ProspectRecord.first_name).where(ProspectRecord.id.in_({row.contact_id for row in rows})))).all() if name})) or ("a campaign" if rows else "an account")
        await session.execute(NOTIFICATIONS.insert().values(
            id=uuid.uuid4(), user_id=first.rep_user_id, type=BELL_KIND, title=f"{actor.name.split(' ')[0]} pushed something back to you",
            body=f"Your pause for {who} was sent back, so the campaign carries on. {words}".strip(), action_payload=_sent_back_payload(first, rows), created_at=now, updated_at=now,
        ))  # fmt: skip
    await session.commit()
