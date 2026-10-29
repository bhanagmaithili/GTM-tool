"""Open deals that need a manager's eye, each with the rule that flagged it.

The reasons a sales head acts on: the client reached out and nobody on our side
has answered (the engagement rules' "Waiting on us"), stuck longer than the stage
allows (the pipeline board's own stall rule, in business days), a date of meeting
already passed or never set (the board's "Date passed" and "No date"), nobody on our
side touching it for two weeks, and the date pushed out more than once. Every flag names its rule, so nobody has to guess
why a deal is red.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.changes import field_changes
from gtm.modules.analytics.schemas import RiskCount, RiskDeal, RiskReason, Risks
from gtm.modules.analytics.vocabulary import DEMO_SCHEDULED, Stages, geography_of
from gtm.modules.deals.board import board
from gtm.modules.deals.filters import DealFilters
from gtm.platform.types import utc_now_naive

QUIET_DAYS = 14
PUSHES = 2
LABELS = {
    "unanswered": "Waiting on our reply",
    "stuck": "Stuck in stage",
    "overdue": "Date passed",
    "no_close_date": "No date",
    "quiet": f"No touch in {QUIET_DAYS} days",
    "pushed": f"Date pushed {PUSHES}+ times",
}


async def risks(session: AsyncSession, stages: Stages, *, reps: list[str], geographies: set[str], tz: str) -> Risks:
    cards = (await board(session, DealFilters(owners=tuple(reps)), tz)).items
    cards = [c for c in cards if c.stage in stages.order and (not geographies or geography_of(c.geography) in geographies)]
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
        # Leads being re-worked (Reprospect) have no meeting to date yet.
        expects_meeting = stages.rank(card.stage) >= stages.rank(DEMO_SCHEDULED)
        if expects_meeting and card.close_date_est is None:
            reasons.append(RiskReason(code="no_close_date", label="No date of meeting"))
        elif expects_meeting and card.close_date_est < today:
            reasons.append(RiskReason(code="overdue", label=f"Date of meeting passed on {card.close_date_est:%d %b}"))
        last = brief.last_rep.at.replace(tzinfo=None) if brief and brief.last_rep else None
        booked = bool(brief and brief.next_meeting)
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
