"""Owners and approvers that are roles, not users (Ask 2): resolved per item to a real person, or left unassigned for the admin queue.

``resolve`` is the one seam to the Marketing workspace's shared role-resolution function (chains-roles). Until that lands it knows only the Account owner of a
linked account; every other role resolves to nobody, so it shows as Unassigned and waits for an admin to choose a person. Do not grow a second resolver here:
swap the body of ``resolve`` for a call to the shared one.
"""
from __future__ import annotations

import uuid

from sqlalchemy import column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.vocabulary import ROLES
from gtm.platform.errors import Unprocessable

_companies = table("companies", column("id", UUID), column("assigned_to_id", UUID))


def check(role: str | None) -> str | None:
    if not role:
        return None
    if role not in ROLES:
        raise Unprocessable("That isn't a role an owner or approver can have.")
    return role


def label(role: str | None) -> str | None:
    return ROLES.get(role or "")


async def resolve(session: AsyncSession, role: str | None, *, account_id: uuid.UUID | None = None) -> uuid.UUID | None:
    """The person a role means for this item, or None while nobody can be named."""
    if role == "account_owner" and account_id is not None:
        return await session.scalar(select(_companies.c.assigned_to_id).where(_companies.c.id == account_id))
    return None
