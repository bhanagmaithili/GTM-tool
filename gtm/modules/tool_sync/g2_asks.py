"""A6-1 / D40-3, second half: a new G2 review closes the matching open review ask.

A review is matched to ONE account by the reviewer's company name (exactly, after lower-casing and dropping punctuation and legal endings) when that account has exactly one open Review ask (asked, or quiet).
It then closes as Done, by no person, with a note saying which review. Nothing else changes: a declined or finished ask is a person's decision and is never touched, a name that matches no account or several does nothing,
an anonymous review does nothing, and nothing is ever sent. A review is read again on the next run, but a closed ask is no longer open, so a repeat changes nothing.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy.models import AdvocacyAskRecord as Ask
from gtm.modules.marketing.tables import companies

OPEN_STATES = ("asked", "no_response")
ENDINGS = frozenset({"inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "co", "company", "gmbh", "plc", "lp", "llp", "pte", "pvt", "sa", "ag", "bv"})


def norm(name: str | None) -> str:
    words = re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).split()
    while words and words[-1] in ENDINGS:
        words.pop()
    return " ".join(words)


async def close_for(session: AsyncSession, reviews: list[dict[str, Any]], week: date, now: datetime) -> dict[str, int]:
    """The reviews submitted Monday to Sunday of ``week``: close what they match. Returns counts for the dry run."""
    end = week + timedelta(days=6)
    wanted = {norm(r["company"]): r for r in reviews if r.get("company") and week <= r["day"] <= end and norm(r["company"])}
    counts = {"g2_reviews_matched": 0, "g2_asks_closed": 0}
    if not wanted:
        return counts
    by_name: dict[str, list[uuid.UUID]] = {}
    for account_id, name in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.deleted_at.is_(None)))).all():
        if key := norm(name):
            if key in wanted:
                by_name.setdefault(key, []).append(account_id)
    for key, ids in by_name.items():
        if len(ids) != 1:
            continue  # two accounts with one name: never guessed
        open_asks = (await session.scalars(select(Ask).where(Ask.account_id == ids[0], Ask.kind == "review", Ask.status.in_(OPEN_STATES)))).all()
        counts["g2_reviews_matched"] += 1
        if len(open_asks) != 1:
            continue  # none open, or several: left for a person
        review, ask = wanted[key], open_asks[0]
        ask.status, ask.outcome_on, ask.outcome_by_id, ask.updated_at = "done", review["day"], None, now
        ask.outcome_note = f"Closed by the G2 sync: a G2 review from {review['company']} was submitted on {review['day']:%d %b %Y} (review {review['id'] or 'n/a'})."[:500]
        counts["g2_asks_closed"] += 1
    await session.flush()
    return counts
