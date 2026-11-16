"""Emailing the approvers about a request (OFF), through the Notifications module and nothing else.

The switch is the event setting ``approval_email_enabled`` (default false). With it off nothing here runs past the first line: no send row, no email line in the
history. With it on, an ask, a note, a linked document, a comment or a change queues ONE email per approver through ``notifications.service.emit`` (the rule
"Event approval request", the report sender mailbox, the sends log, the retry queue and the production allow-list are all the Notifications module's).

Who: "to" is the people the request's approval order names (a teammate, or every active teammate of a named role), minus whoever just acted; "cc" is the
``approval_email_cc`` setting. Every address comes from a user record. The email carries a link to the request page and the latest text: never a decision link,
a token, an attachment or anything about payment; approving is done in the CRM.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approval_activity, approvals, config
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.notifications import events as notification_events
from gtm.modules.notifications import service as notification_service
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from gtm.modules.notifications.vocabulary import EVENT_APPROVAL, EVENTS
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

RULE_KEY = "event_approval_request"
BUTTON = "Open the request"
LATEST_SHOWN = 600
_SAYS = {"ask": "{who} asked for approval of this request.", "note": "{who} added a note.", "comment": "{who} commented.", "document": "{who} linked a document.", "change": "{who} changed the request."}


def reference(approval_id: uuid.UUID) -> str:
    """The exact reference an emailed reply is matched by: ``[Approval #`` and the first eight characters of the request's id ``]``. It is in the subject and the footer."""
    return f"[Approval #{str(approval_id)[:8]}]"


def _usable(email: str | None) -> bool:
    cleaned = (email or "").strip()
    return "@" in cleaned and "." in cleaned.rsplit("@", 1)[-1] and " " not in cleaned


def _day(value: date | None) -> str:
    return f"{value.day} {value:%b %Y}" if value else ""


def _money(cents: int | None, currency: str) -> str:
    if cents is None:
        return ""
    return f"{cents // 100:,} {currency}" if cents % 100 == 0 else f"{cents / 100:,.2f} {currency}"


async def _people(session: AsyncSession, row: EventApprovalRecord, config_cc: list[Any], actor_id: uuid.UUID | None) -> tuple[list[UserRecord], list[UserRecord]]:
    """(to, cc): active teammates with a usable address, never the person who just acted, nobody twice."""
    named: list[uuid.UUID] = []
    roles: list[str] = []
    for step in row.chain or []:
        if step.get("user_id"):
            named.append(uuid.UUID(str(step["user_id"])))
        elif step.get("role"):
            roles.append(step["role"])
    wanted = (UserRecord.id.in_(named) if named else None, UserRecord.role.in_(roles) if roles else None)
    conditions = [c for c in wanted if c is not None]
    to: list[UserRecord] = []
    if conditions:
        to = list((await session.scalars(select(UserRecord).where(or_(*conditions), UserRecord.is_active.is_(True)).order_by(UserRecord.name, UserRecord.id))).all())
    cc_ids = [uuid.UUID(str(u)) for u in config_cc]
    cc = list((await session.scalars(select(UserRecord).where(UserRecord.id.in_(cc_ids), UserRecord.is_active.is_(True)).order_by(UserRecord.name, UserRecord.id))).all()) if cc_ids else []
    seen: set[str] = set()

    def keep(users: list[UserRecord]) -> list[UserRecord]:
        out = []
        for user in users:
            email = (user.email or "").strip().lower()
            if user.id != actor_id and _usable(email) and email not in seen:
                seen.add(email)
                out.append(user)
        return out

    return keep(to), keep(cc)


async def notify(session: AsyncSession, row: EventApprovalRecord, trigger: str, actor: Actor, latest: str | None, now: datetime) -> int:
    """Queue the email for an ask or a later note, document, comment or change. 0 with the switch off. The caller commits."""
    settings = await config.get(session)
    if not settings.get("approval_email_enabled"):
        return 0
    to, cc = await _people(session, row, settings.get("approval_email_cc") or [], actor.user_id)
    if not to:
        return 0
    event = await session.get(EventRecord, row.event_id)
    if event is None:
        return 0
    needed = await approvals.current_approvers(session, row)
    ids = {*needed, row.requested_by_id} - {None}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).tuples().all()) if ids else {}
    amount = _money(row.amount_cents, row.currency)
    tokens = {
        "headline": "Approval needed:" if trigger == "ask" else "Update on", "what_happened": _SAYS[trigger].format(who=actor.name), "event": event.name, "date": _day(event.date_start), "for_amount": f", {amount}" if amount else "",
        "amount": amount, "purpose": row.description or "", "vendor": row.vendor or event.organiser or "", "latest": (latest or "")[:LATEST_SHOWN], "still_needed": ", ".join(names.get(u, "Someone") for u in needed),
        "asked_by": names.get(row.requested_by_id, "") if row.requested_by_id else "", "ref": reference(row.id), "url": notification_events.crm_url(f"/approvals/{row.id}"),
    }  # fmt: skip
    key = f"approval:{row.id}:{uuid.uuid4()}"
    queued = await notification_service.emit(session, EVENT_APPROVAL, {"tokens": tokens, "approvers": [u.email for u in to], "copied": [u.email for u in cc], "button_label": BUTTON, "dedupe": key}, now)
    if not queued:
        return 0
    subject = await session.scalar(select(NotificationSendRecord.subject).where(NotificationSendRecord.dedupe_key == key).order_by(NotificationSendRecord.created_at).limit(1))
    await approval_activity.record(session, row, "email", subject, actor.user_id, now, {"to": [u.name for u in to], "cc": [u.name for u in cc], "queued": queued})
    return queued


async def send_test(session: AsyncSession, actor: Actor, now: datetime) -> int:
    """One sample email, to the admin who pressed the button and nobody else, whether the switch is on or off. The caller commits."""
    rule = await session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == RULE_KEY))
    if rule is None or not rule.send_email:
        raise Unprocessable("The approval email rule isn't set up in Settings, Notifications.")
    if not _usable(actor.email):
        raise Unprocessable("Your account has no email address to send the test to.")
    tokens = {**EVENTS[EVENT_APPROVAL].sample, "url": notification_events.crm_url("/approvals")}
    return notification_service.queue(session, rule, {"tokens": tokens, "button_label": BUTTON}, await notification_settings.load(session), now, status="pending", key=None, test_email=actor.email.strip().lower())
