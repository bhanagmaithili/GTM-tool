"""Owners and approvers that are roles, not users (Ask 2): resolved per item to a real person, or left unassigned for the admin queue.

``resolve`` is the one seam to the Marketing workspace's shared role function (gtm.modules.content.roles, live since train 326): Account owner follows the linked account,
and Product, Client step and Named answerer are the people an admin named in Settings, Approval settings. The other roles (Demo team, To assign, Host to name, Marketing
agent) have no one behind them, so they stay Unassigned on the admin queue until a person is chosen. There is no second resolver here.
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import chains, roles as shared
from gtm.modules.marketing_plan.vocabulary import ROLES
from gtm.platform.errors import Unprocessable


def check(role: str | None) -> str | None:
    if not role:
        return None
    if role not in ROLES:
        raise Unprocessable("That isn't a role an owner or approver can have.")
    return role


def label(role: str | None) -> str | None:
    return ROLES.get(role or "")


# My role keys to the shared function's (Client step is its "client"); a role with no entry has nobody behind it.
_SHARED = {"account_owner": "account_owner", "product": "product", "client_step": "client", "named_answerer": "named_answerer"}


async def resolve(session: AsyncSession, role: str | None, *, account_id: uuid.UUID | None = None) -> uuid.UUID | None:
    """The person a role means for this item, or None while nobody can be named."""
    key = _SHARED.get(role or "")
    if key is None:
        return None
    return await shared.resolve(session, key, account_id=account_id, holders=await chains.holders(session))
