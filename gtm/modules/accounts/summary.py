"""Counts over the filtered account list, for the chips above it.

Facet counts (intent, journey, touches, research, verdict, domain) leave out
their own filter, so a chip shows where a click would go instead of echoing
the filter back.
"""
from __future__ import annotations

from dataclasses import replace

from sqlalchemy import Select, and_, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.agents import HIGH_INTENT, LATEST_SCORE, LATEST_SOURCING
from gtm.modules.accounts.engagement import last_touch_subquery
from gtm.modules.accounts.facets import researched_expr, verdict_expr
from gtm.modules.accounts.intent import intent_score_subquery, journey_subquery
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.repo import AccountFilters, apply_filters, visible_accounts
from gtm.modules.accounts.vocabulary import ENGAGED_DISPOSITIONS, INTENT_HOT, INTENT_WARM, JOURNEY_STAGES, UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.timeline.pace import late_before
from gtm.modules.timeline.rollup import account_rollup
from gtm.platform.types import utc_now_naive

_contacts = table("contacts", column("company_id", UUID))


def _filtered(filters: AccountFilters) -> Select:
    return apply_filters(visible_accounts(), filters).order_by(None)


def _n(condition: ColumnElement) -> ColumnElement:
    return func.count().filter(condition)


async def _counts(session: AsyncSession, filters: AccountFilters, *columns: ColumnElement) -> list[int]:
    stmt = _filtered(filters).with_only_columns(*columns).select_from(AccountRecord)
    return [int(value or 0) for value in (await session.execute(stmt)).one()]


async def summarize(session: AsyncSession, filters: AccountFilters) -> dict:
    a = AccountRecord
    total, hot, warm, engaged, unenriched = await _counts(
        session,
        filters,
        func.count(),
        _n(a.icp_tier == "hot"),
        _n(a.icp_tier == "warm"),
        _n(func.lower(a.disposition).in_(ENGAGED_DISPOSITIONS)),
        _n(a.enriched_at.is_(None)),
    )
    prospects = await session.scalar(
        select(func.count()).select_from(_contacts).where(_contacts.c.company_id.in_(_filtered(filters).with_only_columns(a.id)))
    )
    [unresolved] = await _counts(session, replace(filters, domain_unresolved=None), _n(a.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX)))
    [researched] = await _counts(session, replace(filters, researched=None), _n(researched_expr()))
    verdict = verdict_expr()
    target, watch = await _counts(session, replace(filters, verdicts=()), _n(verdict == "target"), _n(verdict == "watch"))
    return {
        "total": total,
        "hot": hot,
        "warm": warm,
        "engaged": engaged,
        "unresolved_domains": unresolved,
        "unenriched": unenriched,
        "prospects": int(prospects or 0),
        "researched": researched,
        "target": target,
        "watch": watch,
        **await _recotap_counts(session, filters),
        **await _agent_counts(session, filters),
        **await _outreach_counts(session, filters),
    }


async def _outreach_counts(session: AsyncSession, filters: AccountFilters) -> dict:
    by_outreach = _filtered(replace(filters, outreach=None)).subquery()
    accounts = account_rollup(late_before(utc_now_naive())).subquery()
    late, on_time, none = (
        await session.execute(
            select(_n(accounts.c.status == "late"), _n(accounts.c.status.in_(("on_time", "not_started"))), _n(accounts.c.company_id.is_(None)))
            .select_from(by_outreach.outerjoin(accounts, accounts.c.company_id == by_outreach.c.id))
        )
    ).one()
    return {"outreach_late": int(late or 0), "outreach_on_time": int(on_time or 0), "outreach_none": int(none or 0)}


async def _agent_counts(session: AsyncSession, filters: AccountFilters) -> dict:
    by_fit = _filtered(replace(filters, fit=())).subquery()
    tier = LATEST_SOURCING.c.tier
    tier_a, tier_b = (
        await session.execute(select(_n(tier == "A"), _n(tier == "B")).select_from(by_fit.outerjoin(LATEST_SOURCING, LATEST_SOURCING.c.company_id == by_fit.c.id)))
    ).one()
    by_intent = _filtered(replace(filters, agent_intent=())).subquery()
    high = await session.scalar(
        select(_n(LATEST_SCORE.c.score >= HIGH_INTENT)).select_from(by_intent.outerjoin(LATEST_SCORE, LATEST_SCORE.c.domain == func.lower(by_intent.c.domain)))
    )
    return {"tier_a": int(tier_a or 0), "tier_b": int(tier_b or 0), "intent_high": int(high or 0)}


async def _recotap_counts(session: AsyncSession, filters: AccountFilters) -> dict:
    by_intent = _filtered(replace(filters, intent=())).subquery()
    score = intent_score_subquery(by_intent.c.id)
    hot, warm = (
        await session.execute(select(_n(score >= INTENT_HOT), _n(and_(score >= INTENT_WARM, score < INTENT_HOT))).select_from(by_intent))
    ).one()
    by_touch = _filtered(replace(filters, touched=None)).subquery()
    never = await session.scalar(select(func.count()).select_from(by_touch).where(last_touch_subquery(by_touch.c.id).is_(None)))
    by_stage = _filtered(replace(filters, journey=())).subquery()
    stage = journey_subquery(by_stage.c.id).label("stage")
    staged = dict((await session.execute(select(stage, func.count()).select_from(by_stage).group_by(stage))).all())
    return {
        "intent_hot": int(hot or 0),
        "intent_warm": int(warm or 0),
        "journey": [{"stage": name, "count": int(staged.get(name) or 0)} for name in JOURNEY_STAGES],
        "never_touched": int(never or 0),
    }
