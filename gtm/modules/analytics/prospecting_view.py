"""Whether the people behind the accounts are there, reachable and reviewed, and what finding them cost. As of now."""
from __future__ import annotations

import uuid
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.journey_schemas import AgentProgress, NamedCount, PeopleRow, PeopleTotals, ProspectingAnswer
from gtm.modules.analytics.journey_tables import account_plan, accounts, people, runs, users
from gtm.modules.analytics.sourcing_view import _usage
from gtm.modules.analytics.vocabulary import geography_of
from gtm.platform.types import utc_now_naive

# Below this, a row is someone holding the odd person, not someone working a list.
MIN_ROW = 20


async def rows_of(session: AsyncSession, geographies: set[str]) -> list:
    rows = (await session.execute(select(people))).all()
    if not geographies:
        return list(rows)
    regions = dict((await session.execute(select(accounts.c.id, accounts.c.region))).all())
    return [row for row in rows if row.company_id in regions and geography_of(regions[row.company_id]) in geographies]


def row_of(person, group: list) -> PeopleRow:
    return PeopleRow(
        id=person.id, name=person.name or person.email or "Unnamed", role=person.role or "", n=len(group),
        mailable=sum(bool(row.email) and not row.do_not_contact for row in group), verified=sum(row.email_status == "valid" for row in group),
        phone=sum(bool(row.phone) for row in group), li=sum(bool(row.linkedin_url) for row in group),
        waiting=sum(row.prospect_status == "pending_review" for row in group), w_role=sum(row.buying_role is not None for row in group),
        touched=sum((row.touch_count or 0) > 0 for row in group), pos=sum(row.history_outcome == "replied_positive" for row in group),
        neg=sum(row.history_outcome in ("replied_negative", "opted_out") for row in group),
    )  # fmt: skip


async def prospecting_view(session: AsyncSession, *, reps: list[uuid.UUID], geographies: set[str]) -> ProspectingAnswer:
    rows = await rows_of(session, geographies)
    everyone = {person.id: person for person in (await session.execute(select(users))).all()}
    today = utc_now_naive().date()

    def table_of(field: str) -> list[PeopleRow]:
        grouped: dict[uuid.UUID, list] = {}
        for row in rows:
            owner = getattr(row, field)
            if row.company_id and owner in everyone and (not reps or owner in reps):
                grouped.setdefault(owner, []).append(row)
        return sorted((row_of(everyone[key], group) for key, group in grouped.items() if len(group) >= MIN_ROW or reps), key=lambda row: (-row.n, row.name))

    scoped = [row for row in rows if not reps or row.sdr_id in reps or row.assigned_to_id in reps]
    emails = Counter(row.email_status for row in scoped)
    plan = dict((await session.execute(select(account_plan.c.status, func.count()).group_by(account_plan.c.status))).all())
    agent_runs = (await session.execute(select(runs.c.status, runs.c.usage).where(runs.c.job_slot == "prospecting", runs.c.is_test.is_(False)))).all()
    return ProspectingAnswer(
        total=PeopleTotals(
            n=len(scoped), w_email=sum(bool(row.email) for row in scoped), verified=emails["valid"], unknown=emails["unknown"], bounced=emails["bounced"],
            phone=sum(bool(row.phone) for row in scoped), li=sum(bool(row.linkedin_url) for row in scoped), title=sum(bool(row.title) for row in scoped),
            w_role=sum(row.buying_role is not None for row in scoped), dnc=sum(bool(row.do_not_contact) for row in scoped),
            cooldown=sum(bool(row.cooldown_until and row.cooldown_until > today) for row in scoped), waiting=sum(row.prospect_status == "pending_review" for row in scoped),
            ready=sum(row.prospect_status == "ready" for row in scoped), by_agent=sum(row.prospected_at is not None for row in scoped),
        ),
        outcome=[NamedCount(key=key, n=n) for key, n in Counter(row.history_outcome or "none" for row in scoped).most_common()],
        sdrs=table_of("sdr_id"), aes=table_of("assigned_to_id"),
        agent=AgentProgress(
            done=plan.get("done", 0), planned=plan.get("planned", 0), older=plan.get("older_review", 0), skipped=plan.get("skipped", 0),
            runs_ok=sum(row.status == "succeeded" for row in agent_runs), runs_no_result=sum(row.status == "no_result" for row in agent_runs),
            moltsets=sum(_usage(row.usage, "moltsets_records") for row in agent_runs), exa=sum(_usage(row.usage, "exa_searches") for row in agent_runs),
        ),
    )  # fmt: skip
