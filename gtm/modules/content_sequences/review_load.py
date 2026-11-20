"""The review load of a week (X-9): for each channel, how many pieces its approved sequences will start that week, and how many are waiting for review now.

Read-only. It is the data for the line on a reviewer's My day ("This week: 3 Pillar pages, 1 Comparison"); My day shows it. Nothing is written.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from gtm.modules.content import queues
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import service
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter()


class ReviewLoadRow(BaseModel):
    program: str | None = None
    channel: str | None = None
    expected_runs: int = Field(description="Pieces the approved sequences on this channel start in the week, by their rhythm or the channel's Target output.")
    in_review: int = Field(description="Pieces of this channel waiting for review now.")
    in_review_mine: int = Field(description="Of those, the ones waiting for you.")


class ReviewLoad(BaseModel):
    week_start: date
    week_end: date
    rows: list[ReviewLoadRow]


def periods_in(cadence: service.Cadence, start: date, end: date) -> int:
    """How many periods of the cadence start between start and end (both included)."""
    if cadence.start_date > end:
        return 0
    n, k = 0, 0
    while k < 800:
        day = service.period_after(cadence, cadence.start_date, k)
        if day > end:
            break
        n += 1 if day >= start else 0
        k += 1
    return n


@router.get("/review-load", response_model=ReviewLoad)
async def get_review_load(session: DbSession, actor: CurrentActor, week: date | None = Query(None, description="Any day of the week wanted; the current week by default (Monday to Sunday).")) -> ReviewLoad:
    """Per channel: pieces expected to start this week and pieces waiting for review."""
    service.require_marketing(actor)
    day = week or utc_now_naive().date()
    start = day - timedelta(days=day.weekday())
    end = start + timedelta(days=6)
    expected: dict[tuple[str | None, str | None], int] = defaultdict(int)
    for seq in (await session.scalars(select(Sequence).where(Sequence.status == "approved"))).all():
        expected[(seq.program, seq.channel)] += periods_in(await service.cadence(session, seq), start, end)
    waiting: dict[tuple[str | None, str | None], list[int]] = defaultdict(lambda: [0, 0])
    for program, channel, n in (await session.execute(select(Piece.program, Piece.channel, func.count()).where(Piece.status == "in_review").group_by(Piece.program, Piece.channel))).all():
        waiting[(program, channel)][0] += n
    for program, channel, n in (await session.execute(select(Piece.program, Piece.channel, func.count()).where(queues.where_for("to_approve", actor.user_id)).group_by(Piece.program, Piece.channel))).all():
        waiting[(program, channel)][1] += n  # 'Waiting for you' = the To approve tab's rows, the one function (queues)
    keys = sorted({*expected, *waiting}, key=lambda k: (k[0] or "", k[1] or ""))
    rows = [ReviewLoadRow(program=p, channel=c, expected_runs=expected.get((p, c), 0), in_review=waiting[(p, c)][0] if (p, c) in waiting else 0, in_review_mine=waiting[(p, c)][1] if (p, c) in waiting else 0) for p, c in keys]
    return ReviewLoad(week_start=start, week_end=end, rows=[r for r in rows if r.expected_runs or r.in_review])
