"""Read the client emails of the last days for whether they need an answer, so "waiting on us" is right for what arrived before the read existed.

From the deploy on, each client email filed on a deal is read once as it arrives (gtm.modules.engagement.answer) and the answer is
kept on it. This is for the ones already there: each deal's client emails of the last 14 days with no stored read, newest first.
Mail not clearly an account's is never read (mailboxes.privacy). Nothing is sent.

The dry run is read-only (SELECTs): it counts what --apply would read, and what that would cost at the model's prices. --apply
asks the small model once per email (inside the workspace's AI budget and the daily cap; each read is a row in AI usage) and keeps
the answers on the emails: it writes, so it waits for Rakesh's own word.

    python -m gtm.tools.read_client_emails              # the count and the cost, changing nothing
    python -m gtm.tools.read_client_emails --apply      # read them and keep the answers
    python -m gtm.tools.read_client_emails --days 7
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import emails
from gtm.modules.engagement import answer
from gtm.modules.engagement.rules import email_side
from gtm.modules.mailboxes import privacy
from gtm.platform.config import get_settings
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive

DAYS = 14
TOKENS_IN, TOKENS_OUT = 450, 40  # a read: the instructions, the subject and the first words of the message; one short answer


async def unread(session: AsyncSession, now: datetime, days: int) -> list:
    a = emails.activities
    rows = (await session.execute(
        select(a.c.id, a.c.email_from, a.c.email_to, a.c.email_cc, a.c.email_bcc, a.c.email_subject, a.c.content, a.c.metadata, a.c.source, a.c.created_at, a.c.created_by_id, a.c.contact_id)
        .where(a.c.type == "email", a.c.deal_id.is_not(None), a.c.created_at >= now - timedelta(days=days), a.c.metadata["needs_answer"].is_(None)).order_by(a.c.created_at.desc())
    )).all()  # fmt: skip
    mapped = await privacy.mapped_emails(session, [row.id for row in rows])
    return [row for row in rows if row.id in mapped and email_side(row) == "client"]


def estimate(count: int) -> float:
    """Dollars, from the model's own prices (USD per million tokens, input and output)."""
    from gtm.platform.ai import _price

    price = _price(get_settings().meddpicc_read_model)
    return count * (TOKENS_IN * price[0] + TOKENS_OUT * price[1]) / 1_000_000


async def main(apply: bool, days: int) -> None:
    async with get_session_factory()() as session:
        now = utc_now_naive()
        rows = await unread(session, now, days)
        print(f"{len(rows)} client emails of the last {days} days have no read yet: about ${estimate(len(rows)):.4f} to read them ({get_settings().meddpicc_read_model}).")
        if apply:
            for row in rows:
                await emails.on_email(session, row.id, now, read=answer.read)
            await session.commit()
            print(f"Read {len(rows)} emails; the answers are kept on them. Any that couldn't be read stay as they were (the plain reading applies).")
        else:
            await session.rollback()
            print("Dry run: nothing changed. --apply reads them on Rakesh's word.")
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Read them and keep the answers. Without it, only the count and the cost.")
    parser.add_argument("--days", type=int, default=DAYS)
    arguments = parser.parse_args()
    asyncio.run(main(arguments.apply, arguments.days))
