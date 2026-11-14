"""Cutting a list by tag. Only tags the viewer may see count: theirs, or shared with the team (a private tag of someone else matches nothing)."""
from __future__ import annotations

import uuid
from collections.abc import Collection

from sqlalchemy import exists, or_, select, tuple_

from gtm.modules.rep_tags.models import TagExclusionRecord as X
from gtm.modules.rep_tags.models import TagLinkRecord as L
from gtm.modules.rep_tags.models import TagRecord as T
from gtm.platform import workspace


def usable(user_id: uuid.UUID, tag_ids: Collection[uuid.UUID]):
    """The picked tags the viewer may see, in the workspace being worked in."""
    return select(T.id).where(T.id.in_(list(tag_ids)), or_(T.owner_id == user_id, T.shared.is_(True)), workspace.mine(T.workspace))


def account_tagged(user_id: uuid.UUID, tag_ids: Collection[uuid.UUID], company_col):
    """The account itself carries one of the tags. (A person's own tag is found on the Prospects list.)"""
    return company_col.in_(select(L.company_id).where(L.company_id.is_not(None), L.tag_id.in_(usable(user_id, tag_ids))))


def person_tagged(user_id: uuid.UUID, tag_ids: Collection[uuid.UUID], contact_col, company_col):
    """The person carries one of the tags: their own, or their account's unless they were taken off it. Two plain lookups, not one join across both."""
    ok = usable(user_id, tag_ids)
    own = contact_col.in_(select(L.contact_id).where(L.contact_id.is_not(None), L.tag_id.in_(ok)))
    through = exists().where(L.company_id == company_col, L.tag_id.in_(ok), tuple_(L.tag_id, contact_col).not_in(select(X.tag_id, X.contact_id)))
    return or_(own, through)
