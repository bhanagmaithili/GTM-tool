"""Every touch a prospect has had, whoever made it, but not mail read from a not-synced mailbox: the counts at the top of their
Sequence tab (gtm.modules.mailboxes.privacy)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import String, column, func, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.mailboxes import privacy
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.schemas import Engagement, ManualEmail

_activities = table(
    "activities", column("contact_id", UUID), column("type", String), column("medium", String), column("source", String),
    column("call_outcome", String), column("created_at"), column("metadata", JSONB),
)  # fmt: skip


def manual_email(data: Any) -> ManualEmail | None:
    """The last email a rep logged by hand (Log an email), kept on the prospect."""
    log = data.get("manual_email") if isinstance(data, dict) else None
    if not isinstance(log, dict):
        return None
    try:
        last_at = datetime.fromisoformat(str(log["last_at"]).replace("Z", "+00:00")) if log.get("last_at") else None
    except ValueError:
        last_at = None
    count = log.get("count")
    return ManualEmail(status=log.get("status"), last_at=last_at, count=count if isinstance(count, int) else 0)


async def engagement(session: AsyncSession, contact: ProspectRecord) -> Engagement:
    a = _activities
    event = a.c.metadata["event_type"].astext
    # Rows synced before events were tagged count as sends, as the pre-call brief reads them.
    sent = (a.c.type == "email") & func.coalesce(event, "email_sent").in_(("email_sent", "manual_email_logged"))
    counts = (
        await session.execute(
            select(
                func.count().filter(sent),
                func.count().filter(sent, a.c.source == "sequence"),
                func.count().filter(event == "reply_received"),
                func.count().filter(a.c.type == "call"),
                func.count().filter(a.c.type == "call", a.c.call_outcome == "connected"),
                func.count().filter((a.c.type == "linkedin") | (a.c.medium == "linkedin")),
                func.count().filter(a.c.type == "whatsapp"),
                func.max(a.c.created_at).filter(a.c.type.in_(("call", "email", "linkedin", "whatsapp", "imessage", "video_pitch"))),
            ).where(a.c.contact_id == contact.id, ~privacy.unsynced_email(a))  # nothing read from a not-synced mailbox counts
        )
    ).one()
    return Engagement(
        emails_sent=counts[0], automatic_emails=counts[1], replies=counts[2], calls=counts[3], connected_calls=counts[4],
        linkedin_touches=counts[5], whatsapp_touches=counts[6], last_touch_at=counts[7], email_opens=contact.email_open_count or 0,
        last_opened_at=contact.email_last_opened_at,
    )  # fmt: skip
