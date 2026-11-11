"""Counts over every prospect matching the filters, not just one page (split out of repo.py)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, and_, case, cast, false, func, or_, select
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.prospects import deciders, followups, lifecycle, zone_trust
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.prospects.repo import ProspectFilters, _activities, day_bounds, visible


async def summarize(session: AsyncSession, f: ProspectFilters) -> dict[str, int]:
    start, end = day_bounds(f.tz)
    # Calls per prospect, counted in one pass over the call rows (as repo.call_attempts does for one prospect: distinct calls since the
    # current SDR took them), not looked up again for each of thousands of prospects.
    who = aliased(P)
    calls_by = (
        select(who.id.label("contact_id"), func.count(func.distinct(func.coalesce(_activities.c.call_id, cast(_activities.c.id, String)))).label("n"))
        .select_from(_activities.join(who, who.id == _activities.c.contact_id))
        .where(_activities.c.type == "call", or_(who.sdr_assigned_at.is_(None), _activities.c.created_at >= who.sdr_assigned_at))
        .group_by(who.id)
        .subquery("calls_by")
    )
    sub = (
        visible(f)
        .outerjoin(calls_by, calls_by.c.contact_id == P.id)
        .with_only_columns(P.id, P.next_followup_at, P.email_open_count, P.email, P.prospect_status, (deciders.shows_to(f.viewer, P, A) if f.viewer is not None else P.prospect_status == deciders.WAITING).label("waiting_review"), zone_trust.unknown_sql(P).label("tz_unknown"), lifecycle.in_campaign().label("in_campaign"), func.coalesce(calls_by.c.n, 0).label("calls"),
                           lifecycle.ever_called().label("ever_called"), lifecycle.has_meeting().label("has_meeting"),
                           # Checked only where there's a follow-up: a met one isn't due or overdue.
                           case((P.next_followup_at.is_(None), false()), else_=followups.handled(P.__table__, datetime.utcnow())).label("followup_done"))
        .order_by(None)
        .subquery()
    )
    row = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(and_(sub.c.next_followup_at >= start, sub.c.next_followup_at < end, ~sub.c.followup_done)),
                func.count().filter(and_(sub.c.next_followup_at < start, ~sub.c.followup_done)),
                func.count().filter(~sub.c.ever_called),
                func.count().filter(sub.c.calls >= 3),
                func.count().filter(sub.c.has_meeting),
                func.count().filter(sub.c.email_open_count > 0),
                func.count().filter(or_(sub.c.email.is_(None), sub.c.email == "")),
                func.count().filter(sub.c.in_campaign),
                func.count().filter(sub.c.waiting_review),
                func.count().filter(sub.c.tz_unknown),
            ).select_from(sub)
        )
    ).one()
    keys = ("total", "followups_today", "overdue", "never_called", "called_3_plus", "meetings_booked", "emails_opened", "missing_email", "in_campaign", "waiting_review", "timezone_unknown")
    return dict(zip(keys, (int(value or 0) for value in row)))
