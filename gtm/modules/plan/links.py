"""The meetings and deals behind a Quota figure, for the Meetings and Deals pages to filter by.

A link carries the kind of figure, whose it is and the period; this resolves it with the same functions the scorecard uses
(``lists``), so the page lists exactly what the figure counts. Someone else's figures are for those who may see their scorecards.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.window import midnight
from gtm.modules.plan import ae, lists, service
from gtm.modules.plan.calendar import fiscal_year_of, next_quarter, quarter_of
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable


def _allowed(actor: Actor, user_id: uuid.UUID | None, team: bool = False) -> uuid.UUID:
    """Your own figures; anyone else's, or the team's, need the right to see every scorecard."""
    if (team or (user_id is not None and user_id != actor.user_id)) and not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see other people's scorecards.")
    return user_id or actor.user_id


@dataclass(frozen=True)
class MeetingList:
    ids: set[uuid.UUID]
    points: int | None = None  # for an SDR's points lists: what the meetings add up to


async def meeting_list(session: AsyncSession, actor: Actor, kind: str, user_id: uuid.UUID | None, period: str, on: date | None) -> MeetingList:
    if kind not in lists.MEETING_KINDS:
        raise Unprocessable(f"Unknown plan list: {kind}.")
    team = kind in lists.TEAM_MEETINGS
    who = _allowed(actor, user_id, team)
    ctx, since = await service.context(session, on)
    day = on or ctx.today
    span = service.span_of(ctx, day, period)
    if kind in lists.HELD_MEETINGS:
        held = (await ae.follow_ups(session, ctx.settings, midnight(span.start, ctx.tz), midnight(span.end + timedelta(days=1), ctx.tz))).get(who, ae.Held())
        return MeetingList(set(held.roi_ids if kind == "roi_review" else held.ids))
    meetings = await service.first_meetings(session, ctx, since)
    if team:
        return MeetingList({m.meeting_id for m in lists.team_meetings(kind, meetings)})
    picked = lists.sdr_meetings(kind, meetings, who, span, ctx) if kind in lists.SDR_MEETINGS else lists.ae_meetings(kind, meetings, who, span, ctx)
    return MeetingList({m.meeting_id for m in picked}, lists.points_of(kind, picked, ctx.settings))


async def meeting_ids(session: AsyncSession, actor: Actor, kind: str, user_id: uuid.UUID | None, period: str, on: date | None) -> set[uuid.UUID]:
    return (await meeting_list(session, actor, kind, user_id, period, on)).ids


async def deal_ids(session: AsyncSession, actor: Actor, kind: str, user_id: uuid.UUID | None, period: str, on: date | None) -> set[uuid.UUID]:
    if kind not in lists.DEAL_KINDS:
        raise Unprocessable(f"Unknown plan list: {kind}.")
    who = _allowed(actor, user_id)
    ctx, _ = await service.context(session, on)
    day = on or ctx.today
    start_month = ctx.settings.fiscal_year_start_month
    if kind in ("won", "won_no_amount"):
        quarter = quarter_of(day, start_month)[1]
        won = (await ae.won_deals(session, ctx.settings, fiscal_year_of(day, start_month))).get(who, [])
        return {w.id for w in (lists.won_deals(won, quarter) if kind == "won" else lists.won_without_amount(won, quarter))}
    span = service.span_of(ctx, day, period)
    open_rows, new_rows = await ae.pipeline_rows(session, ctx.settings, midnight(span.start, ctx.tz), midnight(span.end + timedelta(days=1), ctx.tz))
    if kind == "new_qualified":
        return {deal for owner, deal, _ in new_rows if owner == who}
    if kind == "open_qualified":
        return {deal for owner, deal, _, _ in open_rows if owner == who}
    this_quarter, upcoming = quarter_of(day, start_month)[1], next_quarter(day, start_month)[1]
    bucket = kind.removeprefix("pipeline_")
    return {deal for owner, deal, _, close in open_rows if owner == who and lists.pipeline_bucket(close, this_quarter, upcoming) == bucket}
