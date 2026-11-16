"""The community numbers as metric keys (A7-2), for the Control panel's metric store and whoever binds a tile to them.

Keys (registered in marketing_plan.seed_tiles.METRIC_KEYS): ``community_answers_weekly`` and ``community_answers_verified_weekly`` are computed here from the community cards (a week's value is the
cards answered that week, and of those the ones a check found live); ``reddit_referral_sessions`` is supplied by M2's CF-3 sync into ``mp_metric_value`` and only read here. This module writes nothing,
syncs nothing and binds no tile.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.community_watch import answer_check
from gtm.modules.marketing_plan.metric_models import MetricValueRecord

ANSWERED, VERIFIED, REDDIT_REFERRALS = "community_answers_weekly", "community_answers_verified_weekly", "reddit_referral_sessions"
KEYS = (ANSWERED, VERIFIED, REDDIT_REFERRALS)


@dataclass
class WeekValue:
    key: str
    week_start: date
    value: float
    source: str


async def read(session: AsyncSession, weeks: int = 8) -> list[WeekValue]:
    """Per week, newest first: answered, verified (both from the cards) and Reddit referral sessions (the latest value the sync stored whose day falls in that week; none when it has not run)."""
    counts = (await answer_check.weekly_counts(session, weeks)).weeks
    out = [WeekValue(ANSWERED, w.week_start, float(w.answered), "community cards") for w in counts] + [WeekValue(VERIFIED, w.week_start, float(w.verified), "community cards, answer check") for w in counts]
    first = counts[-1].week_start
    rows = (await session.execute(select(MetricValueRecord).where(MetricValueRecord.metric_key == REDDIT_REFERRALS, MetricValueRecord.as_of >= first).order_by(MetricValueRecord.as_of, MetricValueRecord.created_at))).scalars()
    latest: dict[date, MetricValueRecord] = {}
    for row in rows:
        day = row.as_of.date()
        latest[day - timedelta(days=day.weekday())] = row  # the newest as_of in the week wins
    out += [WeekValue(REDDIT_REFERRALS, week, float(row.value), row.source) for week, row in sorted(latest.items(), reverse=True)]
    return out


async def has_referral_data(session: AsyncSession) -> bool:
    return bool(await session.scalar(select(func.count()).select_from(MetricValueRecord).where(MetricValueRecord.metric_key == REDDIT_REFERRALS)))
