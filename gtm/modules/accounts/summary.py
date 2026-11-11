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


MAX_IDS = 20_000


class _Scope:
    """The accounts a set of filters finds, worked out once. Evaluating the list's own filter (the workspace, partner and status rules) took about
    100 ms, and every count in the summary paid it again (Data, 12 Nov: seven statements, 1.3 s). Here it is read once per distinct set of filters
    as a list of ids, and every count after that is over those ids. The same accounts, so the same numbers."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self._known: list[tuple[AccountFilters, list | None]] = []

    async def ids(self, filters: AccountFilters) -> list | None:
        """The ids, or None when there are too many to carry about (then the counts run the filter themselves, as before)."""
        for kept, ids in self._known:
            if kept == filters:
                return ids
        found = list((await self.session.scalars(_filtered(filters).with_only_columns(AccountRecord.id).limit(MAX_IDS + 1))).all())
        ids = found if len(found) <= MAX_IDS else None
        self._known.append((filters, ids))
        return ids

    async def accounts(self, filters: AccountFilters) -> Select:
        ids = await self.ids(filters)
        return _filtered(filters) if ids is None else select(AccountRecord).where(AccountRecord.id.in_(ids))


async def _counts(scope: _Scope, filters: AccountFilters, *columns: ColumnElement) -> list[int]:
    stmt = (await scope.accounts(filters)).with_only_columns(*columns).select_from(AccountRecord)
    return [int(value or 0) for value in (await scope.session.execute(stmt)).one()]


async def _batched(scope: _Scope, wanted: list[tuple[AccountFilters, dict[str, ColumnElement]]]) -> dict[str, int]:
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
        found.update(zip(columns, await _counts(scope, filters, *columns.values())))
    return found


async def summarize(session: AsyncSession, filters: AccountFilters) -> dict:
    a = AccountRecord
    verdict = verdict_expr()
    score = intent_score_subquery(a.id)
    scope = _Scope(session)
    got = await _batched(
        scope,
        [
            (filters, {"total": func.count(), "hot": _n(a.icp_tier == "hot"), "warm": _n(a.icp_tier == "warm"), "engaged": _n(func.lower(a.disposition).in_(ENGAGED_DISPOSITIONS)), "unenriched": _n(a.enriched_at.is_(None))}),
            (replace(filters, domain_unresolved=None), {"unresolved": _n(a.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX))}),
            (replace(filters, researched=None), {"researched": _n(researched_expr())}),
            (replace(filters, verdicts=()), {"target": _n(verdict == "target"), "watch": _n(verdict == "watch")}),
            (replace(filters, intent=()), {"intent_hot": _n(score >= INTENT_HOT), "intent_warm": _n(and_(score >= INTENT_WARM, score < INTENT_HOT))}),
            (replace(filters, touched=None), {"never": _n(last_touch_subquery(a.id).is_(None))}),
        ],
    )
    ids = await scope.ids(filters)
    prospects = await session.scalar(
        select(func.count()).select_from(_contacts).where(_contacts.c.company_id.in_(ids if ids is not None else _filtered(filters).with_only_columns(a.id)))
    )
    by_stage = (await scope.accounts(replace(filters, journey=()))).subquery()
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
        **await _agent_counts(scope, filters),
        **await _outreach_counts(scope, filters),
    }


async def _outreach_counts(scope: _Scope, filters: AccountFilters) -> dict:
    wanted = replace(filters, outreach=None)
    by_outreach = (await scope.accounts(wanted)).subquery()
    ids = await scope.ids(wanted)
    accounts = account_rollup(late_before(utc_now_naive()), ids).subquery()  # only these accounts' campaigns are worked out
    late, on_time, none = (
        await scope.session.execute(
            select(_n(accounts.c.status == "late"), _n(accounts.c.status.in_(("on_time", "not_started"))), _n(accounts.c.company_id.is_(None)))
            .select_from(by_outreach.outerjoin(accounts, accounts.c.company_id == by_outreach.c.id))
        )
    ).one()
    return {"outreach_late": int(late or 0), "outreach_on_time": int(on_time or 0), "outreach_none": int(none or 0)}


async def _agent_counts(scope: _Scope, filters: AccountFilters) -> dict:
    session = scope.session
    by_fit = (await scope.accounts(replace(filters, fit=()))).subquery()
    tier = LATEST_SOURCING.c.tier
    tier_a, tier_b = (
        await session.execute(select(_n(tier == "A"), _n(tier == "B")).select_from(by_fit.outerjoin(LATEST_SOURCING, LATEST_SOURCING.c.company_id == by_fit.c.id)))
    ).one()
    by_intent = (await scope.accounts(replace(filters, agent_intent=()))).subquery()
    high = await session.scalar(
        select(_n(LATEST_SCORE.c.score >= HIGH_INTENT)).select_from(by_intent.outerjoin(LATEST_SCORE, LATEST_SCORE.c.domain == func.lower(by_intent.c.domain)))
    )
    return {"tier_a": int(tier_a or 0), "tier_b": int(tier_b or 0), "intent_high": int(high or 0)}
