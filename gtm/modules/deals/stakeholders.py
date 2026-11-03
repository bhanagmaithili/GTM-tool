"""The one way a contact gets onto a deal's stakeholder list.

Every writer that follows a meeting or a thread to its deal (the calendar, tl;dv, the nightly relink, the inbox sync,
the account linker, pre-meeting intelligence, the deal cycle's reply reader) adds the people on it here. A synced person
is added only if they belong to the deal's account (``gtm.platform.account_check``); a person adding someone by hand
always can, and the stakeholder is then marked as theirs so they keep belonging however their address looks.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, column, func, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import account_check
from gtm.platform.account_check import Account
from gtm.platform.types import utc_now_naive
from gtm.platform import workspace

_links = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID), column("role", String), column("added_at", DateTime), column("added_by_user_id", UUID))
_contacts = table("contacts", column("id", UUID), column("email", String), column("company_id", UUID))
_deals = workspace.table("deals", column("id", UUID), column("stakeholder_count"))


async def add_stakeholder(
    session: AsyncSession, deal_id: uuid.UUID, contact_id: uuid.UUID, *, added_by: uuid.UUID | None = None, role: str | None = None,
    account: Account | None = None, now: datetime | None = None,
) -> bool:  # fmt: skip
    """Put the contact on the deal; whether they are on it now. A sync's add is refused for a teammate or someone who isn't
    the account's. Pass ``account`` (from ``account_check.load``) when adding many to the same deal."""
    if added_by is None:
        contact = (await session.execute(select(_contacts.c.email, _contacts.c.company_id).where(_contacts.c.id == contact_id))).first()
        if contact is None:
            return False
        account = account or (await account_check.load(session, [deal_id]))[deal_id]
        if not account.person_belongs(contact.email, contact.company_id, contact_id):
            return False
    values = {"deal_id": deal_id, "contact_id": contact_id, "role": role, "added_at": now or utc_now_naive(), "added_by_user_id": added_by}
    insert = pg_insert(_links).values(**values)
    if added_by is not None:  # someone saying so upgrades a synced stakeholder and keeps the role it already has
        insert = insert.on_conflict_do_update(
            index_elements=["deal_id", "contact_id"], set_={"added_by_user_id": added_by, "role": func.coalesce(insert.excluded.role, _links.c.role)},
        )  # fmt: skip
    else:
        insert = insert.on_conflict_do_nothing(index_elements=["deal_id", "contact_id"])
    await session.execute(insert)
    count = select(func.count()).select_from(_links).where(_links.c.deal_id == deal_id).scalar_subquery()
    await session.execute(update(_deals).where(_deals.c.id == deal_id).values(stakeholder_count=count))
    return True
