"""Open deals that need a manager's eye, each with the rule that flagged it.

The reasons a sales head acts on: the client reached out and nobody on our side
has answered (the engagement rules' "Waiting on us"), stuck longer than the stage
allows (the pipeline board's own stall rule, in business days), a real close date passed or never
set once a deal is qualified, no next meeting while it's still in a demo stage, nobody on our
side touching it for two weeks, and the date pushed out more than once. Every flag names its rule, so nobody has to guess
why a deal is red.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.changes import field_changes
from gtm.modules.analytics.schemas import RiskCount, RiskDeal, RiskReason, Risks
from gtm.modules.analytics.vocabulary import DEMO_SCHEDULED, QUALIFIED, Stages, geography_of, is_test_deal
from gtm.modules.deals.board import board
from gtm.modules.deals.filters import DealFilters
from gtm.platform.types import utc_now_naive

QUIET_DAYS = 14
PUSHES = 2
LABELS = {
    "unanswered": "Waiting on our reply",
    "stuck": "Stuck in stage",
    "overdue": "Close date passed",
    "no_close_date": "No close date",
    "no_next_meeting": "No next meeting",
    "quiet": f"No touch in {QUIET_DAYS} days",
    "pushed": f"Date pushed {PUSHES}+ times",
}


async def risks(session: AsyncSession, stages: Stages, *, reps: list[str], geographies: set[str], tz: str) -> Risks:
    cards = (await board(session, DealFilters(owners=tuple(reps)), tz)).items
    cards = [c for c in cards if c.stage in stages.order and not is_test_deal(c.name) and (not geographies or geography_of(c.geography) in geographies)]
    pushes = Counter(change.deal_id for change in await field_changes(session, [c.id for c in cards]) if change.pushed)
    now = utc_now_naive()
    today = now.date()
    flagged: list[RiskDeal] = []
    totals: dict[str, list[float]] = defaultdict(list)
    for card in cards:
        reasons: list[RiskReason] = []
        brief = card.engagement
        if brief and brief.state == "waiting_on_us":
            reasons.append(RiskReason(code="unanswered", label=brief.reason))
        if card.stalled:
            # days_in_stage is calendar days; the stall limit is counted in business days.
            limit = f"{card.stall_threshold_days} business days"
            reasons.append(RiskReason(code="stuck", label=f"{card.days_in_stage} days in {stages.label(card.stage)}, past its {limit}"))
        last = brief.last_rep.at.replace(tzinfo=None) if brief and brief.last_rep else None
        booked = bool(brief and brief.next_meeting)
        # From Qualified on, the real close date is the commitment. Before that a deal needs its next meeting, and a
        # date of meeting that has passed only means that meeting happened. Leads being re-worked aren't in these stages.
        if stages.rank(card.stage) >= stages.rank(QUALIFIED):
            if card.close_date is None:
                reasons.append(RiskReason(code="no_close_date", label="No close date"))
            elif card.close_date < today:
                reasons.append(RiskReason(code="overdue", label=f"Close date passed on {card.close_date:%d %b}"))
        elif stages.rank(card.stage) >= stages.rank(DEMO_SCHEDULED) and not booked and (card.close_date_est is None or card.close_date_est < today):
            reasons.append(RiskReason(code="no_next_meeting", label="No next meeting booked"))
        if not booked and (last is None or now - last > timedelta(days=QUIET_DAYS)):
            reasons.append(RiskReason(code="quiet", label="Nobody on our side has touched it" if last is None else f"No touch since {last:%d %b}"))
        if pushes[card.id] >= PUSHES:
            reasons.append(RiskReason(code="pushed", label=f"Date of meeting pushed {pushes[card.id]} times"))
        for reason in reasons:
            totals[reason.code].append(card.value or 0.0)
        if reasons:
            flagged.append(
                RiskDeal(
                    id=card.id, name=card.name, account=card.account.name if card.account else None, owner=card.owner, sdr=card.sdr,
                    stage=card.stage, stage_label=stages.label(card.stage), value=card.value, currency=card.currency,
                    days_in_stage=card.days_in_stage, close_date=card.close_date_est, last_touch_at=brief.last_rep.at if brief and brief.last_rep else None,
                    pushes=pushes[card.id], reasons=reasons,
                )  # fmt: skip
            )
    # The biggest deals with the most reasons first: where an hour of a manager's time matters most.
    flagged.sort(key=lambda deal: (-(deal.value or 0), -len(deal.reasons), deal.name.lower()))
    return Risks(
        deals=flagged,
        counts=[RiskCount(code=code, label=label, deals=len(totals[code]), value=round(sum(totals[code]), 2)) for code, label in LABELS.items()],
        open_deals=len(cards),
        quiet_days=QUIET_DAYS,
    )
