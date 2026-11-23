"""What happens when a page reaches the website staging area: the "page is on staging" notification event (X-11: no "Deploy in Framer" task any more, the staged piece is the My day row "Ready to go live in Framer" for the website owner), and closing tasks that already exist.

- The task (only while `one_row.ONE_ROW` is False): one per piece and publish attempt (the key makes a second answer a no-op). It goes to the website owner (the person an admin named for that role in Approval settings; the owner of Framer deploys), else the piece's author, else whoever asked for the publish, the first who is an active Marketing user. It shows in that person's My day (Marketing section) and closes itself when the website check finds the piece live (`close_task`). If nobody is, it must
  still show somewhere (the S3 rule): with a program the Marketing plan knows it stays unassigned with owner role "to_assign" for the Control panel's "Needs a person" queue, else it goes to the first active Marketing head, else admin.
- The alert: the CRM raises the event `content.staged` through the existing notifications service, scoped to Marketing, so only Marketing's own chat space can hear it. No rule exists until an admin makes one in
  Notifications (that is the consent and the switch), and a rule has its own dry run; with no rule nothing is posted. The CRM never posts to a chat space by itself and never sends an email from here.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import chains, one_row, piece_link, publish_audit
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace

logger = logging.getLogger(__name__)
TASK_SOURCE = "content_staged"


def task_key(piece: Piece) -> str:
    return f"content_staged:{piece.id}:{piece.publish_key or 'none'}"


async def _assignee(session: AsyncSession, piece: Piece) -> uuid.UUID | None:
    from gtm.modules.content_sequences import measure_tasks as owners  # lazy: the sequences module imports this one's models

    held = (await chains.holders(session)).get("website_owner")
    for candidate in (uuid.UUID(held) if held else None, piece.author_id, piece.publish_requested_by_id):
        if who := await owners._marketer(session, candidate):
            return who
    return None


async def make_task(session: AsyncSession, piece: Piece, now: datetime) -> bool:
    """The "deploy it in Framer" task, once per attempt. Returns True when it was made; the caller commits. X-11: made no more (the staged piece, publish_state staged or edited, is the one row
    "Ready to go live in Framer" on My day); `one_row.ONE_ROW = False` brings it back."""
    if one_row.ONE_ROW:
        return False
    from gtm.modules.content_sequences import measure_tasks as owners

    key = task_key(piece)
    if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key)) is not None:
        return False
    who, payload = await _assignee(session, piece), None
    if who is None:
        if await owners._on_plan_queue(session, piece.program):
            payload = {"program": piece.program, "channel": piece.channel, "owner_role": "to_assign", "source": TASK_SOURCE}
        else:
            who = await owners._admin_fallback(session)
    task_id = uuid.uuid4()
    text = f"\"{piece.title}\" is on the website staging area. Look at it, then deploy it in Framer. The CRM sees it go live by itself (hourly, or press Refresh status on the piece) and marks it posted.\n\nStaging copy: {piece.staging_url or 'not given yet'}"
    verdict = await publish_audit.gate(session, piece)  # X-10 / G10: blocked = an open serious claims or website finding says why it is not ready to go live; unchecked = nobody has checked it yet (shown, stops nothing); a person can still deploy it
    if verdict.status == publish_audit.BLOCKED:
        text += "\n\nNot ready to go live. Blocked: " + "; ".join(verdict.blockers)
    elif verdict.status == publish_audit.UNCHECKED:
        text += "\n\nNot yet checked: " + (verdict.reason or "the claims and website checks have not looked at this page.")
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=f"Deploy in Framer: {piece.title}"[:500], description=text + ("" if who else "\n\nNobody active owns this piece: an admin hands this task to someone."),
        status="open", priority="medium", source=TASK_SOURCE, system_key=key, assigned_to_id=who, created_by_id=piece.publish_requested_by_id, program=piece.program, channel=piece.channel,
        created_at=now, updated_at=now, action_payload=payload, workspace=workspace.MARKETING))  # fmt: skip
    return True


async def close_task(session: AsyncSession, piece: Piece, now: datetime) -> int:
    """The piece went live: close its open "Deploy in Framer" task (any attempt's key) as completed. Returns how many closed; the caller commits. A task someone already closed is left alone."""
    done = await session.execute(update(tasks).where(tasks.c.system_key.like(f"content_staged:{piece.id}:%"), tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))
    return done.rowcount or 0


async def alert(session: AsyncSession, piece: Piece, now: datetime) -> int:
    """Raise the `content.staged` event; returns how many rules fired (0 while no admin has made a rule). A problem here is logged and never stops the page."""
    try:
        from gtm.modules.notifications import service as notifications
        from gtm.modules.notifications.events import crm_url
        from gtm.modules.notifications.vocabulary import CONTENT_STAGED
    except ImportError:
        return 0
    try:
        async with session.begin_nested():
            return await notifications.emit(session, CONTENT_STAGED, {"workspace": workspace.MARKETING, "tokens": {
                "title": piece.title, "kind": piece.kind.replace("_", " ").capitalize(), "staging_url": piece.staging_url or "", "who": "", "url": crm_url(piece_link.piece_path(piece.id, piece.status))}}, now)
    except Exception:  # noqa: BLE001 - an alert problem must never stop a page reaching staging
        logger.exception("The page-on-staging alert failed; the task and the page go on")
        return 0


async def on_staged(session: AsyncSession, piece: Piece, now: datetime) -> None:
    """A piece just became 'staged': its task, then its alert."""
    await make_task(session, piece, now)
    await alert(session, piece, now)
