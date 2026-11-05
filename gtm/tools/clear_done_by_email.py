"""Clear the deal-cycle reminders already open whose job an email has done (P0, 4 Nov: the Anaqua case). Lists them unless told to apply.

From the deploy on, each email filed on a deal clears what it completes as it arrives (gtm.modules.dealcycle.emails). This is
for what was open before: each deal with a waiting draft, an open commitment or an open reminder, against its emails of the
last 60 days, oldest first, by the same rules (mail not clearly an account's clears drafts and reminders, is never read by the
AI, and prints without its subject). Nothing is sent.

The dry run is read-only (SELECTs): it lists each draft and reminder an email would clear, with that email, and how many
commitments --apply would check. Checking a commitment is a yes/no AI read inside the AI budget, so only --apply runs it, and a
commitment it can't read stays open. --apply waits for Rakesh's own word.

    python -m gtm.tools.clear_done_by_email              # the list, changing nothing
    python -m gtm.tools.clear_done_by_email --apply      # clear them, each with its email as proof
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import emails, kept
from gtm.modules.dealcycle.models import CommitmentRecord, DealDraftRecord, ReminderRecord
from gtm.modules.dealcycle.vocabulary import EMAIL, ITEM_TAG, OPEN, OPEN_DRAFTS
from gtm.modules.mailboxes import privacy
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive

LOOK_BACK = timedelta(days=60)


async def _deals(session: AsyncSession) -> set:
    drafts = select(DealDraftRecord.deal_id).where(DealDraftRecord.status.in_(OPEN_DRAFTS), DealDraftRecord.channel == EMAIL)
    commitments = select(CommitmentRecord.deal_id).where(CommitmentRecord.status == OPEN)
    tags = select(ReminderRecord.deal_id).where(ReminderRecord.item_type == ITEM_TAG, ReminderRecord.resolved_at.is_(None))
    return {row for query in (drafts, commitments, tags) for row in (await session.scalars(query)).all()}


async def sweep(session: AsyncSession, now: datetime, *, apply: bool, check: emails.Check = kept.check) -> tuple[list[tuple[emails.Cleared, emails.Proof]], Counter]:
    """What the deals' emails have already done, cleared with ``apply``. The caller commits."""
    asked: Counter = Counter()

    async def dry(session: AsyncSession, promise: str, email: str, **_) -> None:
        asked["commitment checks --apply would run"] += 1
        return None

    found: list[tuple[emails.Cleared, emails.Proof]] = []
    seen: set[str] = set()
    for deal_id in await _deals(session):
        rows = (await session.execute(
            select(emails.activities.c.id, emails.activities.c.email_subject, emails.activities.c.created_at)
            .where(emails.activities.c.deal_id == deal_id, emails.activities.c.type == "email", emails.activities.c.created_at >= now - LOOK_BACK).order_by(emails.activities.c.created_at)
        )).all()  # fmt: skip
        for row in rows:
            for item in await emails.on_email(session, row.id, now, check=check if apply else dry, apply=apply):
                if item.item_id not in seen:
                    seen.add(item.item_id)
                    # Whoever runs it is nobody's mailbox: a subject only for clearly mapped mail (mailboxes.privacy).
                    shown = row.email_subject if row.id in await privacy.mapped_emails(session, [row.id]) else None
                    found.append((item, emails.Proof(row.id, shown, row.created_at)))
                    asked[item.kind] += 1
    return found, asked


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        found, asked = await sweep(session, utc_now_naive(), apply=apply)
        for item, proof in found:
            print(f"{item.kind:10} {item.label[:90]:90} <- {proof.at:%Y-%m-%d} {proof.subject or '(no subject)'}")
        print(dict(asked) or "Nothing to clear.")
        if apply:
            await session.commit()
            print("Cleared.")
        else:
            await session.rollback()
            print("Dry run: nothing changed. --apply clears these (and checks the commitments) on Rakesh's word.")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Clear them. Without it, only the list.")
    asyncio.run(main(parser.parse_args().apply))
