"""Deal documents and Gmail (spec 53.2): open a file whose stored copy was taken out after 180 days, and the 12-month backfill.

Both go through the mailbox the email was synced from, with that rep's own connection. Nothing here sends or changes mail.
Both only count unless told to apply; the first real run of each waits for Rakesh's word:

    python -m app.services.deal_documents_gmail backfill             # read Gmail and count, change nothing
    python -m app.services.deal_documents_gmail backfill --apply     # file the last 12 months' attachments on their deals
    python -m app.services.deal_documents_gmail offload              # count stored email attachments past 180 days
    python -m app.services.deal_documents_gmail offload --apply      # take their stored copies out (they open from Gmail)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.gmail_inbox import GmailInboxClient
from app.models.activity import Activity
from app.models.deal_document import DealDocument
from app.models.user_email_connection import UserEmailConnection
from gtm.modules.deals import documents
from gtm.modules.mailboxes import privacy

logger = logging.getLogger(__name__)

BACKFILL_MONTHS = 12  # Rakesh, 4 Nov: the last 12 months is enough.

Client = Callable[[UserEmailConnection], GmailInboxClient]


def _client(connection: UserEmailConnection) -> GmailInboxClient:
    return GmailInboxClient(inbox=connection.email_address, token_payload=connection.token_data)


async def _connection(session: AsyncSession, user_id: uuid.UUID) -> UserEmailConnection | None:
    return (await session.execute(select(UserEmailConnection).where(UserEmailConnection.user_id == user_id, UserEmailConnection.is_active.is_(True)))).scalars().first()


def _fetch_one(gmail: GmailInboxClient, gmail_id: str, part_id: str | None, filename: str) -> bytes | None:
    message = gmail.fetch_message(gmail_id)
    if message is None:
        return None
    attachment = documents.pick(message.attachments, part_id, filename)
    if attachment is None:
        return None
    return attachment.data if attachment.data is not None else gmail.fetch_attachment(gmail_id, attachment.attachment_id)


async def fetch_back(session: AsyncSession, doc: DealDocument, client: Client | None = None) -> bytes | None:
    """An offloaded file's bytes from the first mailbox that still has it, checked against its hash; None when none does."""
    client = client or _client
    unsynced = await privacy.unsynced_users(session)  # a mailbox on the not-synced list isn't read (gtm.modules.mailboxes.privacy)
    for where in await documents.gmail_sources(session, doc.id):
        connection = await _connection(session, where.mailbox_user_id) if where.mailbox_user_id and where.mailbox_user_id not in unsynced else None
        if connection is None or not where.gmail_id:
            continue
        try:
            data = await asyncio.to_thread(_fetch_one, client(connection), where.gmail_id, where.part_id, doc.filename)
        except Exception:
            logger.warning("deal documents: fetching %s back from %s failed", doc.id, connection.email_address, exc_info=True)
            continue
        if data and (doc.sha256 is None or documents.sha256(data) == doc.sha256):
            return data
    return None


async def backfill(session: AsyncSession, now: datetime, *, apply: bool, months: int = BACKFILL_MONTHS, client: Client | None = None) -> Counter:
    """Files on email already filed on deals over the last ``months``, through the mailbox each email was synced from.

    Without ``apply`` it only reads Gmail and counts. Each email commits on its own, so a rerun picks up where one stopped.
    Files past 180 days are filed without a stored copy, to open from Gmail like any other."""
    client = client or _client
    counts: Counter = Counter()
    since = now - timedelta(days=30 * months)
    rows = (await session.execute(
        select(Activity.id, Activity.deal_id, Activity.email_message_id, Activity.created_at, Activity.event_metadata)
        .where(Activity.type == "email", Activity.source == "personal_email_sync", Activity.deal_id.isnot(None), Activity.email_message_id.isnot(None), Activity.created_at >= since)
        .order_by(Activity.created_at)
    )).all()  # fmt: skip
    clients: dict[uuid.UUID, GmailInboxClient | None] = {}
    # A mailbox on the not-synced list isn't read (gtm.modules.mailboxes.privacy).
    private = await privacy.unsynced_users(session)
    for activity_id, deal_id, message_id, at, meta in rows:
        counts["emails"] += 1
        raw_user = (meta or {}).get("synced_by_user_id")
        try:
            user_id = uuid.UUID(str(raw_user))
        except ValueError:
            counts["no_mailbox"] += 1
            continue
        if user_id in private:
            counts["not_synced"] += 1
            continue
        if user_id not in clients:
            connection = await _connection(session, user_id)
            clients[user_id] = client(connection) if connection else None
        gmail = clients[user_id]
        if gmail is None:
            counts["no_mailbox"] += 1
            continue
        try:
            gmail_id = await asyncio.to_thread(gmail.find_gmail_id, message_id)
            message = await asyncio.to_thread(gmail.fetch_message, gmail_id) if gmail_id else None
        except Exception:
            logger.warning("deal documents backfill: reading %s failed", message_id, exc_info=True)
            counts["failed"] += 1
            continue
        if message is None:
            counts["not_in_mailbox"] += 1
            continue
        kept = [a for a in message.attachments if documents.worth_keeping(a)]
        counts["files_seen"] += len(kept)
        counts["skipped_images"] += len(message.attachments) - len(kept)
        if not kept:
            continue
        counts["emails_with_files"] += 1
        if not apply:
            counts["bytes_seen"] += sum(a.size for a in kept)
            continue
        added = await documents.from_email(
            session, [deal_id], kept, lambda attachment_id: gmail.fetch_attachment(message.gmail_id, attachment_id),  # noqa: B023  (used at once)
            activity_ids={deal_id: activity_id}, message_id=message_id, from_addr=message.from_addr or None, from_name=message.from_name or None,
            at=at, mailbox_user_id=user_id, gmail_id=message.gmail_id, now=now,
        )  # fmt: skip
        counts["files_added"] += added
        await session.commit()
    return counts


async def _main(command: str, apply: bool, months: int) -> dict:
    from app.database import AsyncSessionLocal, engine

    now = datetime.utcnow()
    async with AsyncSessionLocal() as session:
        if command == "backfill":
            result: dict = dict(await backfill(session, now, apply=apply, months=months))
        else:
            count = await documents.offload(session, now, apply=apply)
            result = {"files": count.files, "bytes": count.bytes}
        if apply:
            await session.commit()
        else:
            await session.rollback()
    await engine.dispose()
    return {"command": command, "applied": apply, **result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["backfill", "offload"])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--months", type=int, default=BACKFILL_MONTHS)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(_main(args.command, args.apply, args.months)), indent=2))
