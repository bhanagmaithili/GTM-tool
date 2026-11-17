"""Fills ``call_mentions`` from what meetings already store, and reads it back for the intelligence agent.

Read-only on meetings: nothing is changed there. Sales and Partnerships meetings are both read on purpose; each mention carries the kind of
the meeting's own workspace. Only the short topic, competitor and question strings are kept. ``quote_excerpt`` is always empty (Rakesh's call).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, String, Text, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID, insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.call_mentions import competitors, labels, rules
from gtm.modules.client_facts import anonymise
from gtm.modules.call_mentions.models import CallMentionRecord as Mention
from gtm.platform.types import utc_now_naive

_meetings = table(
    "meetings", column("id", UUID), column("company_id", UUID), column("scheduled_at"), column("status", String), column("is_internal", Boolean),
    column("ai_summary", Text), column("next_steps", Text), column("mom_draft", Text), column("workspace", String), column("title", String),
)  # fmt: skip
SALES, PARTNER = "sales", "partner"
_companies = table("companies", column("id", UUID), column("name", String))


def _kind(workspace: str | None) -> str:
    return PARTNER if (workspace or "").lower().startswith("partner") else SALES


def _own(value: str | None, title: str | None) -> str | None:
    """The sync writes the title when it has no summary; that is not what was said."""
    text = (value or "").strip()
    return text if text and text != (title or "").strip() else None


async def refresh(session: AsyncSession, days: int, now: datetime | None = None) -> int:
    """Reads the last ``days`` days of held, external meetings and adds the mentions not yet stored. Returns how many were added."""
    now = now or utc_now_naive()
    names = await competitors.names(session)
    rows = (await session.execute(
        select(_meetings).where(
            _meetings.c.scheduled_at >= now - timedelta(days=days), _meetings.c.scheduled_at <= now, _meetings.c.is_internal.is_not(True),
            func.coalesce(_meetings.c.status, "") != "cancelled", or_(_meetings.c.ai_summary.is_not(None), _meetings.c.next_steps.is_not(None), _meetings.c.mom_draft.is_not(None)),
        )
    )).all()  # fmt: skip
    added = 0
    for row in rows:
        found = rules.read([_own(row.ai_summary, row.title), _own(row.next_steps, row.title), _own(row.mom_draft, row.title)], names)
        for item in found:
            result = await session.execute(
                insert(Mention).values(
                    meeting_id=row.id, account_id=row.company_id, kind=_kind(row.workspace), topic=item.topic, competitor=item.competitor, question=item.question,
                    meeting_at=row.scheduled_at, extracted_at=now,
                ).on_conflict_do_nothing(constraint="uq_call_mentions_key")
            )  # fmt: skip
            added += result.rowcount or 0
    await session.flush()
    return added


async def mentions_for_window(session: AsyncSession, days: int, *, refresh_first: bool = True) -> list[dict[str, Any]]:
    """call_mentions for the intelligence agent: [{date, account, kind, topic, competitor, question, quote_excerpt}], newest first.

    ``account`` follows the approved-facts rule (``labels``): an anonymised customer's stand-in words, a named customer's real name, and "a customer"
    for anyone with no approved fact (no name). Where the name is hidden it is also scrubbed out of the topic and question. No account id leaves (it would
    let the caller look the name up). ``quote_excerpt`` is ALWAYS the empty string, and no call text is returned."""
    if refresh_first:
        await refresh(session, days)
    since = utc_now_naive() - timedelta(days=days)
    rows = (await session.execute(
        select(Mention, _companies.c.name).outerjoin(_companies, _companies.c.id == Mention.account_id)
        .where(Mention.meeting_at >= since).order_by(Mention.meeting_at.desc(), Mention.topic, Mention.competitor, Mention.question)
    )).all()  # fmt: skip
    words = await labels.labels(session, {record.account_id: name for record, name in rows if record.account_id})
    out: list[dict[str, Any]] = []
    for record, name in rows:
        label = words.get(record.account_id, anonymise.GENERIC) if record.account_id else anonymise.GENERIC
        hidden = label != name  # the real name is not what goes out: take it out of the short strings too
        names = anonymise.names_for(name) if hidden and name else []
        out.append({
            "date": (record.meeting_at.date().isoformat() if record.meeting_at else None), "account": label, "kind": record.kind,
            "topic": (anonymise.scrub(record.topic, names, label) or None) if record.topic else None,
            "competitor": record.competitor or None,
            "question": (anonymise.scrub(record.question, names, label) or None) if record.question else None, "quote_excerpt": "",
        })
    return out
