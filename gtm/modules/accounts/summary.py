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


async def _batched(session: AsyncSession, wanted: list[tuple[AccountFilters, dict[str, ColumnElement]]]) -> dict[str, int]:
    """Each count is wanted under its own filters (a facet leaves out its own). Counts under the same filters, which is all of them while
    no facet is picked, are asked of the database together, so the filtered list isn't worked out again for each one. The numbers are the same."""
    groups: list[tuple[AccountFilters, dict[str, ColumnElement]]] = []
    for filters, columns in wanted:
        for kept, together in groups:
            if kept == filters:
                together.update(columns)
                break
        else:
            groups.append((filters, dict(columns)))
    found: dict[str, int] = {}
    for filters, columns in groups:
        found.update(zip(columns, await _counts(session, filters, *columns.values())))
    return found


async def summarize(session: AsyncSession, filters: AccountFilters) -> dict:
    a = AccountRecord
    verdict = verdict_expr()
    score = intent_score_subquery(a.id)
    got = await _batched(
        session,
        [
            (filters, {"total": func.count(), "hot": _n(a.icp_tier == "hot"), "warm": _n(a.icp_tier == "warm"), "engaged": _n(func.lower(a.disposition).in_(ENGAGED_DISPOSITIONS)), "unenriched": _n(a.enriched_at.is_(None))}),
            (replace(filters, domain_unresolved=None), {"unresolved": _n(a.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX))}),
            (replace(filters, researched=None), {"researched": _n(researched_expr())}),
            (replace(filters, verdicts=()), {"target": _n(verdict == "target"), "watch": _n(verdict == "watch")}),
            (replace(filters, intent=()), {"intent_hot": _n(score >= INTENT_HOT), "intent_warm": _n(and_(score >= INTENT_WARM, score < INTENT_HOT))}),
            (replace(filters, touched=None), {"never": _n(last_touch_subquery(a.id).is_(None))}),
        ],
    )
    prospects = await session.scalar(
        select(func.count()).select_from(_contacts).where(_contacts.c.company_id.in_(_filtered(filters).with_only_columns(a.id)))
    )
    by_stage = _filtered(replace(filters, journey=())).subquery()
    stage = journey_subquery(by_stage.c.id).label("stage")
    staged = dict((await session.execute(select(stage, func.count()).select_from(by_stage).group_by(stage))).all())
    return {
        "total": got["total"],
        "hot": got["hot"],
        "warm": got["warm"],
        "engaged": got["engaged"],
        "unresolved_domains": got["unresolved"],
        "unenriched": got["unenriched"],
        "prospects": int(prospects or 0),
        "researched": got["researched"],
        "target": got["target"],
        "watch": got["watch"],
        "intent_hot": got["intent_hot"],
        "intent_warm": got["intent_warm"],
        "journey": [{"stage": name, "count": int(staged.get(name) or 0)} for name in JOURNEY_STAGES],
        "never_touched": got["never"],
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
