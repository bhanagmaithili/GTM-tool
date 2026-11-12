"""Engage on LinkedIn items from Sales Navigator (spec 48.6).

Of an SDR and AE pair only one has Sales Navigator, and both act on what it finds. So a signal someone can engage with (they posted,
commented, changed job or were promoted) makes one item for the account's AE and one for its SDR, whoever captured it. Each rep closes
their own. A lead saved or viewed is on the account's timeline and makes no item.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import column, select, table
from sqlalchemy.dialects.postgresql import UUID, insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_watch.models import EngageItemRecord
from gtm.platform.identity import UserRecord

_partner = table("company_workspace", column("company_id", UUID(as_uuid=True)), column("workspace"), column("ae_id", UUID(as_uuid=True)))

ROUTE = "salesnav"
# What there is to engage on, and how: comment on what they wrote, or congratulate them.
ENGAGEABLE = {
    "post": ("posted", "Comment on what they wrote with a point of view of your own. Leave Beacon out of it."),
    "comment": ("commented on a post", "Reply to their comment, or comment on the same post, with something useful."),
    "job_change": ("started a new role", "Congratulate them, and ask what they want to get done first."),
    "promotion": ("was promoted", "Congratulate them, and ask what changes with the new role."),
}
# An account-level alert (the company posted, or is preparing for growth) has nobody to engage: the company is the news (5 Nov).
ACCOUNT_NEWS = ("has news on LinkedIn", "Like or comment on what the company shared, or use it as a reason to reach out to your contacts there.")
# Sales Navigator news goes stale: an item stays on the list a week.
LASTS = timedelta(days=7)


def engageable(signal_type: str) -> bool:
    return signal_type in ENGAGEABLE


async def make(
    session: AsyncSession, *, signal_id: uuid.UUID, signal_type: str, company_id: uuid.UUID, person: str | None, person_url: str | None,
    post_url: str | None, detail: str | None, strength: str, now: datetime, account_alert: bool = False, company_url: str | None = None,
) -> int:  # fmt: skip
    """One item each for the account's AE and SDR, as they are now. Returns how many were made. An account alert makes one too, linked to
    the company's post if there is one, else to the company on LinkedIn."""
    if not (engageable(signal_type) or account_alert):
        return 0
    account = await session.get(AccountRecord, company_id)
    owners = list(dict.fromkeys(owner for owner in (account.assigned_to_id, account.sdr_id) if owner)) if account is not None else []
    if account is not None and not owners:
        # An account only Partnerships works: its active partner AE gets the item (13 Nov), on their Partnerships My day.
        partner = await session.scalar(
            select(_partner.c.ae_id).join(UserRecord, UserRecord.id == _partner.c.ae_id).where(_partner.c.company_id == company_id, _partner.c.workspace == "partner", UserRecord.is_active.is_(True))
        )
        owners = [partner] if partner else []
    did, angle = ACCOUNT_NEWS if account_alert else ENGAGEABLE[signal_type]
    if account_alert:
        why = f"{account.name} {did}." if account is not None else f"The company {did}."
        kind, person, person_url = ("post" if post_url else "account"), None, company_url
    else:
        who = person or "Someone"
        why = f"{who} at {account.name} {did}." if account is not None else f"{who} {did}."
        kind = "post" if post_url and signal_type in ("post", "comment") else "profile"
    made = 0
    for owner in owners:
        values = dict(
            id=uuid.uuid4(), post_ref=None, signal_ref=signal_id, company_id=company_id, user_id=owner, route=ROUTE, kind=kind,
            category="high_intent" if strength == "strong" else None, sub_type=signal_type, high_intent=strength == "strong", deal_risk=False, priority=2 if strength == "strong" else 3,
            why=f"{why} {detail[:500]}" if detail else why, engage_angle=angle, person_name=person, person_url=person_url, created_at=now, expires_at=now + LASTS, is_test=False,
        )  # fmt: skip
        done = await session.execute(insert(EngageItemRecord).values(**values).on_conflict_do_nothing())
        made += done.rowcount or 0
    return made
