"""Settings > Watchtower's import status (spec 48.3): each rep's latest import, the possible opt-outs to review, and test results."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_history import runs
from gtm.modules.linkedin_history.models import HistoryRunRecord, HistoryTestItemRecord
from gtm.modules.linkedin_history.schemas import HistoryOverview, HistoryRep, HistoryRunView, OptOutReview
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

REP_ROLES = ("sdr", "ae", "admin", "ceo", "sales_head")
OPT_OUT_REASON = "They said so on LinkedIn (history import)."


def _view(run: HistoryRunRecord, names: dict[uuid.UUID, str]) -> HistoryRunView:
    return HistoryRunView(
        id=run.id, test=run.test, status=run.status, requested_at=run.requested_at, requested_by=PersonRef(id=run.requested_by_id, name=names.get(run.requested_by_id) or "Former teammate") if run.requested_by_id else None,
        batches_in=run.batches_in, batches_total=run.batches_total, conversations=run.conversations, matched=run.matched, unmatched=run.unmatched, imported=run.imported,
        duplicates=run.duplicates, flagged=run.flagged, stop_reason=run.stop_reason, stop_detail=run.stop_detail, last_at=run.last_at, done_at=run.done_at,
    )  # fmt: skip


async def overview(session: AsyncSession, actor: Actor) -> HistoryOverview:
    """An admin sees everyone's; a rep sees their own."""
    people = select(UserRecord.id, UserRecord.name).where(UserRecord.is_active.is_(True), UserRecord.role.in_(REP_ROLES))
    if not actor.is_admin:
        people = people.where(UserRecord.id == actor.user_id)
    partners = await workspace.partnerships_team(session)  # Sales reps only for now (Rakesh 4 Nov).
    users = [user for user in (await session.execute(people.order_by(func.lower(UserRecord.name)))).all() if user.id not in partners]
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name))).tuples().all())
    latest: dict[uuid.UUID, HistoryRunRecord] = {}
    for run in (await session.scalars(select(HistoryRunRecord).where(HistoryRunRecord.user_id.in_([user.id for user in users])).order_by(HistoryRunRecord.requested_at))).all():
        latest[run.user_id] = run
    tests = dict((await session.execute(select(HistoryTestItemRecord.user_id, func.count()).group_by(HistoryTestItemRecord.user_id))).tuples().all())
    flagged = select(ProspectRecord, AccountRecord.name).outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id).where(ProspectRecord.optout_review_at.is_not(None))
    if not actor.is_admin:
        flagged = flagged.where(func.coalesce(ProspectRecord.sdr_id, ProspectRecord.assigned_to_id) == actor.user_id)
    reviews = [
        OptOutReview(prospect=PersonRef(id=prospect.id, name=prospect.name), account=account, text=prospect.optout_review_text, flagged_at=prospect.optout_review_at)
        for prospect, account in (await session.execute(flagged.order_by(ProspectRecord.optout_review_at.desc()).limit(100))).all()
    ]
    return HistoryOverview(
        enabled=await runs.switched_on(session), can_manage=actor.is_admin,
        reps=[HistoryRep(user=PersonRef(id=user.id, name=user.name), last=_view(latest[user.id], names) if user.id in latest else None, test_items=tests.get(user.id, 0)) for user in users],
        opt_outs=reviews,
    )  # fmt: skip


def may_request(actor: Actor, user_id: uuid.UUID) -> None:
    if user_id != actor.user_id and not actor.is_admin:
        raise Forbidden("Only an admin or the rep can ask for their LinkedIn history.")


async def review_opt_out(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID, *, confirm: bool, now: datetime) -> None:
    """Confirmed: do not contact, as anywhere else, and their campaigns end. Dismissed: the flag goes, nothing else changes."""
    prospect = await session.get(ProspectRecord, prospect_id)
    if prospect is None or prospect.optout_review_at is None:
        raise NotFound("There's nothing to review for them.")
    if not actor.is_admin and actor.user_id not in (prospect.sdr_id, prospect.assigned_to_id):
        raise Forbidden("Only their rep or an admin can decide this.")
    if confirm:
        prospect.do_not_contact, prospect.do_not_contact_reason = True, OPT_OUT_REASON
        for enrollment in (await session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == prospect.id, EnrollmentRecord.status.in_(("active", "queued", "paused"))))).all():
            await engine.end(session, enrollment, "do_not_contact", now=now)
    prospect.optout_review_at, prospect.optout_review_text = None, None
    await session.commit()


async def clear_tests(session: AsyncSession, actor: Actor, user_id: uuid.UUID) -> int:
    may_request(actor, user_id)
    done = await session.execute(delete(HistoryTestItemRecord).where(HistoryTestItemRecord.user_id == user_id))
    await session.commit()
    return done.rowcount or 0
