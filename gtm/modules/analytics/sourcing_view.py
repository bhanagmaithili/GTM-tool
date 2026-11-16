"""What the Sourcing agent found, where from and what it cost, and what's waiting on the reviewers."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.journey_schemas import AgentRun, MotionRow, OlderWaiting, SourceRow, SourcingAnswer, SourcingTiles, Uploads
from gtm.modules.analytics.journey_tables import account_plan, batches, runs, sourcing
from gtm.modules.analytics.window import Window
from gtm.modules.sourcing.vocabulary import AGENCY_REVIEW, MOTION_LABELS, OPEN_STATUSES

SET_ASIDE = "ignored"
AGENTS = {
    "sourcing.research": "Sourcing research", "sourcing.rework": "Sourcing rework", "sourcing.qualify": "ICP qualifier (Sourcing 3)", "marketing.qualify": "Marketing lead qualification", "prospecting": "Prospecting", "prospecting.fix": "Prospecting fixes", "intent.tracking": "Intent tracking",
    "outreach_drafter": "Campaign drafts", "deal_cycle": "Deal assistant", "deal_cycle.single": "Deal assistant, single", "events.participation": "Event participation",
}  # fmt: skip


def agent_label(slot: str) -> str:
    return AGENTS.get(slot) or slot.replace("_", " ").replace(".", " ").capitalize()


def was_researched(row) -> bool:
    """An account set aside before any research, as Accounts' review-later does, isn't research anyone did."""
    return row.status != SET_ASIDE or bool(row.verdict)


def review_counts(statuses: Mapping[str, int]) -> tuple[int, int, int, int]:
    """Waiting, Agency review, approved (Backlog and beyond) and set aside. A set-aside account was never approved."""
    waiting, agency = sum(statuses.get(status, 0) for status in OPEN_STATUSES), statuses.get(AGENCY_REVIEW, 0)
    set_aside = statuses.get(SET_ASIDE, 0)
    return waiting, agency, sum(statuses.values()) - waiting - agency - set_aside, set_aside


def _usage(value: object, key: str) -> int:
    try:
        return int(float((value or {}).get(key) or 0)) if isinstance(value, dict) else 0
    except (TypeError, ValueError):
        return 0


async def sourcing_view(session: AsyncSession, window: Window) -> SourcingAnswer:
    rows = (await session.execute(select(sourcing))).all()
    real = [row for row in rows if not row.is_test]
    in_period = [row for row in real if row.created_at in window]
    researched = [row for row in in_period if was_researched(row)]
    by_motion: dict[str, list] = defaultdict(list)
    for row in researched:
        by_motion[row.motion or "None"].append(row)

    def motion_row(motion: str, group: list) -> MotionRow:
        verdicts = Counter(row.verdict or "" for row in group)
        waiting, agency, approved, set_aside = review_counts(Counter(row.status for row in group))
        return MotionRow(
            motion=motion, label=MOTION_LABELS.get(motion, motion), researched=len(group), target=verdicts["Target"], needs=verdicts["Needs review"],
            non=verdicts["Non-target"], none=verdicts[""], waiting=waiting, agency=agency, approved=approved + set_aside,
        )  # fmt: skip

    by_source: dict[str, list] = defaultdict(list)
    for row in researched:
        by_source[row.source_id or "(not given)"].append(row)
    sources = sorted(
        (SourceRow(source=key, n=len(group), targets=sum(row.verdict == "Target" for row in group), fallback=sum(bool(row.exa_fallback) for row in group)) for key, group in by_source.items()),
        key=lambda row: (-row.n, row.source),
    )[:12]

    slots: dict[str, dict[str, int]] = defaultdict(Counter)
    for row in (await session.execute(select(runs).where(runs.c.is_test.is_(False), runs.c.queued_at >= window.start, runs.c.queued_at < window.end))).all():
        counts = slots[row.job_slot]
        counts["ok" if row.status == "succeeded" else "failed" if row.status == "failed" else "no_result" if row.status == "no_result" else "other"] += 1
        counts["exa"] += _usage(row.usage, "exa_searches")
        counts["moltsets"] += _usage(row.usage, "moltsets_records")
    agents = sorted(
        (AgentRun(slot=slot, label=agent_label(slot), ok=c["ok"], failed=c["failed"], no_result=c["no_result"], exa=c["exa"], moltsets=c["moltsets"]) for slot, c in slots.items()),
        key=lambda row: (-row.ok, row.label),
    )

    plan = dict((await session.execute(select(account_plan.c.status, func.count()).group_by(account_plan.c.status))).all())
    uploads = (await session.execute(
        select(func.count(), func.coalesce(func.sum(batches.c.total_rows), 0), func.coalesce(func.sum(batches.c.created_companies), 0), func.min(batches.c.created_at), func.max(batches.c.created_at))
        .where(batches.c.status == "completed")
    )).one()  # fmt: skip
    waiting, agency, approved, set_aside = review_counts(Counter(row.status for row in real))
    return SourcingAnswer(
        tiles=SourcingTiles(
            waiting=waiting, agency=agency, approved=approved, set_aside=set_aside, researched=len(researched),
            set_aside_unresearched=len(in_period) - len(researched), test_left_out=sum(row.is_test and row.created_at in window for row in rows),
        ),
        motions=[motion_row(motion, by_motion[motion]) for motion in sorted(by_motion)],
        sources=sources,
        runs=agents,
        older=OlderWaiting(waiting=plan.get("older_review", 0), done=plan.get("done", 0), planned=plan.get("planned", 0), skipped=plan.get("skipped", 0)),
        batches=Uploads(n=uploads[0], rows=int(uploads[1]), created=int(uploads[2]), first=uploads[3].date() if uploads[3] else None, last=uploads[4].date() if uploads[4] else None),
    )  # fmt: skip
