"""One card for each Not a fit account that still has a campaign running (Rakesh, 10 Nov 2026).

Reps used to see a Needs you card for every person and every due step at such an account, again each day. Now the account has one card, every day, until the rep
pauses or holds it (Pause account on the card), and it goes as soon as they do. A rejected person or a finance title is still one card for that person: that is a
different decision. Nothing here writes anything.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import gone
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import fit_hold
from gtm.modules.outreach.hold_schemas import FitAccountView
from gtm.modules.outreach.holds import active as holds_active
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.platform import workspace

_d, _e = OutreachDraftRecord, EnrollmentRecord


async def for_rep(session: AsyncSession, rep: uuid.UUID, now: datetime) -> list[FitAccountView]:
    """The rep's running campaigns at accounts that must not be sent to, one view per account, the most people first."""
    rows = (await session.execute(
        select(_e.id, _e.contact_id, ProspectRecord.company_id).join(ProspectRecord, ProspectRecord.id == _e.contact_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
        .where(_e.sender_id == rep, _e.status == "active", workspace.mine(_e.workspace), SequenceRecord.reviewed.is_(True), ProspectRecord.company_id.is_not(None), _e.contact_id.not_in(gone.people()))
    )).all()  # fmt: skip
    if not rows:
        return []
    notes = await fit_hold.notes_for(session, [row[0] for row in rows])
    by_account: dict[uuid.UUID, list[tuple[uuid.UUID, uuid.UUID]]] = {}
    why: dict[uuid.UUID, str] = {}
    for enrollment_id, contact_id, company_id in rows:
        note = notes.get(enrollment_id)
        if fit_hold.is_account_level(note):
            by_account.setdefault(company_id, []).append((enrollment_id, contact_id))
            why.setdefault(company_id, fit_hold.reason(fit_hold.current(note) or note))
    if not by_account:
        return []
    # An account the rep already holds has been decided.
    decided = {company for company, holder in await holds_active(session, set(by_account), now.date()) if holder == rep}
    names = dict((await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_(set(by_account) - decided)))).tuples().all())
    waiting = dict((await session.execute(
        select(_d.account_company_id, func.count()).where(_d.enrollment_id.in_([enrollment for company in names for enrollment, _ in by_account[company]]), _d.status == "held", _d.reason_code == fit_hold.CODE).group_by(_d.account_company_id)
    )).tuples().all())  # fmt: skip
    views = [
        FitAccountView(company_id=company, company_name=names[company] or "This account", why=why[company], people=len({contact for _, contact in by_account[company]}), steps_waiting=waiting.get(company, 0))
        for company in names
    ]  # fmt: skip
    return sorted(views, key=lambda view: (-view.people, view.company_name))
