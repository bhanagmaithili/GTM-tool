"""Recording that someone opened a feature (once a day each), and the readout of who uses what.

Pages are counted from the app as people open them. AI work is counted from what it already leaves behind: research and
prep runs (and pasted prep notes) from their briefs, Zippy from its model calls, so nothing new is logged for them.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import get_args

from sqlalchemy import Date, String, cast, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID, insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.adoption.schemas import AdoptionReport, Feature, FeatureUse
from gtm.modules.research.models import ResearchBrief
from gtm.platform.ai import AiCall
from gtm.platform.identity import UserRecord

PAGES: dict[str, str] = {
    "my_day": "My day", "accounts": "Accounts", "account_page": "An account's page", "prospects": "Prospects", "prospect_page": "A prospect's page",
    "deals": "Deals", "deal_page": "A deal's page", "meetings": "Meetings", "meeting_page": "A meeting's page", "tasks": "Tasks", "inbox": "Inbox",
    "sequences": "Sequences", "analytics": "Sales Analytics", "plan": "Sales plan", "marketing": "Marketing inbound", "data_room": "Data room",
    "settings": "Settings",
}  # fmt: skip
assert set(PAGES) == set(get_args(Feature))
# Research and prep kinds as people know them; both notes kinds are one feature.
RUNS: dict[str, tuple[str, str]] = {
    "account": ("account_research", "Account research"), "prospect": ("prospect_research", "Prospect research"), "call": ("call_prep", "Call prep"),
    "meeting": ("meeting_prep", "Meeting prep"), "call_notes": ("prep_notes", "Pasted prep notes"), "meeting_notes": ("prep_notes", "Pasted prep notes"),
}  # fmt: skip

uses = table("feature_uses", column("day", Date), column("user_id", UUID), column("feature", String), column("created_at"))


async def opened(session: AsyncSession, user_id: uuid.UUID, feature: str) -> None:
    """Once a day per person and feature; opening it again that day changes nothing."""
    await session.execute(insert(uses).values(day=datetime.now(UTC).date(), user_id=user_id, feature=feature).on_conflict_do_nothing())
    await session.commit()


def _ai_feature(key: str | None) -> bool:
    """Zippy's own calls: questions and playbooks, not the research and preps counted from their briefs."""
    return bool(key) and (key == "zippy" or key.startswith("zippy.")) and not key.startswith(("zippy.research.", "zippy.prep."))


async def report(session: AsyncSession, days: int) -> AdoptionReport:
    since = datetime.now(UTC).date() - timedelta(days=days - 1)
    roles = {r.id: r.role for r in (await session.execute(select(UserRecord.id, UserRecord.role))).all()}
    team = defaultdict(int)
    for role in (await session.scalars(select(UserRecord.role).where(UserRecord.is_active.is_(True)))).all():
        team[role or "other"] += 1

    seen: dict[str, set[tuple[uuid.UUID, date]]] = defaultdict(set)
    for feature, user_id, day in (await session.execute(select(uses.c.feature, uses.c.user_id, uses.c.day).where(uses.c.day >= since))).all():
        seen[feature].add((user_id, day))
    brief_day = cast(func.timezone("UTC", ResearchBrief.created_at), Date)
    runs = select(ResearchBrief.kind, ResearchBrief.requested_by_id, brief_day).where(brief_day >= since, ResearchBrief.requested_by_id.is_not(None))
    for kind, user_id, day in (await session.execute(runs)).all():
        if kind in RUNS:
            seen[RUNS[kind][0]].add((user_id, day))
    call_day = cast(func.timezone("UTC", AiCall.created_at), Date)
    for key, user_id, day in (await session.execute(select(AiCall.feature, AiCall.user_id, call_day).where(call_day >= since, AiCall.user_id.is_not(None)))).all():
        if _ai_feature(key):
            seen["zippy"].add((user_id, day))

    catalog = [(key, label, "Pages") for key, label in PAGES.items()]
    catalog += [(key, label, "AI") for key, label in dict(RUNS.values()).items()] + [("zippy", "Zippy", "AI")]
    features = []
    for key, label, group in catalog:
        people = {user_id for user_id, _ in seen[key]}
        by_role = defaultdict(int)
        for user_id in people:
            by_role[roles.get(user_id) or "other"] += 1
        features.append(FeatureUse(key=key, label=label, group=group, people=len(people), by_role=dict(by_role), days=len(seen[key])))  # type: ignore[arg-type]
    features.sort(key=lambda f: (-f.people, -f.days, f.label))
    first = await session.scalar(select(func.min(uses.c.day)))
    return AdoptionReport(days=days, since=since, team=dict(team), tracked_since=first, features=features)
