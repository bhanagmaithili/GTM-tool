"""M10 (spec 31.13): campaign drafts waiting for each rep on Monday. Nothing goes without a rep approving it, and this doesn't wait for inboxes (decision 4 in the plan)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import gone
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import eligibility
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.vocabulary import DONE, DRAFTS_AT, DRY_RUN_DONE, M4, M7, M9, M10, NOT_STARTED, RUNNING
from gtm.modules.outreach import capacity
from gtm.modules.outreach import settings as outreach_settings_module
from gtm.modules.prospect_runs.vocabulary import SENDABLE_GRADES
from gtm.modules.prospects.ceo import is_ceo
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.persona import is_finance_title
from gtm.modules.sequences import engine, rules, timing
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord

_p = ProspectRecord
_e = EnrollmentRecord
_a = MigrationAccountPlanRecord
RECENT_TOUCH = timedelta(days=30)
RECENT_TOUCH_REASON = "Contacted in the last 30 days."


async def _candidates(session: AsyncSession) -> dict[uuid.UUID, list[ProspectRecord]]:
    """Ready, senior enough, with a good address, on an account prospecting has finished or that had enough already (spec 31.16), and not in a campaign. Each rep's, best first.

    A held account waits for Part 2. An account with an open deal gets no cold campaign: 31.17 lets prospecting fill it in, and 31.13 still means the accounts with no deal (handoff log, 2026-10-31).
    """
    # Never in a campaign before: one that ended, by a rep, an admin, a rule or Data's clean-up, stays ended (Rakesh, 5 Nov 2026).
    joined = select(_e.contact_id)
    rows = (await session.execute(
        select(_p, _a.owner_id).join(_a, _a.company_id == _p.company_id)
        .where(_p.prospect_status == "ready", or_(_p.email_grade.is_(None), _p.email_grade.in_(tuple(SENDABLE_GRADES))), _p.do_not_contact.is_(False), _p.email_status.not_in(tuple(rules.UNSENDABLE_EMAIL_STATUSES)), _p.email.is_not(None), _a.owner_id.is_not(None), _a.status.in_((eligibility.DONE, eligibility.SKIPPED)), _a.detail["deal_stage"].astext.is_(None), _p.id.not_in(joined), _p.company_id.not_in(gone.accounts()))
        .order_by(_p.rank.asc().nulls_last(), _p.created_at)
    )).all()  # fmt: skip
    found: dict[uuid.UUID, list[ProspectRecord]] = {}
    for contact, owner in rows:
        if rules.can_be_emailed(contact) and rules.senior_enough(contact) and not is_ceo(contact.title) and not is_finance_title(contact.title):
            found.setdefault(owner, []).append(contact)
    return found


async def _recently_touched(session: AsyncSession, people: list[uuid.UUID], now: datetime) -> set[uuid.UUID]:
    """Anyone contacted lately on any channel, by anyone: someone's already talking to them, so a campaign doesn't start from its first step. A rep can still add them by hand."""
    if not people:
        return set()
    rows = await session.execute(rules.recent_touches(people, now - RECENT_TOUCH))
    return {row[0] for row in rows.all()}


async def _started_today(session: AsyncSession, conf: dict[str, Any], now: datetime) -> dict[str, int]:
    start = timing.day_start(now, timing.zone(conf.get("workspace_timezone")))
    rows = await session.execute(text("SELECT sender_id, count(*) AS started FROM enrollments WHERE enrolled_at >= :since AND enrolled_at < :until GROUP BY sender_id"), {"since": start, "until": start + timedelta(days=1)})
    return {str(row.sender_id): row.started for row in rows.all()}


async def run_drafts(session: AsyncSession, state: MigrationSettingsRecord, now: datetime) -> None:
    """Sunday night, or as soon as Part 1 of prospecting and the LinkedIn mapping are done. Each rep gets their day's worth, and the rest come in the following days."""
    job = await session.get(MigrationJobRecord, M10, populate_existing=True)
    history = await session.get(MigrationJobRecord, M4, populate_existing=True)
    prospecting = await session.get(MigrationJobRecord, M7, populate_existing=True)
    mapping = await session.get(MigrationJobRecord, M9, populate_existing=True)
    if history.status != DONE or job.status not in (NOT_STARTED, DRY_RUN_DONE, RUNNING):
        return
    found = await _candidates(session)
    if job.status != RUNNING:
        job.report = {"would_enroll": sum(len(people) for people in found.values()), "reps": len(found), "per_rep_per_day": state.drafts_per_rep_per_day}
        job.status, job.updated_at = DRY_RUN_DONE, now
    ready = state.prospecting_started_at is not None and (now >= DRAFTS_AT or ((prospecting.status == DONE or (prospecting.counts or {}).get("part_1_done")) and mapping.status == DONE))
    if not ready:
        await session.commit()
        return
    actor_user = await session.get(UserRecord, state.prospecting_started_by) if state.prospecting_started_by else None
    actor = Actor(user_id=state.prospecting_started_by, email=actor_user.email if actor_user else "", name=actor_user.name if actor_user else "Migration", role="admin")
    sequence = await session.get(SequenceRecord, (await outreach_settings_module.default_sequence(session, actor)).id)
    if sequence is None or sequence.status != "active" or sequence.current_version_id is None:
        job.stop_reason, job.updated_at = "Waiting: the default campaign isn't live yet. Publish it in Settings → Outreach.", now
        await session.commit()
        return
    job.status, job.started_at, job.stop_reason, job.updated_at = RUNNING, job.started_at or now, None, now
    conf = await engine.settings(session)
    enrolled = skipped = 0
    reasons: dict[str, int] = {}
    left = 0
    touched = await _recently_touched(session, [person.id for people in found.values() for person in people], now)
    for rep, people in sorted(found.items(), key=lambda item: str(item[0])):  # a fixed order, as each rep's lock is held to the end of this transaction
        await capacity.lock_rep(session, rep)  # the minute's release may be starting people for them too: wait for it, then count what it started
        started = await _started_today(session, conf, now)
        room = max(0, state.drafts_per_rep_per_day - started.get(str(rep), 0))
        checks = await rules.checks(session, actor_id=rep, is_admin=False, prospect_ids=[person.id for person in people], emails=False, settings=conf, reviewed=True, automatic=True)
        verdicts = {check.prospect_id: check for check in checks}
        taken = 0
        for person in people:
            check = verdicts[person.id]
            if check.ok and person.id in touched:
                skipped += 1
                reasons[RECENT_TOUCH_REASON] = reasons.get(RECENT_TOUCH_REASON, 0) + 1
                continue
            if not check.ok:
                skipped += 1
                reasons[check.reason or "Other"] = reasons.get(check.reason or "Other", 0) + 1
                continue
            if taken >= room:
                left += 1
                continue
            account = await session.get(AccountRecord, person.company_id) if person.company_id else None
            enrollment = _e(id=uuid.uuid4(), contact_id=person.id, sequence_id=sequence.id, version_id=sequence.current_version_id, enrolled_by=rep, sender_id=rep, enrolled_at=now, current_step=0, status="active", timezone=capacity.timezone_for(person, account))
            try:
                async with session.begin_nested():
                    session.add(enrollment)
                    await session.flush()
                    await engine.schedule_next(session, enrollment, after=0, base=now, conf=conf)
            except IntegrityError:
                skipped += 1
                continue
            taken += 1
            enrolled += 1
    job.counts = {**(job.counts or {}), "enrolled": int((job.counts or {}).get("enrolled") or 0) + enrolled, "waiting_for_tomorrow": left}
    job.report = {**(job.report or {}), "skipped_reasons": reasons}
    # Accounts prospecting hasn't reached yet get their drafts when it has.
    if prospecting.status == DONE and not left and not (enrolled and await _has_more(session)):
        job.status, job.finished_at = DONE, now
    job.updated_at = now
    await session.commit()


async def _has_more(session: AsyncSession) -> bool:
    return bool(await _candidates(session))
