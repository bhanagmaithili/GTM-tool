"""The Start campaign task for partner accounts that never went through Assign AE (partner import, a partner AE set by hand).

campaign.on_assigned only runs when sourcing or the older backlog hands an account to a rep, so an account whose partner row was written some other
way never gets the card. This sweep adds it, the same task with the same key, so the two can never both exist (system_tasks.add keeps one open task per key).

An account gets a task when it has a Partnerships row with an active AE, nobody in Sales (no sales AE or SDR), is not deleted, merged or Not a fit /
Do not contact, and has at least one ready person (not Do not contact) who isn't in a campaign. It is asked for once per account and AE: if a task with
that key exists in any state, a closed one included, it isn't raised again, so a rep's dismissal (or starting only some people) stands. Closing is
campaign.close_done's, when everyone ready is in the rep's campaign. Two reads and one batch of tasks per tick, at most CAP accounts. Never raises."""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import String, and_, cast, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.outreach import system_tasks
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.outreach.vocabulary import START_ACTION
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.platform.identity import UserRecord

log = logging.getLogger(__name__)
CAP = 200
_p, _e, _w, _a = ProspectRecord, EnrollmentRecord, CompanyWorkspaceRecord, AccountRecord


def key_for(company_id, ae_id) -> str:
    return f"start_campaign:{company_id}:{ae_id}"


async def sweep(session: AsyncSession, now: datetime) -> int:
    """Add the missing Start tasks. Returns how many were added. Never raises: the minute's other work goes on."""
    try:
        async with session.begin_nested():
            added = await _sweep(session, now)
    except Exception:  # noqa: BLE001
        log.exception("couldn't add the partner Start campaign tasks")
        return 0
    if added:
        await session.commit()
    return added


def _unstarted():
    """A ready person who can be contacted and isn't in any open campaign."""
    in_campaign = exists().where(_e.contact_id == _p.id, _e.status.in_(OPEN_ENROLLMENT))
    return and_(_p.prospect_status == "ready", _p.do_not_contact.is_(False), ~in_campaign)


async def _sweep(session: AsyncSession, now: datetime) -> int:
    key = func.concat("start_campaign:", cast(_w.company_id, String), ":", cast(_w.ae_id, String))
    asked = exists().where(tasks.c.system_key == key)
    found = (await session.execute(
        select(_w.company_id, _w.ae_id, _a.name).join(_a, _a.id == _w.company_id).join(UserRecord, UserRecord.id == _w.ae_id)
        .where(_w.workspace == "partner", _w.ae_id.is_not(None), UserRecord.is_active.is_(True), _w.status.not_in(("not_a_fit", "dnd")) | _w.status.is_(None),
               _a.assigned_to_id.is_(None), _a.sdr_id.is_(None), _a.deleted_at.is_(None), _a.merged_into_id.is_(None), _a.account_status.is_distinct_from(not_a_fit.STATUS),
               exists().where(_p.company_id == _a.id, _unstarted()), ~asked)
        .order_by(_w.created_at).limit(CAP)
    )).all()  # fmt: skip
    if not found:
        return 0
    people: dict = {}
    for person in (await session.scalars(select(_p).where(_p.company_id.in_([row.company_id for row in found]), _unstarted()).order_by(_p.rank.asc().nulls_last()))).all():
        people.setdefault(person.company_id, []).append(person)
    added = 0
    for company_id, ae_id, name in found:
        ready = people.get(company_id, [])
        made = await system_tasks.add(
            session, action=START_ACTION, title=f"Start campaign for {name}", description="\n".join(f"{p.name}{f' ({p.title})' if p.title else ''}" for p in ready) or "No ready contacts yet.", entity_type="company",
            entity_id=company_id, assigned_to=ae_id, payload={}, system_key=key_for(company_id, ae_id), now=now, of="partner",
        )  # fmt: skip
        added += made is not None
    return added
