"""Calls with no number (P0, 4 Nov 2026). A call queue skips anyone with no usable number and offers Re-enrich: one lookup a person,
a provider credit each, and only when a rep clicks. A number found puts them back in the queue, as they can be called again.
None found, and they're in the "Phone number not found" queue for admins and the Head of Sales, until a number is added by
hand or a later lookup finds one. Worked out from the lookups themselves, so nothing is stored twice."""
from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospecting.models import EnrichmentRun
from gtm.modules.prospecting.schemas import PhoneLookup, PhoneNotFound
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserRecord

_p = ProspectRecord
# No number to dial: none on file, or the one there is known to be wrong.
NO_NUMBER = or_(func.coalesce(func.trim(_p.phone), "") == "", _p.phone_status == "invalid")
_STATES = {"queued": "looking", "running": "looking", "succeeded": "not_found", "failed": "failed"}


def _latest():
    """Each prospect's latest lookup."""
    run = EnrichmentRun
    return (
        select(run.prospect_id, run.status, run.finished_at, run.requested_by_id)
        .where(run.prospect_id.is_not(None))
        .distinct(run.prospect_id)
        .order_by(run.prospect_id, run.created_at.desc())
        .subquery()
    )


async def lookups(session: AsyncSession, prospect_ids: list[uuid.UUID]) -> list[PhoneLookup]:
    """For the people a call queue skipped: whether each was looked up, and what came of it. Anyone with a number is left out."""
    latest = _latest()
    rows = (await session.execute(
        select(_p.id, latest.c.status, latest.c.finished_at).outerjoin(latest, latest.c.prospect_id == _p.id).where(_p.id.in_(list(dict.fromkeys(prospect_ids))), NO_NUMBER)
    )).all()  # fmt: skip
    return [PhoneLookup(prospect_id=row.id, state=_STATES.get(row.status, "never") if row.status else "never", looked_up_at=row.finished_at) for row in rows]


async def not_found(session: AsyncSession, actor: Actor) -> list[PhoneNotFound]:
    """Everyone whose last lookup found no number, newest first. For admins and the Head of Sales."""
    if not actor.is_admin:
        raise Forbidden("The Phone number not found queue is for admins and the Head of Sales.")
    latest = _latest()
    ae, sdr, by = aliased(UserRecord), aliased(UserRecord), aliased(UserRecord)
    rows = (await session.execute(
        select(_p.id, _p.first_name, _p.last_name, _p.title, AccountRecord.id.label("account_id"), AccountRecord.name.label("account"), ae.name.label("ae"), sdr.name.label("sdr"), latest.c.finished_at, by.name.label("by"))
        .join(latest, latest.c.prospect_id == _p.id).outerjoin(AccountRecord, AccountRecord.id == _p.company_id)
        .outerjoin(ae, ae.id == _p.assigned_to_id).outerjoin(sdr, sdr.id == _p.sdr_id).outerjoin(by, by.id == latest.c.requested_by_id)
        .where(latest.c.status == "succeeded", NO_NUMBER, _p.do_not_contact.is_(False))
        .order_by(latest.c.finished_at.desc().nulls_last())
    )).all()  # fmt: skip
    return [
        PhoneNotFound(prospect_id=row.id, name=f"{row.first_name} {row.last_name}".strip(), title=row.title, account_id=row.account_id, account=row.account, ae=row.ae, sdr=row.sdr, looked_up_at=row.finished_at, looked_up_by=row.by)
        for row in rows
    ]
