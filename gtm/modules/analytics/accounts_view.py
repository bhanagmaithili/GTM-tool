"""Who holds which accounts, and how many of them are actually being worked. As of now: the period doesn't apply."""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.journey_schemas import AccountRow, AccountsAnswer, NamedCount
from gtm.modules.analytics.journey_tables import accounts, alerts, open_deals, people, users, watch
from gtm.modules.analytics.vocabulary import Stages, geography_of
from gtm.platform.types import utc_now_naive

PARKED = {"not_a_fit", "dnd", "cold"}
QUIET_AFTER = timedelta(days=30)
# Below this, a row is someone holding the odd account, not someone working a book.
MIN_ROW = 3


async def rows_of(session: AsyncSession, stages: Stages, geographies: set[str]) -> list[dict]:
    """Every live account with what the views ask of it."""
    live = (await session.execute(
        select(accounts.c.id, accounts.c.domain, accounts.c.region, accounts.c.assigned_to_id, accounts.c.sdr_id, accounts.c.account_status)
        .where(accounts.c.deleted_at.is_(None), accounts.c.merged_into_id.is_(None))
    )).all()  # fmt: skip
    contacts = {row.company_id: row for row in (await session.execute(
        select(people.c.company_id, func.count().label("n"), func.max(people.c.last_touched_at).label("last_touch")).where(people.c.company_id.is_not(None)).group_by(people.c.company_id)
    )).all()}  # fmt: skip
    with_deal = set((await session.scalars(
        select(open_deals.c.company_id).where(open_deals.c.deleted_at.is_(None), open_deals.c.pipeline_type == "deal", open_deals.c.stage.in_(stages.open))
    )).all())  # fmt: skip
    alerted = set((await session.scalars(select(alerts.c.domain).where(alerts.c.status == "open"))).all())
    quiet_since = utc_now_naive() - QUIET_AFTER
    out = []
    for row in live:
        if geographies and geography_of(row.region) not in geographies:
            continue
        held = contacts.get(row.id)
        last = held.last_touch if held else None
        parked = row.account_status in PARKED
        out.append({
            "ae": row.assigned_to_id, "sdr": row.sdr_id, "status": row.account_status or "none", "parked": parked,
            "no_people": not parked and not held, "never": not parked and last is None, "quiet": not parked and (last is None or last < quiet_since),
            "open_deal": row.id in with_deal, "alert": row.domain in alerted,
        })  # fmt: skip
    return out


def _row(person, group: list[dict]) -> AccountRow:
    return AccountRow(
        id=person.id, name=person.name or person.email or "Unnamed", role=person.role or "", n=len(group), parked=sum(a["parked"] for a in group),
        no_people=sum(a["no_people"] for a in group), never=sum(a["never"] for a in group), quiet_30=sum(a["quiet"] for a in group),
        open_deal=sum(a["open_deal"] for a in group), w_alerts=sum(a["alert"] for a in group),
    )  # fmt: skip


async def accounts_view(session: AsyncSession, stages: Stages, *, reps: list[uuid.UUID], geographies: set[str]) -> AccountsAnswer:
    rows = await rows_of(session, stages, geographies)
    everyone = {person.id: person for person in (await session.execute(select(users))).all()}

    def table_of(field: str) -> list[AccountRow]:
        grouped: dict[uuid.UUID, list[dict]] = {}
        for row in rows:
            if row[field] in everyone and (not reps or row[field] in reps):
                grouped.setdefault(row[field], []).append(row)
        return sorted((_row(everyone[key], group) for key, group in grouped.items() if len(group) >= MIN_ROW or reps), key=lambda row: (-row.n, row.name))

    sdrs = table_of("sdr")
    no_owner = [row for row in rows if not row["ae"] and not row["sdr"]]
    statuses = Counter(row["status"] for row in rows)
    segments = (await session.execute(select(watch.c.segment, func.count(), func.count(watch.c.last_checked_at)).group_by(watch.c.segment))).all()
    open_alerts = (await session.execute(select(alerts.c.kind, func.count(), func.count().filter(alerts.c.silent.is_(True))).where(alerts.c.status == "open").group_by(alerts.c.kind))).all()
    return AccountsAnswer(
        aes=table_of("ae"), sdrs=sdrs, total=len(rows), no_owner=len(no_owner), no_owner_parked=sum(row["parked"] for row in no_owner),
        sdr_live=sum(row.n - row.parked for row in sdrs), sdr_quiet=sum(row.quiet_30 for row in sdrs),
        status=[NamedCount(key=key, n=n) for key, n in statuses.most_common()],
        watch=sorted((NamedCount(key=segment or "none", n=n, other=checked) for segment, n, checked in segments), key=lambda row: -row.n),
        alerts=sorted((NamedCount(key=kind or "none", n=n, other=silent) for kind, n, silent in open_alerts), key=lambda row: -row.n),
    )  # fmt: skip
