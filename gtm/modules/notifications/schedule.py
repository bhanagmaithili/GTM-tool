"""What comes due by itself: scheduled rules, held digests, rework batches, and alerts nobody acted on."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.models import DealRecord
from gtm.modules.intent.models import IntentAlertRecord
from gtm.modules.notifications import audience as who
from gtm.modules.notifications import events, render, service
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord, NotificationSettingsRecord
from gtm.modules.notifications.vocabulary import FEEDBACK_ROADMAP, BACKLOG_FLOOR, DEAL_ALERTS, DEAL_DAY_REVIEW, LIBRARY_LINKS, CAPACITY_SHORT, CONTACTS_REVIEW, DEMOS, EVENTS, MIGRATION_SUMMARY, TRAINING_OUTSTANDING
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.vocabulary import UNASSIGNED_STATUSES
from gtm.platform.clock import zone_for

_r = NotificationRuleRecord
_s = NotificationSendRecord
_a = SourcingAccountRecord
# A moment missed by more than this (the worker was down) waits for the next one, rather than arriving hours late.
_WINDOW = timedelta(hours=1)
DIGEST_SEPARATOR = "\n\n---\n\n"


@dataclass
class Due:
    demos: bool = False
    backlog: int = 0
    contacts_review: int = 0
    capacity_short: int = 0
    migration_summary: int = 0
    training_outstanding: int = 0
    deal_day_review: int = 0
    deal_alerts: int = 0
    library_links: int = 0
    feedback_roadmap: int = 0
    digests: int = 0
    rework: int = 0
    followups: int = 0


def due_on(rule: NotificationRuleRecord, now: datetime) -> str | None:
    """The local day this rule's moment has come on, if it has and it hasn't run that day."""
    schedule = rule.schedule or {}
    zone = zone_for(schedule.get("timezone"))
    local = now.replace(tzinfo=timezone.utc).astimezone(zone)
    hour, minute = (int(part) for part in str(schedule.get("time") or "09:00").split(":"))
    moment = datetime.combine(local.date(), time(hour, minute), tzinfo=zone)
    if not moment <= local < moment + _WINDOW:
        return None
    # A rule can name an event that no longer exists (an old LinkedIn pause rule): it is never due, rather than breaking the tick.
    if rule.event not in EVENTS:
        return None
    if EVENTS[rule.event].scheduled == "weekly" and local.weekday() != int(schedule.get("weekday", 0)):
        return None
    today = local.date().isoformat()
    return None if rule.last_run_on == today else today


async def _due_rules(session: AsyncSession, now: datetime, *conditions: Any) -> list[tuple[NotificationRuleRecord, str]]:
    """Rules whose moment has come, locked so overlapping ticks can't both run one."""
    rows = (await session.scalars(select(_r).where(_r.enabled.is_(True), *conditions).with_for_update(skip_locked=True))).all()
    return [(rule, day) for rule in rows if (day := due_on(rule, now))]


async def _demos(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> bool:
    """Whether to run the digest. The classic app reads the calendar and posts it, unchanged."""
    fired = False
    for rule, day in await _due_rules(session, now, _r.event == DEMOS):
        rule.last_run_on = day
        fired = not settings.paused
    await session.commit()
    return fired


async def _backlog(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """Sales only: the floor is what Annie's team assigns from, and the partner backlog was never meant to reach it."""
    fired = 0
    for rule, day in await _due_rules(session, now, _r.event == BACKLOG_FLOOR):
        rule.last_run_on = day
        floor = sourcing_settings.windows_of(await sourcing_settings.load(session))["backlog_floor"]
        unassigned = await session.scalar(select(func.count()).select_from(_a).where(_a.section == "sales", _a.is_test.is_(False), _a.status.in_(UNASSIGNED_STATUSES))) or 0
        if unassigned < floor:
            details = {"section": "sales", "dedupe": f"backlog:{day}", "tokens": {"unassigned": str(unassigned), "floor": str(floor), "url": events.crm_url("/sales-sourcing?tab=backlog")}}
            fired += await service.fire(session, rule, details, settings, now)
    await session.commit()
    return fired


async def _contacts_review(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """One email per section, on the days someone's waiting to be looked at."""
    fired = 0
    for rule, day in await _due_rules(session, now, _r.event == CONTACTS_REVIEW):
        rule.last_run_on = day
        rows = (await session.execute(
            select(_a.section, _a.company_name, func.count(ProspectRecord.id)).join(ProspectRecord, ProspectRecord.company_id == _a.company_id)
            .where(_a.is_test.is_(False), _a.status.in_(UNASSIGNED_STATUSES), ProspectRecord.prospect_status == "pending_review", ProspectRecord.do_not_contact.is_(False))
            .group_by(_a.section, _a.company_name).order_by(_a.section, func.lower(_a.company_name))
        )).all()  # fmt: skip
        for section in {row.section for row in rows}:
            mine = [row for row in rows if row.section == section]
            path = "/partner-sourcing?tab=backlog" if section == "partner" else "/sales-sourcing?tab=backlog"
            details = {"section": section, "dedupe": f"contacts-review:{section}:{day}", "tokens": {"section": events.SECTION_LABELS.get(section, section), "total": str(sum(row[2] for row in mine)), "accounts": "\n".join(f"{row.company_name}: {row[2]}" for row in mine), "url": events.crm_url(path)}}
            fired += await service.fire(session, rule, details, settings, now)
    await session.commit()
    return fired


async def _capacity_short(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """One email per rep, on the days people are waiting for room in their inboxes (spec 21.4)."""
    from gtm.modules.outreach import capacity
    from gtm.modules.outreach.models import OutreachInboxRecord
    from gtm.modules.sequences import engine
    from gtm.modules.sequences.models import EnrollmentRecord

    fired = 0
    for rule, day in await _due_rules(session, now, _r.event == CAPACITY_SHORT):
        rule.last_run_on = day
        waiting = (await session.execute(select(EnrollmentRecord.sender_id, func.count()).where(EnrollmentRecord.status == "queued", EnrollmentRecord.sender_id.is_not(None)).group_by(EnrollmentRecord.sender_id))).tuples().all()
        conf = await engine.settings(session)
        for rep_id, count in waiting:
            active = await session.scalar(select(func.count()).select_from(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep_id, OutreachInboxRecord.status == "active")) or 0
            details = {"owner": await events.person_of(session, rep_id), "dedupe": f"capacity-short:{rep_id}:{day}", "tokens": {"waiting": str(count), "active": str(active), "capacity": str(await capacity.daily_capacity(session, rep_id, conf, now)), "url": events.crm_url("/review-send")}}
            if details["owner"]:
                fired += await service.fire(session, rule, details, settings, now)
    await session.commit()
    return fired


async def _migration_summary(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """Each job's counts and the credits used, on the weekend it runs (spec 31.11)."""
    from gtm.modules.migration.models import MigrationJobRecord, MigrationSettingsRecord
    from gtm.modules.migration.vocabulary import BY_KEY

    fired = 0
    for rule, day in await _due_rules(session, now, _r.event == MIGRATION_SUMMARY):
        rule.last_run_on = day
        state = await session.get(MigrationSettingsRecord, 1)
        local = now.replace(tzinfo=timezone.utc).astimezone(zone_for((rule.schedule or {}).get("timezone")))
        if state is None or state.snapshot_confirmed_at is None or local.weekday() < 5:
            continue
        jobs = (await session.scalars(select(MigrationJobRecord).order_by(MigrationJobRecord.key))).all()
        ordered = sorted(jobs, key=lambda job: list(BY_KEY).index(job.key))
        lines = [f"{job.key} {BY_KEY[job.key].label}: {job.status.replace('_', ' ')}" + "".join(f", {value} {name.replace('_', ' ')}" for name, value in (job.counts or {}).items() if isinstance(value, int)) for job in ordered]
        spent: dict[str, int] = {}
        for job in ordered:
            for name, value in (job.credits or {}).items():
                if isinstance(value, int):
                    spent[name] = spent.get(name, 0) + value
        details = {"dedupe": f"migration-summary:{rule.key}:{day}", "tokens": {"jobs": "\n".join(lines), "credits": ", ".join(f"{value} {name.replace('_', ' ')}" for name, value in spent.items()) or "None yet", "url": events.crm_url("/settings/migration")}}
        fired += await service.fire(session, rule, details, settings, now)
    await session.commit()
    return fired


async def _training_outstanding(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """Mondays: who still has required simulations to do (spec 32.6). Nothing to say, no email."""
    from gtm.modules.training.service import outstanding_people

    fired = 0
    for rule, day in await _due_rules(session, now, _r.event == TRAINING_OUTSTANDING):
        rule.last_run_on = day
        local = now.replace(tzinfo=timezone.utc).astimezone(zone_for((rule.schedule or {}).get("timezone")))
        people = [person for person in await outstanding_people(session) if person.outstanding]
        if local.weekday() != 0 or not people:
            continue
        lines = [f"{person.name}: {', '.join(person.outstanding)}" for person in people]
        fired += await service.fire(session, rule, {"dedupe": f"training-outstanding:{day}", "tokens": {"people": "\n".join(lines), "url": events.crm_url("/settings/training")}}, settings, now)
    await session.commit()
    return fired


async def _deal_day_review(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """Each morning, for Rakesh and John (spec 33.4). Nothing to say, no email."""
    from gtm.modules.dealcycle.dayreview import build, digest, partnerships_digest

    fired = 0
    for rule, day in await _due_rules(session, now, _r.event == DEAL_DAY_REVIEW):
        rule.last_run_on = day
        count, body = digest(await build(session, now))
        partner_count, partner_body = await partnerships_digest(session, now)
        if partner_count:
            body += f"{chr(10) * 2 if body else ''}Partnerships:\n{partner_body}\nOpen it: {events.crm_url('/partners/day-review')}"
            count += partner_count
        if count:
            fired += await service.fire(session, rule, {"dedupe": f"day-review:{day}", "tokens": {"count": str(count), "body": body, "url": events.crm_url("/day-review")}}, settings, now)
    await session.commit()
    return fired


async def _deal_alerts(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """Each morning in the AE briefing space. Off unless its rule is on; a dry run only writes the send log."""
    from gtm.modules.dealalerts import job

    return await job.due(session, now, await _due_rules(session, now, _r.event == DEAL_ALERTS), settings)


async def _library_links(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """Each morning, for Annie, when a library link is broken or restricted (spec 33.14 and 33.15)."""
    from gtm.modules.sales_library.models import LibraryItemRecord, ProofPointRecord

    fired = 0
    for rule, day in await _due_rules(session, now, _r.event == LIBRARY_LINKS):
        rule.last_run_on = day
        items = (await session.scalars(select(LibraryItemRecord).where(LibraryItemRecord.removed_at.is_(None), LibraryItemRecord.link_ok.is_(False)))).all()
        proof = (await session.scalars(select(ProofPointRecord).where(ProofPointRecord.removed_at.is_(None), ProofPointRecord.link_ok.is_(False)))).all()
        lines = [f"{row.name} ({row.motion}): {row.link}" for row in items] + [f"{row.client}, {row.video_name}: {row.video_link}" for row in proof]
        if lines:
            fired += await service.fire(session, rule, {"dedupe": f"library-links:{day}", "tokens": {"count": str(len(lines)), "links": "\n".join(lines), "url": events.crm_url("/settings/sales-library")}}, settings, now)
    await session.commit()
    return fired


async def _feedback_roadmap(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """Mondays, for the approvers: what's on the feedback roadmap to pick from."""
    from gtm.modules.feedback import tell as feedback_tell

    fired = 0
    for rule, day in await _due_rules(session, now, _r.event == FEEDBACK_ROADMAP):
        rule.last_run_on = day
        fired += await feedback_tell.roadmap(session, rule, settings, day, now)
    await session.commit()
    return fired


async def _digests(session: AsyncSession, now: datetime) -> int:
    """Hold-for-a-digest rules: everything waiting goes as one message per channel and person."""
    sent = 0
    for rule, day in await _due_rules(session, now, _r.timing == "digest", _r.event.not_in([name for name, info in EVENTS.items() if info.scheduled])):
        rule.last_run_on = day
        waiting = (await session.scalars(select(_s).where(_s.rule_id == rule.id, _s.status == "waiting").order_by(_s.created_at))).all()
        groups: dict[tuple[str, tuple[str, ...]], list[NotificationSendRecord]] = {}
        for row in waiting:
            groups.setdefault((row.channel, tuple(row.recipients or []) if row.channel == "email" else ()), []).append(row)
        for (channel, people), rows in groups.items():
            count = len(rows)
            subject = f"{rule.name}: {count} {'update' if count == 1 else 'updates'}"
            body = DIGEST_SEPARATOR.join(row.body for row in rows)
            session.add(_s(
                id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel=channel, chat_space_id=rows[0].chat_space_id, recipients=list(people) or sorted({person for row in rows for person in row.recipients or []}),
                subject=subject if channel == "email" else None, body=body, html="<hr>".join(row.html or "" for row in rows) if channel == "email" else None, payload={}, status="pending", created_at=now,
            ))  # fmt: skip
            for row in rows:
                row.status = "in_digest"
            sent += 1
    await session.commit()
    return sent


async def _rework(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    """A batch of rework is ready once nothing in the section is still with Studio."""
    state = dict(settings.state or {})
    fired = 0
    for section in ("sales", "partner"):
        newest = await session.scalar(select(func.max(_a.resubmitted_at)).where(_a.section == section, _a.is_test.is_(False), _a.status == "resubmitted"))
        seen = state.get(f"rework:{section}")
        if newest is None or (seen and newest.isoformat() <= seen):
            continue
        if await session.scalar(select(_a.id).where(_a.section == section, _a.is_test.is_(False), _a.status == "rework_requested").limit(1)):
            continue
        told = await events.section_ready(session, section, "A rework batch has come back.", f"rework:{section}:{newest.isoformat()}", now)
        if told:
            state[f"rework:{section}"] = newest.isoformat()
            fired += told
    settings.state = state
    await session.commit()
    return fired


def _acted_on(row: NotificationSendRecord, deal: DealRecord | None, account: SourcingAccountRecord | None) -> bool:
    """Assigned, a next step, activity, or a snooze since the alert (spec 10.4)."""
    since = row.created_at
    if deal is not None:
        if str(deal.assigned_to_id or "") != str((row.payload or {}).get("owner_id") or ""):
            return True
        return any(moment is not None and moment > since for moment in (deal.next_step_updated_at, deal.last_activity_at))
    if account is not None:
        return account.status not in UNASSIGNED_STATUSES
    return False


async def _followups(session: AsyncSession, settings: NotificationSettingsRecord, now: datetime) -> int:
    rows = (await session.scalars(select(_s).where(_s.followup_due_at.is_not(None), _s.followup_due_at <= now, _s.status == "sent", _s.is_test.is_(False)).order_by(_s.followup_due_at).limit(50).with_for_update(skip_locked=True))).all()
    sent = 0
    for row in rows:
        row.followup_due_at = None
        payload = row.payload or {}
        rule = await session.get(_r, row.rule_id) if row.rule_id else None
        alert = await session.get(IntentAlertRecord, uuid.UUID(payload["alert_id"])) if payload.get("alert_id") else None
        if settings.paused or rule is None or not rule.enabled or alert is None or alert.status != "open" or (alert.snoozed_until and alert.snoozed_until > now.date()):
            continue
        deal = await session.get(DealRecord, alert.deal_id) if alert.deal_id else None
        account = await session.get(_a, alert.sourcing_account_id) if alert.sourcing_account_id else None
        if _acted_on(row, deal, account) or (deal is not None and deal.do_not_target):
            continue
        note = f"⏰ Nobody has acted on this in {rule.followup_hours} hours."
        people = [email for email in [payload.get("owner_email"), *notification_settings.clean_emails(settings.fallback_emails)] if email]
        unique = list(dict.fromkeys(people))
        if row.channel == "chat":
            mentions = " ".join(who.mention(email, settings) for email in unique)
            session.add(_s(id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel="chat", chat_space_id=row.chat_space_id, recipients=unique, body=f"{note}\n{row.body}\n{mentions}".strip(), payload={k: v for k, v in payload.items() if k == "alert_id"}, status="pending", created_at=now))
            sent += 1
        else:
            for email in unique:
                body = f"{note}\n\n{row.body}"
                session.add(_s(id=uuid.uuid4(), rule_id=rule.id, rule_name=rule.name, event=rule.event, channel="email", recipients=[email], subject=f"Still waiting: {row.subject}", body=body, html=render.email_html(body, None, None), payload={k: v for k, v in payload.items() if k == "alert_id"}, status="pending", created_at=now))
                sent += 1
    await session.commit()
    return sent


async def run_due(session: AsyncSession, now: datetime) -> Due:
    settings = await notification_settings.load(session)
    await session.commit()
    return Due(
        demos=await _demos(session, settings, now), backlog=await _backlog(session, settings, now), contacts_review=await _contacts_review(session, settings, now), capacity_short=await _capacity_short(session, settings, now), migration_summary=await _migration_summary(session, settings, now), training_outstanding=await _training_outstanding(session, settings, now), deal_day_review=await _deal_day_review(session, settings, now), deal_alerts=await _deal_alerts(session, settings, now), library_links=await _library_links(session, settings, now), feedback_roadmap=await _feedback_roadmap(session, settings, now), digests=await _digests(session, now), rework=await _rework(session, settings, now), followups=await _followups(session, settings, now),
    )  # fmt: skip
