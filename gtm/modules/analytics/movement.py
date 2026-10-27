"""What changed in the pipeline over the period, bucket by bucket, with the deals behind each."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.changes import field_changes
from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.schemas import DealLine, Movement, MovementBucket
from gtm.modules.analytics.tables import companies
from gtm.modules.analytics.vocabulary import Stages
from gtm.modules.analytics.window import Window
from gtm.platform.identity import UserRecord

HINTS = {
    "created": ("New deals", "Deals created in the period."),
    "advanced": ("Moved forward", "Deals that moved to a later stage at least once in the period."),
    "won": ("Won", "Deals that ended Closed Won in the period."),
    "lost": ("Lost", "Deals that ended as a loss in the period: Closed Lost, or Not a Fit, Cold or Nurture after being qualified."),
    "slipped": ("Date pushed", "Open deals whose date of meeting moved later in the period."),
    "increased": ("Amount raised", "Deals whose amount went up in the period; the figure is the net increase."),
    "decreased": ("Amount cut", "Deals whose amount went down in the period; the figure is the net decrease."),
}


def _money(amount: float) -> str:
    sign = "+" if amount >= 0 else "−"
    return f"{sign}${abs(amount):,.0f}"


async def movement(session: AsyncSession, facts: list[DealFact], window: Window, stages: Stages) -> Movement:
    by_id = {fact.id: fact for fact in facts}
    detail: dict[str, dict] = {key: {} for key in HINTS}
    for fact in facts:
        if fact.created_at in window:
            detail["created"][fact.id] = f"Created {fact.created_at:%d %b}"
        # From an open stage to a later one; reopening a parked deal isn't progress.
        forward = [m for m in fact.moves if m.at in window and 0 <= stages.rank(m.from_stage) < stages.rank(m.to_stage)]
        if forward:
            detail["advanced"][fact.id] = f"{stages.label(forward[0].from_stage)} → {stages.label(forward[-1].to_stage)}"
        if fact.outcome in ("won", "lost") and fact.ended_at in window:
            detail[fact.outcome][fact.id] = f"{stages.label(fact.stage)} on {fact.ended_at:%d %b}" if fact.ended_at else None
    net: dict = defaultdict(float)
    for change in await field_changes(session, list(by_id)):
        if change.at not in window:
            continue
        if change.pushed and by_id[change.deal_id].outcome == "open":
            detail["slipped"][change.deal_id] = f"{change.before:%d %b} → {change.after:%d %b}"
        net[change.deal_id] += change.amount_delta
    for deal_id, amount in net.items():
        if amount:
            detail["increased" if amount > 0 else "decreased"][deal_id] = _money(amount)

    involved = {deal_id for bucket in detail.values() for deal_id in bucket}
    owners = {by_id[i].owner_id for i in involved} | {by_id[i].sdr_id for i in involved}
    names = {u.id: u.name for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_({o for o in owners if o})))} if owners - {None} else {}
    account_ids = {by_id[i].company_id for i in involved if by_id[i].company_id}
    accounts = dict((await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(account_ids)))).all()) if account_ids else {}

    def line(deal_id, text) -> DealLine:
        fact = by_id[deal_id]
        return DealLine(
            id=fact.id, name=fact.name, account=accounts.get(fact.company_id), owner=names.get(fact.owner_id), sdr=names.get(fact.sdr_id),
            stage_label=stages.label(fact.stage), value=fact.value, currency=fact.currency, close_date=fact.close_date, detail=text,
        )  # fmt: skip

    buckets = []
    for key, (label, hint) in HINTS.items():
        items = sorted((line(deal_id, text) for deal_id, text in detail[key].items()), key=lambda item: -(item.value or 0))
        value = sum(net[i.id] for i in items) if key in ("increased", "decreased") else sum(i.value or 0 for i in items)
        buckets.append(MovementBucket(key=key, label=label, hint=hint, deals=len(items), value=round(value, 2), items=items))
    return Movement(buckets=buckets)
