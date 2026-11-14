"""Starting and finishing campaigns (spec 21.4 and 21.8): a task when an account's assigned, a queue when the day's full, and a choice at the end."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import capacity, fit_hold, settings as outreach_settings_module
from gtm.modules.outreach import system_tasks
from gtm.modules.outreach.schemas import CampaignStart, FinishedCampaign, StartCampaign, StartContact, StartResult, TemplateOption
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.outreach.vocabulary import FINISHED_ACTION, REENROLL_AFTER_DAYS, START_ACTION, TASK_SOURCE
from gtm.modules.prospects.ceo import is_ceo
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, enroll, rules
from gtm.modules.sequences import holds as account_holds
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable

_e = EnrollmentRecord
_p = ProspectRecord
_PRESELECTED = frozenset({"economic_buyer", "champion"})


async def on_assigned(session: AsyncSession, row: SourcingAccountRecord, now: datetime) -> None:
    """One task for the rep the account's just gone to. It lists who's ready, and they choose who starts. A partner row
    has gone to its partner AE, and the task is Partnerships' (46.4)."""
    if row.company_id is None or row.assigned_ae_id is None:
        return
    people = (await session.scalars(select(_p).where(_p.company_id == row.company_id, _p.prospect_status == "ready", _p.do_not_contact.is_(False)).order_by(_p.rank.asc().nulls_last()))).all()
    await system_tasks.add(
        session, action=START_ACTION, title=f"Start campaign for {row.company_name}", description="\n".join(f"{person.name}{f' ({person.title})' if person.title else ''}" for person in people) or "No ready contacts yet.", entity_type="company",
        entity_id=row.company_id, assigned_to=row.assigned_ae_id, payload={"sourcing_account_id": str(row.id)}, system_key=f"start_campaign:{row.company_id}:{row.assigned_ae_id}", now=now, of=row.section if row.section == "partner" else "sales",
    )  # fmt: skip


async def _open_tasks(session: AsyncSession, rep_id: uuid.UUID, action: str) -> list:
    return list((await session.execute(select(tasks).where(tasks.c.source == TASK_SOURCE, tasks.c.status == "open", tasks.c.recommended_action == action, tasks.c.assigned_to_id == rep_id, workspace.mine(tasks.c.workspace)).order_by(tasks.c.created_at))).all())


async def starts_for(session: AsyncSession, actor: Actor, rep_id: uuid.UUID) -> tuple[list[CampaignStart], int]:
    """The accounts with someone who can start now, and how many more have nobody ready yet. A card with nothing to do isn't shown (5 Nov 2026):
    its task stays open, so it comes back when prospecting finds people, and it closes once everyone ready is in a campaign (close_done)."""
    rows = await _open_tasks(session, rep_id, START_ACTION)
    if not rows:
        return [], 0
    template = await outreach_settings_module.default_sequence(session, actor)
    templates = await outreach_settings_module.reviewed_templates(session, actor)
    conf = await engine.settings(session)
    found, waiting = [], 0
    for task in rows:
        company = await session.get(AccountRecord, task.entity_id)
        if company is None:
            continue
        people = (await session.scalars(select(_p).where(_p.company_id == company.id, _p.prospect_status == "ready").order_by(_p.rank.asc().nulls_last(), func.lower(_p.first_name)))).all()
        if not people:
            waiting += 1
            continue
        checks = {check.prospect_id: check for check in await rules.checks(session, actor_id=actor.user_id, is_admin=actor.is_admin, prospect_ids=[person.id for person in people], emails=False, settings=conf, reviewed=True)} if people else {}
        if not any(checks[person.id].ok for person in people):
            continue
        found.append(CampaignStart(
            task_id=task.id, company_id=company.id, company_name=company.name, template=TemplateOption(id=template.id, name=template.name), templates=templates,
            contacts=[
                StartContact(id=person.id, name=person.name, title=person.title, buying_role=person.buying_role, ticked=checks[person.id].ok and not checks[person.id].customer and person.buying_role in _PRESELECTED and not is_ceo(person.title), ok=checks[person.id].ok, reason=checks[person.id].reason, note=checks[person.id].note)
                for person in people
            ],
        ))  # fmt: skip
    return found, waiting


async def close_done(session: AsyncSession, now: datetime) -> int:
    """A start card whose ready people are all in a campaign now has nothing left to start: it closes (Monday drafts and reps start people too)."""
    closed = 0
    for task in (await session.execute(select(tasks).where(tasks.c.source == TASK_SOURCE, tasks.c.status == "open", tasks.c.recommended_action == START_ACTION))).all():
        ready = (await session.scalars(select(_p.id).where(_p.company_id == task.entity_id, _p.prospect_status == "ready"))).all()
        if not ready:
            continue
        # In this rep's own campaign: someone else's doesn't finish their card.
        # And in this card's own workspace: a Sales campaign to a shared company's people doesn't finish a Partnerships card, nor the reverse (A7, 14 Nov).
        joined = set((await session.scalars(select(_e.contact_id).where(_e.contact_id.in_(ready), _e.sender_id == task.assigned_to_id, _e.status.in_(OPEN_ENROLLMENT), _e.workspace == task.workspace))).all())
        if joined >= set(ready):
            await system_tasks.close(session, now=now, status="completed", task_id=task.id)
            closed += 1
    if closed:
        await session.commit()
    return closed


async def finished_for(session: AsyncSession, rep_id: uuid.UUID) -> list[FinishedCampaign]:
    found = []
    for task in await _open_tasks(session, rep_id, FINISHED_ACTION):
        contact = await session.get(_p, task.entity_id)
        if contact is None:
            continue
        company = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
        found.append(FinishedCampaign(task_id=task.id, contact_id=contact.id, contact_name=contact.name, company_name=company.name if company else None))
    return found


async def _task_for(session: AsyncSession, actor: Actor, task_id: uuid.UUID, action: str):
    task = (await session.execute(select(tasks).where(tasks.c.id == task_id, tasks.c.source == TASK_SOURCE, tasks.c.recommended_action == action, tasks.c.status == "open"))).first()
    if task is None:
        raise NotFound("That's already been dealt with.")
    if not actor.is_admin and task.assigned_to_id != actor.user_id:
        raise Forbidden("This is someone else's to decide.")
    return task


async def start(session: AsyncSession, actor: Actor, task_id: uuid.UUID, body: StartCampaign, now: datetime) -> StartResult:
    task = await _task_for(session, actor, task_id, START_ACTION)
    sequence_id = body.sequence_id or (await outreach_settings_module.default_sequence(session, actor)).id
    sequence = await session.get(SequenceRecord, sequence_id)
    if sequence is None or not sequence.reviewed:
        raise Unprocessable("Pick a reviewed sequence.")
    result = await enroll.enroll(session, actor, sequence_id, EnrollIn(prospect_ids=body.contact_ids))
    if not result.enrolled and not result.queued:
        raise Unprocessable(" ".join(f"{item.name}: {item.reason}" for item in result.skipped[:3]) or "Nobody could join.")
    await system_tasks.close(session, now=now, status="completed", task_id=task.id)
    await session.commit()
    return StartResult(enrolled=result.enrolled, queued=result.queued, skipped=[f"{item.name}: {item.reason}" for item in result.skipped])


async def dismiss_start(session: AsyncSession, actor: Actor, task_id: uuid.UUID, now: datetime) -> None:
    task = await _task_for(session, actor, task_id, START_ACTION)
    await system_tasks.close(session, now=now, status="dismissed", task_id=task.id)
    await session.commit()


async def decide_finished(session: AsyncSession, actor: Actor, task_id: uuid.UUID, choice: str, now: datetime) -> None:
    """Nurture brings them back to the same campaign in 90 days, by itself. Close leaves it there."""
    task = await _task_for(session, actor, task_id, FINISHED_ACTION)
    if choice == "nurture":
        payload = task.action_payload if isinstance(task.action_payload, dict) else {}
        sequence = await session.get(SequenceRecord, uuid.UUID(str(payload.get("sequence_id"))))
        contact = await session.get(_p, task.entity_id)
        if sequence is None or sequence.current_version_id is None or contact is None:
            raise Unprocessable("That campaign isn't there any more.")
        # Their campaign with someone else doesn't stop this rep's coming back (Rakesh, 6 Nov 2026): only one of this rep's own would.
        if not await session.scalar(select(_e.id).where(_e.contact_id == contact.id, _e.sender_id == (task.assigned_to_id or actor.user_id), _e.status.in_(("active", "paused", "queued"))).limit(1)):
            account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
            session.add(_e(
                id=uuid.uuid4(), contact_id=contact.id, sequence_id=sequence.id, version_id=sequence.current_version_id, enrolled_by=actor.user_id, sender_id=task.assigned_to_id or actor.user_id, enrolled_at=now, current_step=0, status="queued",
                start_after=now + timedelta(days=REENROLL_AFTER_DAYS), start_reason="nurture", timezone=capacity.timezone_for(contact, account),
            ))  # fmt: skip
    await system_tasks.close(session, now=now, status="completed", task_id=task.id)
    await session.commit()


PAGE = 200
SCANNED_PER_REP = 2000  # held rows at the front of a rep's line are stepped over, but a minute's work stays bounded


async def release_queued(session: AsyncSession, now: datetime) -> int:
    """People waiting start in the order they were added, as each rep's day has room. Follow-ups already took theirs.
    Each rep's line is worked on its own: one rep's full day, held people or thousands waiting never crowd another rep's out of the minute's turn."""
    waiting = (select(_e).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
               .where(_e.status == "queued", SequenceRecord.status == "active", (_e.start_after.is_(None)) | (_e.start_after <= now)))  # fmt: skip
    senders = (await session.execute(select(_e.sender_id, func.min(_e.enrolled_at)).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
                                     .where(_e.status == "queued", SequenceRecord.status == "active", (_e.start_after.is_(None)) | (_e.start_after <= now), _e.sender_id.is_not(None))
                                     .group_by(_e.sender_id).order_by(func.min(_e.enrolled_at)))).all()  # fmt: skip
    if not senders:
        await session.commit()
        return 0
    conf = await engine.settings(session)
    released = 0
    for sender_id, _oldest in senders:
        if await capacity.room_today(session, sender_id, conf, now) <= 0:
            continue
        released += await _release_for(session, waiting, sender_id, conf, now)
        await session.commit()
    await session.commit()
    return released


async def _release_for(session: AsyncSession, waiting: Any, sender_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> int:
    """One rep's line, oldest first, until their day is full. A Not a fit account, a rejected person or an account on hold waits, and its slot goes to the next:
    starting it would only make held steps. It's never ended for the rep, and it starts as usual once that's undone (fit_hold, outreach/holds.py)."""
    released, scanned, after = 0, 0, None
    while scanned < SCANNED_PER_REP:
        query = waiting.where(_e.sender_id == sender_id)
        if after is not None:
            query = query.where(tuple_(_e.enrolled_at, _e.id) > after)
        rows = (await session.scalars(query.order_by(_e.enrolled_at, _e.id).limit(PAGE).with_for_update(of=_e, skip_locked=True))).all()
        if not rows:
            break
        scanned += len(rows)
        after = (rows[-1].enrolled_at, rows[-1].id)
        held = await fit_hold.notes_for(session, [enrollment.id for enrollment in rows])
        company_of = dict((await session.execute(select(_p.id, _p.company_id).where(_p.id.in_({enrollment.contact_id for enrollment in rows})))).tuples().all())
        on_hold = await account_holds.active(session, set(company_of.values()), now.date())
        for enrollment in rows:
            if enrollment.id in held or account_holds.on(on_hold, company_of.get(enrollment.contact_id)) is not None:
                continue
            if await capacity.room_today(session, sender_id, conf, now) <= 0:
                return released
            if (reason := await rules.stop_now(session, enrollment, conf)) is not None:
                enrollment.status = "active"
                await engine.end(session, enrollment, reason, now=now)
                continue
            enrollment.status, enrollment.enrolled_at, enrollment.start_after = "active", now, None
            await session.flush()
            await engine.schedule_next(session, enrollment, after=0, base=now, conf=conf)
            released += 1
    return released
