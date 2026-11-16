"""Who a named role means, resolved on the server. One small function, so other Marketing screens (the Control panel) can reuse it.

account_owner = the owner of a customer account; author = whoever drafted the piece; byline = the person a founder or leader post is written for; product, client (the person who gets the client's own sign-off) and named_answerer = the person an admin named for that role in the Marketing
approval settings. A role with nobody behind it resolves to None and the caller decides (an optional step is skipped, a required one stops with a plain message).
"""
from __future__ import annotations

import uuid
from typing import Literal, get_args

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing.tables import companies

Role = Literal["account_owner", "author", "byline", "product", "client", "named_answerer"]
ROLES: tuple[str, ...] = get_args(Role)
HOLDER_ROLES = ("product", "client", "named_answerer", "website_owner")  # the roles an admin names a person for; website_owner is not an approval-chain step: it is who sees the staged page as the "Ready to go live in Framer" row (X-11; before that, who got the "Deploy in Framer" task)
WORDS = {"account_owner": "the account owner", "author": "the piece's author", "byline": "the person the post is for", "product": "the product reviewer", "client": "the person who gets the client's sign-off", "named_answerer": "the named answerer", "website_owner": "the website owner"}


async def resolve(session: AsyncSession, role: str, *, account_id: uuid.UUID | None = None, author_id: uuid.UUID | None = None, byline_id: uuid.UUID | None = None, holders: dict[str, str] | None = None) -> uuid.UUID | None:
    """The user behind this role for this piece or account, or None when there is nobody yet."""
    if role == "account_owner":
        return (await session.execute(select(companies.c.assigned_to_id).where(companies.c.id == account_id))).scalar() if account_id else None
    if role == "author":
        return author_id
    if role == "byline":
        return byline_id
    who = (holders or {}).get(role)
    return uuid.UUID(who) if who else None
