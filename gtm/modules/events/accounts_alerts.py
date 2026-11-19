"""The unowned-accounts alert (rule ``event_accounts_unowned``): an event is close and some company on its list has nobody to work it.

How close is an event setting (``unowned_alert_weeks``, four by default), not a number in code. A company counts as owned when it has an AE or an SDR,
the event's own choice first, else the account's. A company that isn't tied to an account yet has neither, so it counts until someone matches or assigns it.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.alerts.schemas import Alert
from gtm.modules.events import accounts_service as service
from gtm.modules.events.accounts_models import EventAccountRecord as EA
from gtm.modules.events.models import EventRecord
from gtm.platform import workspace

KIND = "event_accounts_unowned"


def _week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def _ids(values: Any) -> list[uuid.UUID]:
    out = []
    for value in values or []:
        try:
            out.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    return out


async def unowned_counts(session: Any, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """How many companies on each event's list have no AE and no SDR."""
    if not event_ids:
        return {}
    rows = (await session.execute(
        select(EA.event_id, func.count()).select_from(EA).outerjoin(AccountRecord, AccountRecord.id == EA.account_id)
        .where(EA.event_id.in_(event_ids), EA.review_state == "approved", workspace.mine(EA.workspace, session), func.coalesce(EA.owner_ae_id, AccountRecord.assigned_to_id).is_(None), func.coalesce(EA.owner_sdr_id, AccountRecord.sdr_id).is_(None))
        .group_by(EA.event_id)
    )).all()  # fmt: skip
    return dict(rows)


async def event_accounts_unowned(run: Any, s: dict[str, Any]) -> list[Alert]:
    session = run.session
    weeks = (await service.settings_of(session)).unowned_alert_weeks
    today = run.now.date()
    events = (await session.scalars(select(EventRecord).where(EventRecord.date_start >= today, EventRecord.date_start <= today + timedelta(weeks=weeks)).order_by(EventRecord.date_start))).all()
    counts = await unowned_counts(session, [e.id for e in events])
    out: list[Alert] = []
    for event in events:
        n = counts.get(event.id, 0)
        if not n:
            continue
        who = [u for u in dict.fromkeys([*(event.beacon_people or []), *_ids(s.get("notify"))]) if u in run.active]
        body = f"{n} compan{'y' if n == 1 else 'ies'} on its account list ha{'s' if n == 1 else 've'} no AE or SDR. {event.name} starts {event.date_start:%d %b}; give each an owner so no account goes uncovered."
        out += [Alert(user, KIND, f"{event.name}: {n} unowned account{'' if n == 1 else 's'}", body, f"alert:event_unowned:{event.id}:{_week(today)}", {"url": f"/events/{event.id}?tab=accounts"}) for user in who]
    return out
