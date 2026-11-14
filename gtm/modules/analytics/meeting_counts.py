"""Meetings per person, counted as the classic analytics count them (app/services/metric_definitions.py, ported because gtm
doesn't import the legacy app): with prospects, linked to an account or deal, not cancelled, not a customer's or ignored
call, on a deal no later than Demo done, and the same meeting from two sources once. A meeting on just an account counts
unless the account's only deals are past the demo; one that left the pipeline doesn't make the account late. It counts for
the deal's AE, else the account's AE, else nobody (Unassigned): calendar owner and invites never give credit (Rakesh, 14 Nov 2026).
"""
from __future__ import annotations

import uuid
from collections import Counter, defaultdict

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.journey_tables import accounts, meetings as m
from gtm.platform import workspace
from gtm.modules.analytics.vocabulary import WON, Stages
from gtm.modules.analytics.window import Window
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings.work import hidden_ids
from gtm.platform.ownership import credited_ae

SOURCES = {"", "google_calendar", "tldv", "manual"}
PRIORITY = {"tldv": 0, "google_calendar": 1, "manual": 2, "": 3}
SAME_MEETING_SECONDS = 5 * 60


def _dedupe(rows: list) -> list:
    groups: dict[tuple, list] = defaultdict(list)
    for row in rows:
        groups[("company", row.company_id) if row.company_id else ("deal", row.deal_id)].append(row)
    kept = []
    for group in groups.values():
        group.sort(key=lambda row: row.scheduled_at)
        clusters: list[list] = []
        for row in group:
            if clusters and (row.scheduled_at - clusters[-1][0].scheduled_at).total_seconds() <= SAME_MEETING_SECONDS:
                clusters[-1].append(row)
            else:
                clusters.append([row])
        kept += [min(cluster, key=lambda row: PRIORITY.get((row.external_source or "").strip().lower(), 99)) for cluster in clusters]
    return kept


async def counts(session: AsyncSession, window: Window, facts: list[DealFact], stages: Stages) -> Counter[uuid.UUID | None]:
    early = {*stages.early, *stages.demo}
    late = {*stages.qualified, WON}
    stage_of = {fact.id: fact.stage for fact in facts}
    owner_of = {fact.id: fact.owner_id for fact in facts}
    stages_at: dict[uuid.UUID, set[str]] = defaultdict(set)
    for fact in facts:
        if fact.company_id:
            stages_at[fact.company_id].add(fact.stage)
    rows = (await session.execute(
        select(m).where(
            m.c.is_internal.is_(False), or_(m.c.company_id.is_not(None), m.c.deal_id.is_not(None)), m.c.scheduled_at >= window.start, m.c.scheduled_at < window.end,
            or_(m.c.status.is_(None), m.c.status != "cancelled"), m.c.id.not_in(hidden_ids()),
            # A sales meeting has someone from the account in it; the classic count and the list use the same rule (gtm.modules.mailboxes.privacy).
            privacy.meeting_mapped(m), workspace.mine(m.c.workspace),
        )
    )).all()  # fmt: skip

    def selling(row) -> bool:
        if (row.external_source or "").strip().lower() not in SOURCES:
            return False
        if row.deal_id in stage_of:
            return stage_of[row.deal_id] in early
        held = stages_at.get(row.company_id, set())
        return bool(held & early) or not held & late

    kept = _dedupe([row for row in rows if selling(row)])
    fact_company = {fact.id: fact.company_id for fact in facts}
    company_ids = {row.company_id or fact_company.get(row.deal_id) for row in kept} - {None}
    account_ae = dict((await session.execute(select(accounts.c.id, accounts.c.assigned_to_id).where(accounts.c.id.in_(company_ids)))).all()) if company_ids else {}
    out: Counter[uuid.UUID | None] = Counter()  # None is the Unassigned line
    for row in kept:
        out[credited_ae(owner_of.get(row.deal_id), account_ae.get(row.company_id or fact_company.get(row.deal_id)))] += 1
    return out
