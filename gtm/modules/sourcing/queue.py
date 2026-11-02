"""Reading the research queues: the list with its filters and order, each section's overview, and the run log."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentScoreRecord
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing import derive, review
from gtm.modules.sourcing.derive import NEGATIVE_SIGNALS, signal_lists
from gtm.modules.sourcing import runs as sourcing_runs
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.known import add_months
from gtm.modules.sourcing.queue_fields import text_list
from gtm.modules.sourcing.models import ReviewCommentRecord, SourcingAccountRecord, StudioRunRecord
from gtm.modules.sourcing.schemas import GateDelivery, HealthIssue, MotionOverview, QueueFacets, QueueRow, QueueSort, ReviewComment, RunRead, SectionOverview, SourcedAccountDetail
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES, AGENCY_REVIEW, MOTION_LABELS, OPEN_STATUSES, RESEARCH_REQUEST, SECTION_LABELS, SECTION_OF, SHOWN_STATUSES, TEST_RUN_DEFAULTS
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

MAX_EXPORT = 5_000
_a = SourcingAccountRecord


@dataclass(frozen=True)
class QueueFilters:
    section: str
    motion: str | None = None
    statuses: tuple[str, ...] = SHOWN_STATUSES
    verdict: str | None = None
    tier: str | None = None
    fit_type: str | None = None
    confidence: str | None = None
    money_band: str | None = None
    ownership: str | None = None
    region: str | None = None
    categories: tuple[str, ...] = ()
    negative: str | None = None
    min_icp_fit: int | None = None
    min_intent: int | None = None
    min_revenue_usd: float | None = None
    min_funding_usd: float | None = None
    round_within_months: int | None = None
    min_impl_months: float | None = None
    ps_hiring: bool = False
    has_past_context: bool = False
    source: str | None = None
    round: int | None = None
    show_test: bool = False
    q: str | None = None


def _str(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _number(value: Any) -> float | None:
    return float(value) if value is not None else None


def _band(row: SourcingAccountRecord) -> str | None:
    return derive.money_band(row.revenue_best_usd, row.funding_total_usd, row.money_band)


def _bar_met(row: SourcingAccountRecord) -> bool | None:
    if _band(row) == row.money_band or (row.revenue_best_usd is None and row.funding_total_usd is None):
        return row.money_bar_met
    return _band(row) != derive.BELOW_BAND


def row_fields(row: SourcingAccountRecord) -> dict[str, Any]:
    research = row.research if isinstance(row.research, dict) else {}
    careers = research.get("careers") if isinstance(research.get("careers"), dict) else {}
    ps_team = research.get("ps_team") if isinstance(research.get("ps_team"), dict) else {}
    negative = signal_lists(research, "negative_signals", NEGATIVE_SIGNALS)
    return {
        "id": row.id, "section": row.section, "motion": row.motion, "domain": row.domain, "company_name": row.company_name, "company_id": row.company_id,
        "status": row.status, "verdict": row.verdict, "tier": row.tier, "icp_fit": row.icp_fit, "intent": row.intent, "confidence": row.confidence,
        "lead_package": row.lead_package, "source_id": row.source_id, "channel": row.channel, "exa_fallback": row.exa_fallback,
        "possible_duplicate": row.possible_duplicate, "duplicate_of_id": row.duplicate_of_id, "duplicate_of_name": row.duplicate_of_name,
        "is_test": row.is_test, "returning": bool(row.past_context), "run_id": row.run_id, "routing_notes": row.routing_notes or [],
        "hq": row.hq, "region": row.region, "category": row.category, "core_sor": row.core_sor, "fit_type": row.fit_type, "money_band": _band(row), "money_bar_met": _bar_met(row), "revenue_disagrees": derive.sources_disagree(research.get("revenue_metrics")),
        "revenue_best_usd": _number(row.revenue_best_usd), "revenue_best_value": row.revenue_best_value, "revenue_best_source": row.revenue_best_source, "revenue_source_count": row.revenue_source_count,
        "ownership": row.ownership, "owner_or_investors": row.owner_or_investors, "funding_total_usd": _number(row.funding_total_usd), "last_round_type": row.last_round_type, "last_round_date": row.last_round_date,
        "employees_best": row.employees_best, "ps_team": _str(ps_team.get("estimate")), "impl_cycle_max_months": _number(row.impl_cycle_max_months), "negative_signal_types": row.negative_signal_types or [],
        "negative_signal_count": sum(len(items) for items in negative.values()), "has_ps_hiring": row.has_ps_hiring, "route": _str(research.get("route")), "reason": _str(research.get("reason")),
        "icp_why": _str(research.get("icp_why")), "intent_why": _str(research.get("intent_why")), "source_url": _str(research.get("source_url")), "personas": text_list(research.get("personas")),
        "open_roles": _int(careers.get("open_roles")), "round": _int(research.get("round")), "review_round": row.review_round,
        "has_full_evidence": isinstance(research.get("positive_signals"), dict) or isinstance(research.get("revenue_metrics"), list), "created_at": row.created_at,
    }  # fmt: skip


def filtered(stmt: Select, filters: QueueFilters) -> Select:
    stmt = stmt.where(_a.section == filters.section, _a.status.in_(filters.statuses))
    if not filters.show_test:
        stmt = stmt.where(_a.is_test.is_(False))
    for column, value in (
        (_a.motion, filters.motion), (_a.verdict, filters.verdict), (_a.tier, filters.tier), (_a.fit_type, filters.fit_type), (_a.confidence, filters.confidence),
        (derive.money_band_column(_a), filters.money_band), (_a.ownership, filters.ownership), (_a.region, filters.region), (_a.source_id, filters.source),
    ):  # fmt: skip
        if value:
            stmt = stmt.where(column == value)
    for column, minimum in ((_a.icp_fit, filters.min_icp_fit), (_a.intent, filters.min_intent), (_a.revenue_best_usd, filters.min_revenue_usd), (_a.funding_total_usd, filters.min_funding_usd), (_a.impl_cycle_max_months, filters.min_impl_months)):
        if minimum is not None:
            stmt = stmt.where(column >= minimum)
    if filters.categories:
        stmt = stmt.where(_a.category.in_(filters.categories))
    if filters.negative == "any":
        stmt = stmt.where(_a.has_negative_signal.is_(True))
    elif filters.negative:
        stmt = stmt.where(_a.negative_signal_types.any(filters.negative))
    if filters.ps_hiring:
        stmt = stmt.where(_a.has_ps_hiring.is_(True))
    if filters.has_past_context:
        stmt = stmt.where(func.jsonb_typeof(_a.past_context) == "object")
    if filters.round_within_months is not None:
        stmt = stmt.where(_a.last_round_date >= add_months(utc_now_naive().date(), -filters.round_within_months))
    if filters.round is not None:
        stmt = stmt.where(_a.research["round"].astext == str(filters.round))
    if filters.q:
        like = f"%{filters.q.strip()}%"
        stmt = stmt.where(_a.company_name.ilike(like) | _a.domain.ilike(like))
    return stmt


def ordered(stmt: Select, sort: QueueSort) -> Select:
    tier_rank = case((_a.tier == "A", 0), (_a.tier == "B", 1), (_a.tier == "C", 2), else_=3)
    orders = {
        "default": (tier_rank, _a.icp_fit.desc().nulls_last()),
        "icp_fit": (_a.icp_fit.desc().nulls_last(),),
        "intent": (_a.intent.desc().nulls_last(),),
        "revenue": (_a.revenue_best_usd.desc().nulls_last(),),
        "funding": (_a.funding_total_usd.desc().nulls_last(),),
        "last_round": (_a.last_round_date.desc().nulls_last(),),
        "company": (func.lower(_a.company_name),),
        "newest": (_a.created_at.desc(),),
    }
    return stmt.order_by(*orders[sort], func.lower(_a.company_name), _a.id)


async def _checked_scores(session: AsyncSession, rows: list[SourcingAccountRecord]) -> dict[str, int]:
    """An intent check that ran before the row existed left its score in the history, as for Agency accounts sent for review, where it's the check that sent them that counts."""
    domains = [row.domain for row in rows if row.intent is None or row.status == AGENCY_REVIEW]
    if not domains:
        return {}
    found = await session.execute(select(IntentScoreRecord.domain, IntentScoreRecord.score).where(IntentScoreRecord.domain.in_(domains), IntentScoreRecord.score.is_not(None)).order_by(IntentScoreRecord.created_at))
    return dict(found.tuples().all())


def _shown_fields(row: SourcingAccountRecord, scores: dict[str, int]) -> dict[str, Any]:
    return {**row_fields(row), "intent": scores.get(row.domain, row.intent)}


async def list_queue(session: AsyncSession, filters: QueueFilters, sort: QueueSort, limit: int, offset: int) -> tuple[list[QueueRow], int]:
    total = await session.scalar(filtered(select(func.count()).select_from(_a), filters)) or 0
    rows = (await session.scalars(ordered(filtered(select(_a), filters), sort).limit(limit).offset(offset))).all()
    counts: dict[uuid.UUID, int] = {}
    if rows:
        said = func.lower(func.trim(func.coalesce(ReviewCommentRecord.text, ""))) != RESEARCH_REQUEST
        found = await session.execute(select(ReviewCommentRecord.sourcing_account_id, func.count()).where(ReviewCommentRecord.sourcing_account_id.in_([row.id for row in rows]), said).group_by(ReviewCommentRecord.sourcing_account_id))
        counts = dict(found.tuples().all())
    scores = await _checked_scores(session, rows)
    twins = await _what_they_duplicate(session, rows)
    return [QueueRow(**_shown_fields(row, scores), comments=counts.get(row.id, 0), **twins.get(row.duplicate_of_id, {})) for row in rows], total


async def _what_they_duplicate(session: AsyncSession, rows: Sequence[SourcingAccountRecord]) -> dict[uuid.UUID | None, dict[str, str | None]]:
    """Whose it is and where it stands, so "possible duplicate" can be answered from the row."""
    ids = {row.duplicate_of_id for row in rows if row.possible_duplicate and row.duplicate_of_id}
    if not ids:
        return {}
    found = await session.execute(select(AccountRecord.id, AccountRecord.account_status, UserRecord.name).outerjoin(UserRecord, UserRecord.id == AccountRecord.assigned_to_id).where(AccountRecord.id.in_(ids)))
    return {row_id: {"duplicate_status": status, "duplicate_owner": owner} for row_id, status, owner in found.all()}


async def facets(session: AsyncSession, filters: QueueFilters) -> QueueFacets:
    """What the queue's filters can pick from, across all of this queue, whatever's picked now."""
    base = QueueFilters(section=filters.section, motion=filters.motion, statuses=filters.statuses, show_test=filters.show_test)
    rows = (await session.execute(filtered(
        select(_a.verdict, _a.tier, _a.source_id, _a.fit_type, _a.research["round"].astext, _a.confidence, derive.money_band_column(_a), _a.ownership, _a.region, _a.category, _a.negative_signal_types).select_from(_a), base,
    ))).all()  # fmt: skip

    def values(index: int) -> list[str]:
        return sorted({row[index] for row in rows if row[index]})

    return QueueFacets(
        verdicts=values(0), tiers=values(1), sources=values(2), fit_types=values(3), confidences=values(5), money_bands=values(6), ownerships=values(7), regions=values(8), categories=values(9),
        negative_types=sorted({name for row in rows for name in (row[10] or [])}),
        rounds=sorted({found for row in rows if (found := _int(row[4])) is not None}),
    )  # fmt: skip


async def detail(session: AsyncSession, account_id: uuid.UUID) -> SourcedAccountDetail | None:
    row = await session.get(_a, account_id)
    if row is None:
        return None
    comments = await review.thread(session, row.id)
    authors = {comment.author_id for comment in comments if comment.author_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(authors)))).tuples().all()) if authors else {}
    thread = [
        ReviewComment(
            id=comment.id, type=comment.type, purpose=comment.purpose, text=comment.text, round=comment.round, has_audio=comment.audio_id is not None, transcript_status=comment.transcript_status,
            transcript_error=comment.transcript_error, created_at=comment.created_at, author=PersonRef(id=comment.author_id, name=names.get(comment.author_id, "Someone")) if comment.author_id else None,
        )
        for comment in comments
    ]  # fmt: skip
    deliveries = [
        GateDelivery(event=sent.event, answer=sent.answer, status=sent.status, attempts=sent.attempts, last_error=sent.last_error, created_at=sent.created_at, sent_at=sent.sent_at)
        for sent in await review.deliveries(session, row.id)
    ]
    return SourcedAccountDetail(
        **_shown_fields(row, await _checked_scores(session, [row])), comments=sum((comment.text or "").strip().lower() != RESEARCH_REQUEST for comment in thread), research=row.research or {}, research_history=row.research_history or [], past_context=row.past_context, review_after=row.review_after,
        ignore_reason=row.ignore_reason, review_loop_state=row.review_loop_state, review_loop_error=row.review_loop_error, thread=thread, deliveries=deliveries,
    )  # fmt: skip


def run_view(run: StudioRunRecord, names: dict[uuid.UUID, str]) -> RunRead:
    counts = run.counts or {}
    health = run.health if isinstance(run.health, dict) else {}
    issues = [HealthIssue(**{key: issue.get(key) for key in HealthIssue.model_fields}) for issue in (health.get("issues") or []) if isinstance(issue, dict)]
    qualified, ended = counts.get("qualified_count"), run.status in ("succeeded", "failed")
    return RunRead(
        id=run.id, job_slot=run.job_slot, workflow_id=run.workflow_id, execution_id=run.execution_id, status=run.status, section=run.section, motion=run.motion,
        is_test=run.is_test, target_qualified=run.target_qualified, max_researched=run.max_researched, max_rounds=run.max_rounds, scheduled=run.scheduled_for is not None,
        started_by=PersonRef(id=run.started_by_id, name=names.get(run.started_by_id, "Someone")) if run.started_by_id else None,
        queued_at=run.queued_at, started_at=run.started_at, ended_at=run.ended_at, counts=counts, tokens_or_credits=run.tokens_or_credits,
        health_ok=health.get("ok") if isinstance(health.get("ok"), bool) else None, issues=issues, skipped=run.skipped or [], error=run.error,
        shortfall=bool(ended and run.target_qualified and isinstance(qualified, int) and qualified < run.target_qualified),
    )  # fmt: skip


async def person_names(session: AsyncSession, runs: list[StudioRunRecord]) -> dict[uuid.UUID, str]:
    ids = {run.started_by_id for run in runs if run.started_by_id}
    if not ids:
        return {}
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).tuples().all())


async def list_runs(session: AsyncSession, sections: list[str], motion: str | None, limit: int, offset: int, *, include_intent: bool = False) -> tuple[list[RunRead], int]:
    conditions = [or_(StudioRunRecord.section.in_(sections), StudioRunRecord.section.is_(None)) if include_intent else StudioRunRecord.section.in_(sections)]
    if motion:
        conditions.append(StudioRunRecord.motion == motion)
    total = await session.scalar(select(func.count()).select_from(StudioRunRecord).where(*conditions)) or 0
    runs = list((await session.scalars(select(StudioRunRecord).where(*conditions).order_by(StudioRunRecord.queued_at.desc()).limit(limit).offset(offset))).all())
    names = await person_names(session, runs)
    return [run_view(run, names) for run in runs], total


async def last_runs_by_slot(session: AsyncSession) -> dict[str, RunRead]:
    runs = list((await session.scalars(select(StudioRunRecord).distinct(StudioRunRecord.job_slot).order_by(StudioRunRecord.job_slot, StudioRunRecord.queued_at.desc()))).all())
    names = await person_names(session, runs)
    return {run.job_slot: run_view(run, names) for run in runs}


async def _latest(session: AsyncSession, motion: str, *, active: bool) -> StudioRunRecord | None:
    stmt = select(StudioRunRecord).where(StudioRunRecord.motion == motion).order_by(StudioRunRecord.queued_at.desc()).limit(1)
    stmt = stmt.where(StudioRunRecord.status.in_(ACTIVE_RUN_STATES)) if active else stmt.where(StudioRunRecord.status.not_in(ACTIVE_RUN_STATES))
    return await session.scalar(stmt)


async def overview(session: AsyncSession, section: str, *, can_run: bool, can_set_up: bool) -> SectionOverview:
    grouped = (await session.execute(
        select(_a.motion, _a.status, _a.is_test, _a.possible_duplicate, func.count()).where(_a.section == section).group_by(_a.motion, _a.status, _a.is_test, _a.possible_duplicate)
    )).all()  # fmt: skip
    settings_row = await sourcing_settings.load(session)
    motions = []
    for motion, label in MOTION_LABELS.items():
        if SECTION_OF[motion] != section:
            continue
        rows = [row for row in grouped if row[0] == motion]
        real = [row for row in rows if not row[2]]
        active, last = await _latest(session, motion, active=True), await _latest(session, motion, active=False)
        names = await person_names(session, [run for run in (active, last) if run])
        settings = sourcing_settings.motion_of(settings_row, motion)
        motions.append(MotionOverview(
            motion=motion, label=label,
            pending_review=sum(row[4] for row in real if row[1] == "pending_review"),
            resubmitted=sum(row[4] for row in real if row[1] == "resubmitted"),
            agency_review=sum(row[4] for row in real if row[1] == AGENCY_REVIEW),
            possible_duplicates=sum(row[4] for row in real if row[3] and row[1] in OPEN_STATUSES),
            test_rows=sum(row[4] for row in rows if row[2]),
            active_run=run_view(active, names) if active else None, last_run=run_view(last, names) if last else None,
            run_time=settings["run_time"], timezone=settings["timezone"], schedule_on=bool(settings["enabled"]),
            target_qualified=settings["target_qualified"], max_researched=settings["max_researched"], max_rounds=settings["max_rounds"],
        ))  # fmt: skip
    windows = sourcing_settings.windows_of(settings_row)
    today = utc_now_naive().date()
    return SectionOverview(
        section=section, label=SECTION_LABELS[section], connected=await sourcing_runs.studio_connected(session), can_run=can_run, can_set_up=can_set_up, test_defaults=dict(TEST_RUN_DEFAULTS), motions=motions,
        ignore_defaults={"not_a_fit": add_months(today, windows["not_a_fit"]), "review_later": add_months(today, windows["review_later"])},
    )  # fmt: skip
