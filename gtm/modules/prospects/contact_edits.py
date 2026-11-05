"""Every change someone made to a prospect's phone, email or LinkedIn, newest first, for an admin to look over in bulk
(Rakesh, 5 Nov). Read from ``audit_log``, which a trigger fills on every change to ``contacts`` with who made it. A
prospect's own history shows the same changes; this is the one view across all of them. Changes a job made aren't listed.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select, text

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.service import CONTACT_FIELDS
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime, utc_now_naive

LIMIT = 500
FIELD_LABELS = {"email": "Email", "phone": "Phone", "additional_phones": "Other phones", "linkedin_url": "LinkedIn"}
_EDITS = text(
    "SELECT id, row_id, actor_id, occurred_at, changes FROM audit_log WHERE table_name = 'contacts' AND action = 'update' AND actor_id IS NOT NULL "
    "AND occurred_at >= :since AND changes ?| CAST(:fields AS text[]) ORDER BY occurred_at DESC LIMIT :limit"
)


class ContactEdit(BaseModel):
    occurred_at: UtcDatetime
    actor: PersonRef | None
    prospect_id: uuid.UUID
    prospect: str
    account: str | None
    field: str = Field(description="email, phone, additional_phones or linkedin_url")
    field_label: str
    before: object | None
    after: object | None


def _value(change: object, side: str) -> object | None:
    return change.get(side) if isinstance(change, dict) else None


async def listing(session, actor: Actor, *, days: int = 30) -> list[ContactEdit]:
    if not actor.is_admin:
        raise Forbidden("Only admins review contact edits.")
    rows = (await session.execute(_EDITS, {"since": utc_now_naive() - timedelta(days=days), "fields": sorted(CONTACT_FIELDS), "limit": LIMIT})).all()
    if not rows:
        return []
    people = {row.id: row for row in (await session.execute(
        select(ProspectRecord.id, ProspectRecord.first_name, ProspectRecord.last_name, AccountRecord.name.label("account"))
        .outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id).where(ProspectRecord.id.in_({row.row_id for row in rows}))
    )).all()}  # fmt: skip
    users = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({row.actor_id for row in rows})))).tuples().all())
    edits = []
    for row in rows:
        person = people.get(row.row_id)
        name = " ".join(part for part in (person.first_name, person.last_name) if part) if person else "A deleted prospect"
        for field in sorted(CONTACT_FIELDS & set(row.changes or {})):
            change = row.changes[field]
            edits.append(ContactEdit(
                occurred_at=row.occurred_at, actor=PersonRef(id=row.actor_id, name=users.get(row.actor_id, "Former teammate")),
                prospect_id=row.row_id, prospect=name or "Unnamed prospect", account=person.account if person else None, field=field, field_label=FIELD_LABELS[field],
                before=_value(change, "from"), after=_value(change, "to"),
            ))  # fmt: skip
    return edits
