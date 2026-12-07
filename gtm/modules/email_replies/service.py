"""Email replies: keep each reply once, sort it (classify.py), do what its kind says, and give the ones that need a person to the owner of the email that started the thread.

A reply is read only when it belongs to a thread or a person the CRM knows (the caller checks that): the rest of a mailbox is never stored. What is done, by kind:
- a bounce is logged (the sync already marks the address); three soft bounces in 30 days are noted as a hard bounce;
- an automatic reply is logged, with the return date or the person it names;
- a real reply that asks to be removed or says not interested is logged on the lead (the scoring reads it: -50 and Unsubscribed); Not now is logged for a follow-up;
- Interested or Meeting at 85% or above from a connected AI labeller makes the lead by itself; anything else that needs a decision goes to the owner's "Email replies to sort" list, where a person makes the lead or says it is not one, with a reason.
One reply never makes two leads: a reply is matched on its message id. Nothing here sends an email."""
from __future__ import annotations

import logging
import uuid
from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.email_replies import classify
from gtm.modules.email_replies.models import EmailReplyRecord as Reply
from gtm.modules.intake import activity
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.lead_scoring import service as scoring
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable

SOURCE_CHANNEL = {"mass": "Mass email", "abm": "ABM email", "sdr": "SDR email", "ae": "AE email"}
KIND_OF_MAILBOX = ("sdr", "ae", "mass", "abm")
NEEDS_A_PERSON = ("interested", "meeting", "question", "wrong_person", "unclear")
LOGGED_ON_LEAD = {"remove": ("unsubscribe", "Asked to be removed"), "not_interested": ("not_interested", "Replied: not interested"), "interested": ("email_reply", "Replied to an email"), "meeting": ("meeting_request", "Asked for a meeting by email")}
SOFT_LIMIT = 3  # soft bounces to the same address within 30 days count as a hard one


async def _lead_by_email(session: AsyncSession, email: str) -> Lead | None:
    return await session.scalar(select(Lead).where(func.lower(Lead.email) == email.lower(), Lead.is_test.is_(False)).order_by(Lead.received_at.desc()).limit(1))


def _log(session: AsyncSession, lead: Lead | None, kind: str, summary: str, reply: Reply, now: datetime) -> None:
    if lead is not None:
        activity.add(session, lead.id, kind, summary, detail={"ident": reply.message_id, "reply_id": str(reply.id), **({"label": reply.label} if reply.label else {})}, at=reply.received_at)


DUTY_OF_MAILBOX = {"mass": "replies_mass", "abm": "replies_abm"}  # who sorts the replies to a mass or an ABM email: the person named for it in Lead scoring's "Who decides" (an SDR's or AE's own replies go to that SDR or AE)


async def owner_for(session: AsyncSession, mailbox_kind: str) -> uuid.UUID | None:
    """The person named to sort replies of this kind of email, or None while nobody is named (then only admins see them under Everyone)."""
    from gtm.modules.lead_scoring import access

    duty = DUTY_OF_MAILBOX.get(mailbox_kind)
    named = (await access.named(session)).get(duty or "") or []
    return named[0] if named else None


async def fill_owners(session: AsyncSession) -> int:
    """Give the replies to mass and ABM emails that have no owner yet to the person now named for them. Run when the names are saved."""
    given = 0
    for kind in DUTY_OF_MAILBOX:
        owner = await owner_for(session, kind)
        if owner is None:
            continue
        rows = (await session.scalars(select(Reply).where(Reply.mailbox_kind == kind, Reply.owner_id.is_(None)))).all()
        for row in rows:
            row.owner_id = owner
        given += len(rows)
    await session.flush()
    return given


async def record(
    session: AsyncSession, *, mailbox_kind: str, owner_id: uuid.UUID | None, message_id: str, thread_id: str | None, sender: str, subject: str, answered_subject: str | None, headers: dict[str, str], text: str, received_at: datetime,
    now: datetime, is_bounce_report: bool = False, bounce_kind: str | None = None,
) -> Reply | None:  # fmt: skip
    """Keep this reply and do what its kind says. Returns the row, or None when this message was already kept."""
    if mailbox_kind not in KIND_OF_MAILBOX:
        raise Unprocessable("A reply comes from an SDR, AE, mass or ABM email.")
    if await session.scalar(select(Reply.id).where(Reply.message_id == message_id)):
        return None
    owner_id = owner_id or await owner_for(session, mailbox_kind)
    who = classify.address(sender) or sender.lower()
    verdict = classify.classify(sender=who, subject=subject, headers=headers, text=text, today=now.date(), is_bounce_report=is_bounce_report)
    if bounce_kind in ("hard_bounce", "soft_bounce", "our_side") and verdict.check == "bounce":
        verdict = replace(verdict, kind=bounce_kind)  # a platform that says which kind it was (Brevo) is believed over a guess from the text
    clean = classify.new_text(text) if verdict.check == "real" else ""
    row = Reply(
        id=uuid.uuid4(), message_id=message_id[:300], thread_id=thread_id, mailbox_kind=mailbox_kind, owner_id=owner_id, from_email=who, subject=subject, answered_subject=answered_subject, preview=classify.preview(clean) or None, body=clean[:4000] or None,
        received_at=received_at, verdict=verdict.check, kind=verdict.kind, away_until=verdict.away_until, note=verdict.note, state="placed", created_at=now,
    )  # fmt: skip
    if verdict.label is not None:
        row.label = row.original_label = verdict.label.label
        row.confidence, row.basis, row.labelled_by = verdict.label.confidence, verdict.label.basis, verdict.label.by
    lead = await _lead_by_email(session, who)
    if verdict.check == "bounce" and verdict.kind == "soft_bounce":
        earlier = int(await session.scalar(select(func.count()).select_from(Reply).where(Reply.from_email == who, Reply.kind == "soft_bounce", Reply.received_at >= received_at - timedelta(days=30))) or 0)
        if earlier + 1 >= SOFT_LIMIT:
            row.kind, row.note = "hard_bounce", f"{SOFT_LIMIT} soft bounces within 30 days: counted as a hard bounce."
    session.add(row)
    await session.flush()
    if verdict.check == "real" and row.label:
        if row.label in LOGGED_ON_LEAD and row.label not in ("interested", "meeting"):
            _log(session, lead, *LOGGED_ON_LEAD[row.label], row, now)
        if row.label in NEEDS_A_PERSON:
            if row.label in ("interested", "meeting") and (row.confidence or 0) >= classify.AUTO_THRESHOLD and row.labelled_by == "ai":
                await make_lead(session, None, row, now, automatic=True)
            else:
                row.state = "to_sort"
        elif row.label == "not_now":
            row.note = "Not now: nurture, and a follow-up for the owner."
        elif row.label == "not_interested":
            row.note = "Not interested: -50 on the lead's score, for review."
        elif row.label == "remove":
            row.note = "Asked to be removed: do not contact."
    await session.flush()
    from gtm.modules import demand_nudges

    try:
        async with session.begin_nested():
            await demand_nudges.interested_reply(session, row, "marketing" if mailbox_kind in ("mass", "abm") else "sales")  # the owner hears it as it arrives
    except Exception:  # noqa: BLE001  a bell that can't be written never loses the reply
        logging.getLogger(__name__).exception("could not tell the owner about reply %s", row.id)
    return row


async def _contact(session: AsyncSession, email: str) -> ProspectRecord | None:
    return await session.scalar(select(ProspectRecord).where(func.lower(ProspectRecord.email) == email.lower()).limit(1))


async def make_lead(session: AsyncSession, actor: Actor | None, reply: Reply, now: datetime, *, automatic: bool = False) -> Lead:
    """The reply becomes a lead (or updates the person's lead). An SDR or AE thread makes a Sales-sourced lead, which the Overview keeps out of the MQL total; a mass or ABM thread makes a marketing one."""
    if reply.verdict != "real":
        raise Conflict("Only a real reply can make a lead.")
    if reply.state == "lead_made" and reply.lead_id:
        raise Conflict("This reply already made a lead.")
    lead = await _lead_by_email(session, reply.from_email)
    if lead is None:
        contact = await _contact(session, reply.from_email)
        lead = Lead(
            id=uuid.uuid4(), source="api", channel="Email reply", form="email_reply", external_id=reply.message_id[:200], email=reply.from_email, first_name=(contact.first_name if contact else None) or reply.from_email.partition("@")[0],
            last_name=contact.last_name if contact else None, title=contact.title if contact else None, domain=reply.from_email.rpartition("@")[2] or None, account_id=contact.company_id if contact else None, status="pending", raw={"lead_type": "other"},
            attribution={"touch_channel": SOURCE_CHANNEL[reply.mailbox_kind], "touch_group": "Email", "sourced_by": "sales" if reply.mailbox_kind in ("sdr", "ae") else "marketing"},
        )  # fmt: skip
        session.add(lead)
        await session.flush()
    kind, summary = LOGGED_ON_LEAD.get("meeting" if reply.label == "meeting" else "interested")  # type: ignore[misc]
    _log(session, lead, kind, summary, reply, now)
    reply.state, reply.lead_id, reply.decided_at = "lead_made", lead.id, now
    reply.decided_by_id = actor.user_id if actor is not None else None
    reply.note = "Lead made by the labeller." if automatic else f"Lead made by {actor.name}." if actor is not None else reply.note
    await session.flush()
    await scoring.score_lead(session, lead, now)
    return lead


async def get(session: AsyncSession, reply_id: uuid.UUID) -> Reply:
    row = await session.get(Reply, reply_id, with_for_update=True)
    if row is None:
        raise NotFound("That reply doesn't exist.")
    return row


async def not_a_lead(session: AsyncSession, actor: Actor, reply: Reply, reason: str, now: datetime) -> Reply:
    text = " ".join((reason or "").split())
    if not text:
        raise Unprocessable("Say why: a reply that is not a lead needs a reason.")
    if reply.state != "to_sort":
        raise Conflict("This reply is not waiting to be sorted.")
    reply.state, reply.reason, reply.decided_by_id, reply.decided_at, reply.note = "not_lead", text[:1000], actor.user_id, now, f"Not a lead, by {actor.name}."
    await session.flush()
    return reply


async def relabel(session: AsyncSession, actor: Actor, reply: Reply, label: str, now: datetime) -> Reply:
    """A person changes the label. It undoes nothing already done and sends nothing; a changed label is counted as a correction, so the labeller can be checked."""
    if reply.verdict != "real":
        raise Conflict("Only a real reply has a label.")
    if label not in classify.LABELS:
        raise Unprocessable("That is not a label.")
    if reply.state in ("lead_made", "not_lead"):
        raise Conflict("This reply was already decided.")
    reply.label, reply.labelled_by, reply.confidence = label, "person", 100
    reply.state = "to_sort" if label in NEEDS_A_PERSON else "placed"
    reply.note = f"Label changed to {label.replace('_', ' ')} by {actor.name}."
    await session.flush()
    return reply


async def corrected(session: AsyncSession) -> tuple[int, int]:
    """(labels a person changed, real replies that were labelled): how often people disagreed with the labeller."""
    changed = int(await session.scalar(select(func.count()).select_from(Reply).where(Reply.labelled_by == "person", Reply.original_label.is_not(None), Reply.label != Reply.original_label)) or 0)
    total = int(await session.scalar(select(func.count()).select_from(Reply).where(Reply.verdict == "real")) or 0)
    return changed, total
