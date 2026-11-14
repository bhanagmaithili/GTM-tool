"""Send now (spec 43): an approved email goes within a minute, whatever the time is where the person is, and an approved LinkedIn step goes
to the front of Watchtower's queue, even outside the rep's hours. Everything else still holds: the inbox's limit, do not contact, a bounce,
a paused campaign, a reply, and LinkedIn's own limits and pauses."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import settings as linkedin_settings
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.outreach import actions, delivery, fit_hold, inbox_limits as limits, own_mailbox
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.placing import sticky_inbox
from gtm.modules.outreach.vocabulary import EMAIL_CHANNELS, LINKEDIN_CHANNELS, REPLY_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.timezones import their_zone
from gtm.modules.sequences import engine, rules, stops, timing
from gtm.modules.sequences.models import SequenceRecord
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import BLOCKED_NOTE, may_reach

NO_ROOM = "Today's limit on this inbox is used up, so it can't go now. Use Send manually to send it from Gmail yourself."
AFTER_HOURS = "It's after hours where they are. Confirm to send it now anyway."
NOT_OUTSIDE = "Sending outside the person's hours is turned off in Settings → Outreach."
WATCHTOWER_DOWN = "Watchtower isn't running, so it can't send now. Open Chrome and the Watchtower tab, or do it by hand."
_q = LinkedInSendItemRecord


def _words(name: str | None, after: bool, *, sent: bool) -> str:
    """ "Going now: Jacob pressed Send now", then "Sent now by Jacob, outside their hours" (spec 43.3)."""
    first = name.split()[0] if name else "A rep"
    late = ", outside their hours" if after else ""
    return f"Sent now by {first}{late}." if sent else f"Going now: {first} pressed Send now{late}."


async def after_hours(session: AsyncSession, draft: OutreachDraftRecord, enrollment, now: datetime) -> bool:
    """Outside 08:00 to 17:30, or not a working day, where they are."""
    contact = await session.get(ProspectRecord, draft.contact_id)
    account = await session.get(AccountRecord, contact.company_id) if contact is not None and contact.company_id else None
    conf = await engine.settings(session)
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    zone_name = enrollment.timezone or (their_zone(contact, account) if contact is not None else None)
    return not timing.in_window(now, timing.zone(zone_name, conf["workspace_timezone"]), engine.window_of(conf, sequence, zone_name))


async def _email(session: AsyncSession, actor: Actor, draft: OutreachDraftRecord, enrollment, after_hours_ok: bool, now: datetime) -> None:
    contact = await session.get(ProspectRecord, draft.contact_id)
    past = enrollment.id in await stops.past_optout(session, [enrollment.id])
    if contact is None or (contact.do_not_contact and not past) or not may_reach(contact.email):
        raise Unprocessable(BLOCKED_NOTE if contact is not None and not contact.do_not_contact else "They're do not contact, so nothing goes to them.")
    if not rules.can_be_emailed(contact, past):
        raise Unprocessable("Their address can't be emailed: it bounced, or may be wrong. Validate it first.")
    conf = await engine.settings(session)
    if draft.channel not in REPLY_CHANNELS:
        if enrollment.status != "active":
            raise Unprocessable("Their campaign is paused or over, so nothing goes from it.")
        if (reason := await rules.stop_now(session, enrollment, conf)) is not None:
            raise Unprocessable(f"It can't go: {reason}")
    late = await after_hours(session, draft, enrollment, now)
    if late and not outreach_settings(conf).get("send_now_outside_hours", True):
        raise Unprocessable(NOT_OUTSIDE)
    if late and not after_hours_ok:
        raise Unprocessable(AFTER_HOURS)
    if draft.contact_id in await own_mailbox.on_live_deals(session, [draft.contact_id]):
        draft.outreach_inbox_id, draft.send_via = None, own_mailbox.OWN
    else:
        inbox = await _inbox_for(session, draft, enrollment, conf, now)
        draft.outreach_inbox_id, draft.send_via = inbox.id, "gmail_api"
    draft.status, draft.scheduled_for, draft.capacity_wait, draft.send_note, draft.send_after = "scheduled", now, False, None, None
    draft.send_now_at, draft.send_now_by = now, actor.user_id
    delivery.mark(draft, delivery.QUEUED, "send_now_after_hours" if late else "send_now", _words(actor.name, late, sent=False), now)


async def _inbox_for(session: AsyncSession, draft: OutreachDraftRecord, enrollment, conf: dict, now: datetime) -> OutreachInboxRecord:
    outreach, today = outreach_settings(conf), await limits.days_for(session, conf, now, [enrollment.sender_id])
    sticky = draft.outreach_inbox_id or await sticky_inbox(session, draft.contact_id, enrollment.sender_id)
    if sticky is not None:
        inbox = await session.get(OutreachInboxRecord, sticky)
        choices = [inbox] if inbox is not None else []
    else:
        choices = list((await session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == enrollment.sender_id))).all())
    choices = [inbox for inbox in choices if limits.cap_today(inbox, outreach, now) > 0]
    if not choices:
        raise Unprocessable("None of your outreach inboxes can send right now.")
    best = max(choices, key=lambda inbox: limits.room(inbox, outreach, now, today))
    if limits.room(best, outreach, now, today) <= 0:
        raise Unprocessable(NO_ROOM)
    return best


async def _linkedin(session: AsyncSession, actor: Actor, draft: OutreachDraftRecord, enrollment, now: datetime) -> None:
    item = await session.scalar(select(_q).where(_q.draft_id == draft.id, _q.status == "approved").order_by(_q.approved_at.desc()).limit(1).with_for_update())
    if item is None:
        raise Unprocessable("This isn't waiting for Watchtower. Approve it first.")
    rep = await linkedin_settings.rep_of(session, item.rep_user_id)
    if linkedin_settings.active_pause(rep, now):
        raise Unprocessable(f"LinkedIn sending is paused until {rep.paused_until:%d %b %H:%M} UTC after a LinkedIn warning, so nothing goes before then.")
    if rep.last_poll_at is None or now - rep.last_poll_at > linkedin_settings.NOT_RUNNING_AFTER:
        raise Unprocessable(WATCHTOWER_DOWN)
    item.send_now, item.send_now_by, item.not_before, item.updated_at = True, actor.user_id, None, now
    delivery.mark(draft, delivery.QUEUED, "send_now", _words(actor.name, False, sent=False), now)


async def send(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, *, approve: bool, after_hours_ok: bool, now: datetime) -> None:
    draft, enrollment = await actions._draft(session, actor, draft_id)
    await linkedin_settings.stop_if_out_of_date(session, actor.user_id)
    if approve and draft.status == "draft":
        await actions.approve(session, actor, draft_id, now)
        draft, enrollment = await actions._draft(session, actor, draft_id)
    if draft.reason_code == fit_hold.CODE or (draft.status in ("approved", "scheduled") and await fit_hold.hold_if_due(session, draft, now)):
        await session.commit()
        raise Unprocessable(draft.reason_text or fit_hold.PERSON_NOTE)
    if draft.status not in ("approved", "scheduled") or draft.claimed_at is not None or delivery.of_draft(draft) == delivery.NEEDS_YOU:
        raise Unprocessable("Only an approved step that's waiting to go can be sent now.")
    if draft.channel in EMAIL_CHANNELS:
        await _email(session, actor, draft, enrollment, after_hours_ok, now)
    elif draft.channel in LINKEDIN_CHANNELS:
        await _linkedin(session, actor, draft, enrollment, now)
    else:
        raise Unprocessable("Only an email or a LinkedIn step can be sent now.")
    await session.commit()


async def sent_words(session: AsyncSession, draft: OutreachDraftRecord) -> str | None:
    """What a step sent now reads once it's gone: "Sent now by Jacob, outside their hours"."""
    if draft.send_now_at is None:
        return None
    name = await session.scalar(select(UserRecord.name).where(UserRecord.id == draft.send_now_by)) if draft.send_now_by else None
    return _words(name, draft.reason_code == "send_now_after_hours", sent=True)
