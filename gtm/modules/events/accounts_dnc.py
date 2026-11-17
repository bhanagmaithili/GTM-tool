"""The event's own do-not-contact list (E47-2): kept when an import is committed, and applied when a sequence is started from the event.

The import already leaves listed companies off the event's list. This keeps the list itself, so a person whose email, or whose company's domain, is on it is
never started in a sequence from this event, and is listed as left out with the reason. Nothing is sent and nobody is changed: it only stops a start.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.accounts_models import EventDncRecord
from gtm.modules.events.accounts_schemas import ImportIn
from gtm.modules.sourcing.names import root_domain
from gtm.platform import workspace

REASON = "On this event's do-not-contact list."
_SKIP = ("domain", "email", "domains", "emails")


def read(body: ImportIn) -> tuple[set[str], set[str]]:
    """The list's company domains and its emails, lower case."""
    tokens = [t.strip().lower() for t in body.do_not_contact]
    if body.do_not_contact_text:
        tokens += [t.strip().lower() for t in re.split(r"[\s,;]+", body.do_not_contact_text.lstrip("﻿"))]
    domains: set[str] = set()
    emails: set[str] = set()
    for token in tokens:
        if not token or token in _SKIP:
            continue
        if "@" in token:
            emails.add(token)
        elif root_domain(token):
            domains.add(root_domain(token))
    return domains, emails


async def save(
    session: AsyncSession, event_id: uuid.UUID, body: ImportIn, actor_id: uuid.UUID | None, now: datetime
) -> int:
    """Keep the list that came with a committed import (a value already kept is left as it was). Returns how many values it holds. The caller commits."""
    domains, emails = read(body)
    rows = [{"id": uuid.uuid4(), "event_id": event_id, "workspace": workspace.current(session), "kind": kind, "value": value, "filename": body.filename, "created_by_id": actor_id, "created_at": now}
            for kind, values in (("domain", domains), ("email", emails)) for value in sorted(values)]  # fmt: skip
    if rows:
        await session.execute(
            insert(EventDncRecord).values(rows).on_conflict_do_nothing(constraint="uq_event_dnc_value")
        )
    return len(rows)


async def listed(session: AsyncSession, event_id: uuid.UUID) -> tuple[set[str], set[str]]:
    rows = (
        await session.execute(
            select(EventDncRecord.kind, EventDncRecord.value).where(
                EventDncRecord.event_id == event_id, workspace.mine(EventDncRecord.workspace, session)
            )
        )
    ).all()
    return {v for k, v in rows if k == "domain"}, {v for k, v in rows if k == "email"}


def blocked(person: Any, account_domain: str | None, domains: set[str], emails: set[str]) -> bool:
    """Is this person on the list: by email, by the domain of their email, or by their company's domain."""
    email = (getattr(person, "email", None) or "").strip().lower()
    if email and (email in emails or (root_domain(email.rsplit("@", 1)[-1]) or "") in domains):
        return True
    return bool(account_domain and (root_domain(account_domain) or "") in domains)
