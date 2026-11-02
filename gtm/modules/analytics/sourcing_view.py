"""What the Sourcing agent found, where from and what it cost, and what's waiting on the reviewers."""
from __future__ import annotations

from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.journey_schemas import AgentRun, MotionRow, OlderWaiting, SourceRow, SourcingAnswer, SourcingTiles, Uploads
from gtm.modules.analytics.journey_tables import account_plan, batches, runs, sourcing
from gtm.modules.analytics.window import Window
from gtm.modules.sourcing.vocabulary import MOTION_LABELS

WAITING, AGENCY = "pending_review", "agency_review"
AGENTS = {
    "sourcing.research": "Sourcing research", "sourcing.rework": "Sourcing rework", "prospecting": "Prospecting", "intent.tracking": "Intent tracking",
    "outreach_drafter": "Campaign drafts", "deal_cycle": "Deal assistant", "deal_cycle.single": "Deal assistant, single", "events.participation": "Event participation",
}  # fmt: skip


def _usage(value: object, key: str) -> int:
    try:
        return int(float((value or {}).get(key) or 0)) if isinstance(value, dict) else 0
    except (TypeError, ValueError):
        return 0


async def sourcing_view(session: AsyncSession, window: Window) -> SourcingAnswer:
    rows = (await session.execute(select(sourcing))).all()
    real = [row for row in rows if not row.is_test]
    researched = [row for row in real if row.created_at in window]
    by_motion: dict[str, list] = defaultdict(list)
    for row in researched:
        by_motion[row.motion or "None"].append(row)

    def motion_row(motion: str, group: list) -> MotionRow:
        verdicts = Counter(row.verdict or "" for row in group)
        statuses = Counter(row.status for row in group)
        return MotionRow(
            motion=motion, label=MOTION_LABELS.get(motion, motion), researched=len(group), target=verdicts["Target"], needs=verdicts["Needs review"],
            non=verdicts["Non-target"], none=verdicts[""], waiting=statuses[WAITING], agency=statuses[AGENCY], approved=len(group) - statuses[WAITING] - statuses[AGENCY],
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
        (AgentRun(slot=slot, label=AGENTS.get(slot, slot), ok=c["ok"], failed=c["failed"], no_result=c["no_result"], exa=c["exa"], moltsets=c["moltsets"]) for slot, c in slots.items()),
        key=lambda row: (-row.ok, row.label),
    )

    plan = dict((await session.execute(select(account_plan.c.status, func.count()).group_by(account_plan.c.status))).all())
    uploads = (await session.execute(
        select(func.count(), func.coalesce(func.sum(batches.c.total_rows), 0), func.coalesce(func.sum(batches.c.created_companies), 0), func.min(batches.c.created_at), func.max(batches.c.created_at))
        .where(batches.c.status == "completed")
    )).one()  # fmt: skip
    statuses = Counter(row.status for row in real)
    return SourcingAnswer(
        tiles=SourcingTiles(
            waiting=statuses[WAITING], agency=statuses[AGENCY], approved=len(real) - statuses[WAITING] - statuses[AGENCY], researched=len(researched),
            test_left_out=sum(row.is_test and row.created_at in window for row in rows),
        ),
        motions=[motion_row(motion, by_motion[motion]) for motion in sorted(by_motion)],
        sources=sources,
        runs=agents,
        older=OlderWaiting(waiting=plan.get("older_review", 0), done=plan.get("done", 0), planned=plan.get("planned", 0), skipped=plan.get("skipped", 0)),
        batches=Uploads(n=uploads[0], rows=int(uploads[1]), created=int(uploads[2]), first=uploads[3].date() if uploads[3] else None, last=uploads[4].date() if uploads[4] else None),
    )  # fmt: skip
