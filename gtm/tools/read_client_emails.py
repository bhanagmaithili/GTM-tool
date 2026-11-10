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
    python -m gtm.tools.read_client_emails --reread-waiting          # the count and the cost of re-reading
    python -m gtm.tools.read_client_emails --reread-waiting --apply  # re-read the emails that leave deals "waiting on us" and keep the new answers

--reread-waiting is for after the prompt changed (10 Nov, Leadoo): the one email that leaves each deal "waiting on us" is read again and
its stored answer replaced. A handful of emails, a fraction of a cent.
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


async def waiting(session: AsyncSession, now: datetime) -> list:
    """The email that leaves each open deal "waiting on us": the client's newest message that needs an answer, by the engagement rule."""
    from gtm.modules.dealcycle.vocabulary import CLOSED
    from gtm.modules.deals.models import DealRecord
    from gtm.modules.engagement import service

    ids = list((await session.scalars(select(DealRecord.id).where(DealRecord.deleted_at.is_(None), DealRecord.pipeline_type == "deal", DealRecord.stage.not_in(CLOSED)))).all())
    board = await service.board(session, ids, now)
    return [summary.last_asking.activity_id for summary, _ in board.values() if summary.state == "waiting_on_us" and summary.last_asking and summary.last_asking.activity_id]


async def main(apply: bool, days: int, reread_waiting: bool = False) -> None:
    async with get_session_factory()() as session:
        now = utc_now_naive()
        if reread_waiting:
            found = await waiting(session, now)
            print(f"{len(found)} emails leave deals 'waiting on us': about ${estimate(len(found)):.5f} to read them again ({get_settings().meddpicc_read_model}).")
            if apply:
                for activity_id in found:
                    await emails.on_email(session, activity_id, now, read=answer.read, reread=True)
                await session.commit()
                print("Read again; the new answers replace the stored ones. Any that couldn't be read keep what they had.")
            else:
                await session.rollback()
                print("Dry run: nothing changed. --apply re-reads them.")
            await get_engine().dispose()
            return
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
    parser.add_argument("--reread-waiting", action="store_true", help="Read again the email that leaves each deal waiting on us, replacing its stored answer.")
    arguments = parser.parse_args()
    asyncio.run(main(arguments.apply, arguments.days, arguments.reread_waiting))
