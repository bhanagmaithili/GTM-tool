"""A prospect replied: who hears, as the reply arrives (the "A prospect replied" rule in Settings → Alerts).

The prospect's SDR (their AE when they have no SDR) is told, unless the reply came into that person's own mailbox,
where they already have it. A reply a rep's mailbox read (``on_email``: who was on it) goes to them and the rule's list
only when it's clearly the account's (a prospect at an account, by their exact address); otherwise only CRM people on
that email hear (gtm.modules.mailboxes.privacy). Nothing comes from a mailbox on the not-synced list. Instantly replies land
in Instantly, so they always reach the owner. The code that sees the reply (mailbox sync, the Instantly webhook)
delivers these the way the hourly alerts are delivered.
"""
from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.alerts import rules
from gtm.modules.alerts.evaluate import _ids
from gtm.modules.alerts.schemas import Alert
from gtm.modules.mailboxes import privacy
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.identity import UserRecord

SNIPPET = 200
# The quoted thread under a reply ("On Tue, … wrote:" and the "> " lines) isn't what they said.
_QUOTED = re.compile(r"(\n\s*On .{0,200}wrote:|\n\s*>).*", re.DOTALL)


def snippet(text: str | None) -> str:
    said = _QUOTED.sub("", text or "").strip()
    said = " ".join(said.split())
    return said if len(said) <= SNIPPET else f"{said[: SNIPPET - 1].rstrip()}…"


async def reply_alerts(session: AsyncSession, *, contact_id: uuid.UUID, received_by: uuid.UUID | None, key: str,
                       subject: str | None = None, text: str | None = None, skip: tuple[uuid.UUID, ...] = (),
                       on_email: tuple[str, ...] | None = None) -> list[Alert]:  # fmt: skip
    """``received_by``: whose mailbox the reply landed in (None for Instantly). ``key``: the reply's own id, so it's told once.
    ``skip``: people already told about this reply another way (the positive-reply suggestion). ``on_email``: the
    addresses a mailbox saw on it (From, To, Cc); only CRM people among them hear."""
    if await privacy.is_unsynced(session, received_by):
        return []
    settings = await rules.settings_if_on(session, "reply_received")
    contact = await session.get(ProspectRecord, contact_id) if settings is not None else None
    if settings is None or contact is None:
        return []
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    owner = contact.sdr_id or (account.sdr_id if account else None) or contact.assigned_to_id or (account.assigned_to_id if account else None)
    wanted = [p for p in dict.fromkeys([owner, *_ids(settings.get("notify"))]) if p and p != received_by and p not in skip]
    if on_email is not None:
        there = await privacy.users_on(session, on_email)
        mapped = contact.company_id is not None and bool(contact.email) and contact.email.strip().lower() in {a.strip().lower() for a in on_email if a}
        wanted = [p for p in dict.fromkeys([*(wanted if mapped else []), *sorted(there, key=str)]) if p != received_by and p not in skip]
    active = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(wanted), UserRecord.is_active.is_(True)))).all()) if wanted else set()
    name = " ".join(p for p in (contact.first_name, contact.last_name) if p) or contact.email or "A prospect"
    title = f"{name} replied" + (f" ({account.name})" if account and account.name else "")
    body = snippet(text) or (subject or "").strip() or "Open their page to read it."
    payload = {"contact_id": str(contact.id), "url": f"/prospects/{contact.id}?tab=activity"}
    return [Alert(user, "reply_received", title, body, f"alert:reply:{key}", payload) for user in wanted if user in active]
