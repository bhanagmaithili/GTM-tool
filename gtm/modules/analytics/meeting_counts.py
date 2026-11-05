"""Meetings per person, counted as the classic analytics count them (app/services/metric_definitions.py, ported because gtm
doesn't import the legacy app): with prospects, linked to an account or deal, not cancelled, not a customer's or ignored
call, on a deal no later than Demo done, and the same meeting from two sources once. A meeting on just an account counts
unless the account's only deals are past the demo; one that left the pipeline doesn't make the account late. It counts for
its owner, else the deal's owner, and for every rep invited.
"""
from __future__ import annotations

import uuid
from collections import Counter, defaultdict

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.journey_tables import meetings as m
from gtm.modules.analytics.journey_tables import users
from gtm.modules.analytics.vocabulary import WON, Stages
from gtm.modules.analytics.window import Window
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings.work import hidden_ids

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


async def counts(session: AsyncSession, window: Window, facts: list[DealFact], stages: Stages) -> Counter[uuid.UUID]:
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
            privacy.meeting_mapped(m),
        )
    )).all()  # fmt: skip

    def selling(row) -> bool:
        if (row.external_source or "").strip().lower() not in SOURCES:
            return False
        if row.deal_id in stage_of:
            return stage_of[row.deal_id] in early
        held = stages_at.get(row.company_id, set())
        return bool(held & early) or not held & late

    reps_by_email = {(row.email or "").strip().lower(): row.id for row in (await session.execute(select(users.c.id, users.c.email))).all()}
    out: Counter[uuid.UUID] = Counter()
    for row in _dedupe([row for row in rows if selling(row)]):
        invited = [reps_by_email.get(str(person.get("email") or "").strip().lower()) for person in row.attendees if isinstance(person, dict)] if isinstance(row.attendees, list) else []
        for rep in {row.owner_user_id or owner_of.get(row.deal_id), *invited} - {None}:
            out[rep] += 1
    return out
