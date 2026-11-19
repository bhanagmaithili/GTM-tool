"""
Channel-disposition side effects.

A single place that mirrors the rep's manual channel actions (call disposition,
LinkedIn touch) back into the contact's machine state: sequence_status,
follow-up tasks, Instantly campaign state.

Why this exists
---------------
Before this module, derivation lived in the frontend (`prospectWorkflow.ts`)
and the client sent the updated sequence_status along with the PATCH. That
worked for the happy path but:
  1. Trusted the client for state transitions.
  2. Didn't auto-create follow-up tasks (rep logs "interested" but no "book a
     call" task appeared until the periodic system-task refresh ran).
  3. Didn't pause the Instantly campaign on DNC — the prospect kept receiving
     emails for days after the rep said "do not contact".

Putting the logic in one backend helper means every caller — PUT /contacts,
Instantly webhook, Aircall webhook, CSV import future actions — gets the
same behavior for free.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.visibility import unscoped_for_background_job
from app.models.contact import Contact

logger = logging.getLogger(__name__)

# Terminal statuses: once a contact is here we never regress to an earlier
# state automatically. Rep can still override manually.
_TERMINAL_STATES = {
    "meeting_booked",
    "not_interested",
    "unsubscribed",
    "bounced",
    "completed",
}

# Call dispositions → target sequence_status. Mirrors the frontend map in
# `prospectWorkflow.ts::CALL_DISPOSITION_OPTIONS` so both stay in sync.
CALL_DISPOSITION_TO_STATUS: dict[str, str] = {
    "demo_scheduled_booked": "meeting_booked",
    "meeting_confirmed": "meeting_booked",
    "interested_follow_up_required": "interested",
    "call_back_later_rescheduled": "interested",
    "redirected_other_icp": "interested",
    "connected_not_interested": "not_interested",
    "do_not_contact_dnc": "not_interested",
    "contact_poor_fit": "not_interested",
}

# Dispositions that stop the prospect's outreach (they come out of their
# Instantly campaigns and any active sequence). Any "dead end" signal, not just
# DNC, because continuing to send looks unprofessional and can trigger spam
# complaints.
_STOP_OUTREACH_DISPOSITIONS = {
    "do_not_contact_dnc",
    "contact_poor_fit",
    "connected_not_interested",
}

# Dispositions that indicate the rep landed a meeting live on the phone.
# Outreach stops here too so no follow-up email hits after the demo is booked —
# reps have seen Instantly send step 2 *after* the demo, which is awkward.
_MEETING_BOOKED_DISPOSITIONS = {
    "demo_scheduled_booked",
    "meeting_confirmed",
}


_WRONG_NUMBER_DISPOSITION = "invalid_number_wrong_number"


def is_meeting_booked_disposition(disposition: Optional[str]) -> bool:
    """True when this disposition means a meeting/demo was booked. Public so the
    activities endpoint can gate disposition side-effects on deal-page call logs
    without importing the private set."""
    return disposition in _MEETING_BOOKED_DISPOSITIONS


# ── Outreach stop rule ────────────────────────────────────────────────────────
# A prospect who asked us to stop, said no, bounced or already has a meeting
# must never be put (back) into outreach — not by an Instantly launch or
# bulk-add, a sequence enrollment, or the next cadence step. Launch paths used
# to overwrite a DNC prospect's status with "queued_instantly" and email them
# again, so every one of those paths asks outreach_stop_reason() instead of
# keeping its own list.
#
# Funnel statuses at or past a booked meeting (Instantly's lead_meeting_completed
# / lead_closed write the last two).
_MEETING_SEQUENCE_STATUSES = {"meeting_booked", "meeting_completed", "closed"}
# The manual status pill (Contact.account_status) at or past a booked meeting.
_MEETING_CONTACT_STATUSES = {"meeting_booked", "meeting_done", "in_pipeline"}


def outreach_stop_reason(contact: Contact) -> Optional[str]:
    """Why this prospect must not get (more) outreach, or None if they may.

    Checks every field a stop/no/booked outcome can land in, because each path
    records it differently: call dispositions, LinkedIn outcomes, Instantly
    events (instantly_status), the status pill (account_status) and the funnel
    status. The funnel status alone is not enough: _should_advance leaves it on
    an earlier terminal value (e.g. "completed") when a DNC call comes later.
    A finished sequence ("completed") is deliberately not a stop — it is not a
    refusal.
    """
    disposition = (contact.call_disposition or "").strip().lower()
    status = (contact.account_status or "").strip().lower()
    funnel = (contact.sequence_status or "").strip().lower()
    email_status = (contact.instantly_status or "").strip().lower()
    linkedin = (contact.linkedin_status or "").strip().lower()

    if disposition == "do_not_contact_dnc" or status == "dnd":
        return "do not contact"
    if funnel == "unsubscribed" or email_status == "unsubscribed":
        return "unsubscribed"
    if funnel == "bounced" or email_status == "bounced":
        return "email bounced"
    if (
        disposition in _MEETING_BOOKED_DISPOSITIONS
        or funnel in _MEETING_SEQUENCE_STATUSES
        or status in _MEETING_CONTACT_STATUSES
        or linkedin == "meeting_booked"
    ):
        return "meeting booked"
    if (
        disposition in _STOP_OUTREACH_DISPOSITIONS
        or "not_interested" in (funnel, status, email_status)
        or linkedin == "meeting_rejected"
    ):
        return "not interested"
    return None

# Dispositions for which the rep is expected to attach a follow-up datetime
# (next_followup_at). When the disposition is anything else we clear the
# stored follow-up so a stale date doesn't keep showing on the prospect row.
_FOLLOWUP_DISPOSITIONS = {
    "interested_follow_up_required",
    "call_back_later_rescheduled",
}


def _default_followup_utc() -> datetime:
    """Tomorrow at 10am PST, stored as naive UTC for DB consistency."""
    now = datetime.utcnow()
    return (now + timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)


async def newest_open_deal_id(
    session: AsyncSession,
    *,
    company_id: Optional[UUID],
    contact_id: Optional[UUID] = None,
) -> Optional[UUID]:
    """The deal a booked meeting belongs to: the newest live (not deleted, not
    in a closed stage) deal in the sales pipeline — on the account, else one
    the contact is a stakeholder on. Picking "any deal LIMIT 1" used to attach
    bookings to won/lost or deleted deals, or to a marketing-pipeline row.
    """
    from app.models.deal import Deal, DealContact
    from app.services.deal_stages import get_closed_deal_stage_ids

    closed_ids = await get_closed_deal_stage_ids(session)

    def _newest_open(stmt):
        return (
            stmt.where(
                Deal.deleted_at.is_(None),
                Deal.pipeline_type == "deal",
                Deal.stage.notin_(closed_ids),
            )
            .order_by(Deal.created_at.desc(), Deal.id.desc())
            .limit(1)
        )

    if company_id:
        row = (await session.execute(_newest_open(select(Deal.id).where(Deal.company_id == company_id)))).first()
        if row:
            return row[0]
    if contact_id:
        row = (await session.execute(_newest_open(
            select(Deal.id)
            .join(DealContact, DealContact.deal_id == Deal.id)
            .where(DealContact.contact_id == contact_id)
        ))).first()
        if row:
            return row[0]
    return None


async def link_contact_as_meeting_booked(session: AsyncSession, contact: Contact) -> bool:
    """Link `contact` as a confirmed meeting contact on the account's open deal
    (newest_open_deal_id: never a closed or deleted one) — direct and
    unconditional, unlike
    `_maybe_suggest_deal_from_disposition`'s bell-notification flow below,
    which silently does nothing when the contact has no SDR/AE to notify
    (true for most prospects in this workspace). The deal drawer's Meeting
    Contact list only trusts role "primary"/"champion" (not the
    deal_linker.py backfill's "auto_linked"), so this is the one place that
    actually earns that trust once a meeting is confirmed booked.

    Idempotent and safe to call on every save, not just the first: `role in
    ("primary", "champion")` is left untouched, anything else (including no
    row at all) is created/upgraded to "primary". (deal_id, contact_id) is
    the table's primary key, so at most one row can exist per pair — an
    existing row is always updated in place, never inserted alongside.

    Permanent by design: nothing calls this to *remove* a link, so a later
    disposition/status change away from "meeting booked" does not un-link
    the contact — the deal drawer should keep showing them as historical
    proof a meeting was once booked with this person.
    """
    if not contact.company_id:
        return False

    from app.models.deal import DealContact

    deal_id = await newest_open_deal_id(session, company_id=contact.company_id)
    if deal_id is None:
        return False

    existing_link = (await session.execute(
        select(DealContact).where(
            DealContact.deal_id == deal_id,
            DealContact.contact_id == contact.id,
        )
    )).scalar_one_or_none()
    if existing_link is None:
        session.add(DealContact(deal_id=deal_id, contact_id=contact.id, role="primary"))
        return True
    if existing_link.role not in ("primary", "champion"):
        existing_link.role = "primary"
        session.add(existing_link)
        return True
    return False


async def backfill_meeting_booked_contacts_for_new_deal(
    session: AsyncSession, *, deal_id: UUID, company_id: Optional[UUID]
) -> bool:
    """The inverse of `link_contact_as_meeting_booked`, run from the deal
    side: that function only links deals that already exist at the moment a
    contact's status is saved as "meeting booked", so a contact marked
    meeting-booked BEFORE their account had any deal is stuck at
    deal_contacts.role="auto_linked" forever once one finally appears — never
    promoted to "primary", so the deal drawer's Meeting Contact list never
    shows them even though the status pill says otherwise.

    Verisk Specialty Business Solutions, 2026-09-18: Greg Jaeger's contact was
    marked "Meeting Booked" on 17 Jul 2026; the deal wasn't created until 17
    Sept 2026, two months later, so link_contact_as_meeting_booked found zero
    deals and did nothing at save time.

    Call this once, right after a new deal is created for a company (same
    idempotent upsert as link_contact_as_meeting_booked — safe to call on
    every deal creation, not just ones where it turns out to matter).
    """
    if not company_id:
        return False

    from app.models.deal import DealContact

    contact_ids = (await session.execute(
        select(Contact.id).where(
            Contact.company_id == company_id,
            Contact.account_status == "meeting_booked",
        )
    )).scalars().all()
    if not contact_ids:
        return False

    changed = False
    for contact_id in contact_ids:
        existing_link = (await session.execute(
            select(DealContact).where(
                DealContact.deal_id == deal_id,
                DealContact.contact_id == contact_id,
            )
        )).scalar_one_or_none()
        if existing_link is None:
            session.add(DealContact(deal_id=deal_id, contact_id=contact_id, role="primary"))
            changed = True
        elif existing_link.role not in ("primary", "champion"):
            existing_link.role = "primary"
            session.add(existing_link)
            changed = True
    return changed


async def _maybe_suggest_deal_from_disposition(
    session: AsyncSession, contact: Contact, disposition: str, *, activity_id: Optional[UUID] = None
) -> bool:
    """When a rep marks a meeting booked, raise a bell alert for the prospect
    owner (handled in the notifications endpoint, type=meeting_booked_suggest_deal).

    The call-to-action adapts to pipeline state:
      - No deal on the account yet -> "Create a deal?" (accept auto-creates one).
      - A deal already exists -> "Review the deal" (accept opens it). Reps book
        most demos on accounts that already have a deal, and they still want the
        heads-up, so we no longer swallow the alert in that case.

    Skipped only when the prospect has no owner to notify. De-duped per
    booking — the call activity, else the logged call time — so a second
    meeting booked months later raises a new alert (the old per-contact key
    swallowed every booking after the first, forever), while a double save of
    the same call within _SUGGESTION_RESAVE_WINDOW doesn't spam the bell.
    """
    if disposition not in _MEETING_BOOKED_DISPOSITIONS:
        return False

    recipient_id = contact.sdr_id or contact.assigned_to_id
    if not recipient_id:
        return False

    if await _recent_deal_suggestion_exists(session, recipient_id, contact.id):
        return False

    existing_deal_id = await newest_open_deal_id(session, company_id=contact.company_id, contact_id=contact.id)

    contact_name = f"{contact.first_name or ''} {contact.last_name or ''}".strip() or (contact.email or "Prospect")
    company_name = None
    if contact.company_id:
        from app.models.company import Company

        co = (await session.execute(
            unscoped_for_background_job(Company, "disposition effects system work").where(Company.id == contact.company_id)
        )).scalar_one_or_none()
        if co:
            company_name = co.name

    at_company = f" at {company_name}" if company_name else ""
    if existing_deal_id is not None:
        body = f"You marked a meeting booked{at_company}. Review the deal in the pipeline."
        mode = "review"
    else:
        body = f"You marked a meeting booked{at_company}. Create a deal in the pipeline?"
        mode = "create"

    from app.services.notifications import create_notification

    await create_notification(
        session,
        user_id=recipient_id,
        type="meeting_booked_suggest_deal",
        title=f"Meeting booked with {contact_name}",
        body=body,
        action_payload={
            "contact_id": str(contact.id),
            "contact_name": contact_name,
            "company_id": str(contact.company_id) if contact.company_id else None,
            "company_name": company_name,
            "source": "call_disposition",
            "mode": mode,
            "deal_id": str(existing_deal_id) if existing_deal_id is not None else None,
            # Lets the accept handler backfill deal_id back onto the call that
            # triggered this alert — without it, the call Activity stays
            # deal_id=NULL forever even after a deal exists, which is why the
            # sales report's "Meeting date" showed "Pending" despite the deal
            # having a Date of Meeting.
            "activity_id": str(activity_id) if activity_id else None,
        },
        dedup_key=f"suggest_deal:{contact.id}:{_booking_ref(contact, activity_id)}",
        commit=False,
    )
    return True


# A re-save of the same booking (double click, the prospect-page PUT followed by
# the deal-page activity log) lands well inside this; a genuinely new booking
# for the same prospect doesn't.
_SUGGESTION_RESAVE_WINDOW = timedelta(minutes=15)


def _booking_ref(contact: Contact, activity_id: Optional[UUID]) -> str:
    """Identify one booking: the call activity when the caller has it, else the
    call time the drawer stamps on the contact, else the day."""
    if activity_id:
        return str(activity_id)
    if contact.call_last_at:
        return contact.call_last_at.isoformat()
    return datetime.utcnow().date().isoformat()


async def _recent_deal_suggestion_exists(session: AsyncSession, user_id: UUID, contact_id: UUID) -> bool:
    from app.models.notification import Notification

    row = (await session.execute(
        select(Notification.id).where(
            Notification.user_id == user_id,
            Notification.type == "meeting_booked_suggest_deal",
            Notification.dedup_key.like(f"suggest_deal:{contact_id}%"),
            Notification.created_at >= datetime.utcnow() - _SUGGESTION_RESAVE_WINDOW,
        ).limit(1)
    )).first()
    return row is not None


def _should_advance(current: Optional[str], target: str) -> bool:
    """Decide whether to move from `current` to `target`.

    Rules:
      - Always advance if current is None/empty or a pre-outreach state.
      - `meeting_booked` can be set from anywhere (it's the happiest outcome).
      - Don't regress from one terminal state to a different one.
      - Don't overwrite `replied` with `interested` (replied is richer signal).
    """
    if target == "meeting_booked":
        return current != "meeting_booked"  # no-op if already booked
    if current in _TERMINAL_STATES:
        return False  # don't change terminal → different terminal
    if current == "replied" and target == "interested":
        return False  # replied implies interested already
    return current != target


def derive_status_from_call_disposition(
    disposition: Optional[str],
    current_status: Optional[str],
) -> Optional[str]:
    """Return the sequence_status that should follow this disposition, or None
    if no transition is warranted. Does NOT mutate anything."""
    if not disposition:
        return None
    target = CALL_DISPOSITION_TO_STATUS.get(disposition)
    if not target:
        return None
    return target if _should_advance(current_status, target) else None


def derive_status_from_linkedin(
    linkedin_status: Optional[str],
    current_status: Optional[str],
) -> Optional[str]:
    """Mirror the client mapping (deriveSequenceStatusFromLinkedinStatus) so a
    LinkedIn outcome advances the funnel server-side too — even when an API
    caller or older client doesn't also send sequence_status. Connect-request
    sent/accepted are early touches and don't move the funnel on their own."""
    if not linkedin_status or linkedin_status == "none":
        return None
    if linkedin_status == "meeting_booked":
        target = "meeting_booked"
    elif current_status == "meeting_booked":
        return None  # never downgrade a booked meeting
    elif linkedin_status == "meeting_rejected":
        target = "not_interested"
    elif linkedin_status in ("follow_up", "replied"):
        target = "replied"  # active conversation
    else:
        return None  # sent / accepted
    return target if _should_advance(current_status, target) else None


async def remove_from_instantly(contact: Contact, *, reason: str, blocklist: bool = False) -> bool:
    """Take this one prospect out of every Instantly campaign they are in.

    Removes just their lead record, never pauses the campaign: campaigns are
    shared (bulk-add, sequence "Add to Instantly"), and the CRM cannot see every
    prospect in one, so the old pause-unless-shared rule either stopped a whole
    cohort or — far more often — did nothing and the prospect kept getting
    steps. ``blocklist`` additionally blocks the address workspace-wide (for an
    explicit do-not-contact), so a campaign created later can't reach them.

    Instantly failures are logged, not raised: the CRM-side stop (status,
    sequence) matters more than the remote call and must not fail the save.
    Returns True when at least one lead record was removed.
    """
    email = (contact.email or "").strip()
    if not email:
        return False
    from app.clients.instantly import InstantlyClient

    client = InstantlyClient()
    if client.is_mock:
        return False
    if blocklist:
        try:
            await client.blocklist_email(email)
        except Exception as exc:  # network/transient — removal below still runs
            logger.warning("Failed to blocklist %s in Instantly (reason=%s): %s", contact.id, reason, exc)
    try:
        removed = await client.remove_lead_from_campaigns(email)
    except Exception as exc:
        logger.warning("Failed to remove %s from Instantly campaigns (reason=%s): %s", contact.id, reason, exc)
        return False
    logger.info("Removed contact %s from %d Instantly campaign(s) (reason=%s)", contact.id, removed, reason)
    return removed > 0


async def _stop_outreach(
    session: AsyncSession,
    contact: Contact,
    changes: dict[str, str],
    *,
    reason: str,
    blocklist: bool = False,
) -> None:
    """Terminal outcome: pull the prospect out of Instantly and end any active
    sequence enrollment (its open step task is dismissed). Caller commits."""
    if await remove_from_instantly(contact, reason=reason, blocklist=blocklist):
        changes["instantly"] = "removed"
        contact.instantly_status = "removed"
        session.add(contact)

    from app.services.sequences import stop_contact_enrollments

    if await stop_contact_enrollments(session, contact_id=contact.id, reason=reason):
        changes["sequence_enrollment"] = "stopped"


async def _ask_for_new_number(session: AsyncSession, contact: Contact) -> bool:
    """One open "find a new number" task for their rep (SDR, else AE); it closes when the number changes."""
    from gtm.modules.outreach import system_tasks
    from gtm.modules.prospects.vocabulary import NEW_NUMBER_ACTION, new_number_key
    from gtm.platform.types import utc_now_naive

    name = " ".join(part for part in (contact.first_name, contact.last_name) if part) or "this prospect"
    task_id = await system_tasks.add(
        session, action=NEW_NUMBER_ACTION, title=f"Find a new number for {name}", entity_type="contact", entity_id=contact.id,
        description=f"{contact.phone or 'Their number'} was a wrong number, so it's marked invalid. Email and LinkedIn carry on as before.",
        assigned_to=contact.sdr_id or contact.assigned_to_id, payload={"contact_id": str(contact.id), "phone": contact.phone}, system_key=new_number_key(contact.id), now=utc_now_naive(),
    )  # fmt: skip
    return task_id is not None


async def apply_call_disposition_effects(
    session: AsyncSession,
    contact: Contact,
    *,
    disposition: Optional[str],
    refresh_tasks: bool = True,
    activity_id: Optional[UUID] = None,
) -> dict[str, str]:
    """Apply all side effects of a manual call disposition on a contact.

    Returns a dict describing what changed, useful for logging + responses.
    Caller is expected to commit.
    """
    changes: dict[str, str] = {}
    if not disposition:
        return changes

    # If the rep moved the contact off of a follow-up disposition (or to a
    # terminal one like "not_interested"), drop any previously-saved
    # next_followup_at so the prospect-page no longer shows a stale date.
    if disposition not in _FOLLOWUP_DISPOSITIONS and contact.next_followup_at is not None:
        changes["next_followup_at"] = f"{contact.next_followup_at} -> None"
        contact.next_followup_at = None
        session.add(contact)

    # Follow-up/callback outcomes are not complete without a next date. The
    # UI normally sends one, but this backend default protects API callers,
    # older clients, and failed browser state from leaving reps with a blue /
    # white progress marker and no due date.
    if disposition in _FOLLOWUP_DISPOSITIONS and contact.next_followup_at is None:
        contact.next_followup_at = _default_followup_utc()
        changes["next_followup_at"] = f"None -> {contact.next_followup_at}"
        contact.updated_at = datetime.utcnow()
        session.add(contact)

    # A wrong number says something about the phone, not the person (Rakesh, 4 Nov): it marks that phone invalid and asks their
    # rep for a new number. It never sets do not contact or DND, and email and LinkedIn carry on. The classic model has no phone_status field.
    if disposition == _WRONG_NUMBER_DISPOSITION:
        await session.execute(text("UPDATE contacts SET phone_status = 'invalid' WHERE id = :id"), {"id": contact.id})
        changes["phone_status"] = "invalid"
        if await _ask_for_new_number(session, contact):
            changes["task"] = "find a new number"
        # The steps that still wait on that number, in any rep's campaign, are skipped so nobody is asked to dial it again (R3.3, 20 Nov 2026).
        from gtm.modules.sequences import phone_steps
        from gtm.platform.types import utc_now_naive

        skipped = await phone_steps.number_gone(session, contact.id, utc_now_naive())
        if skipped:
            changes["call_steps_skipped"] = str(skipped)

    new_status = derive_status_from_call_disposition(
        disposition, contact.sequence_status
    )
    if new_status and new_status != contact.sequence_status:
        changes["sequence_status"] = f"{contact.sequence_status} -> {new_status}"
        contact.sequence_status = new_status
        contact.updated_at = datetime.utcnow()
        session.add(contact)

    if disposition in _STOP_OUTREACH_DISPOSITIONS or disposition in _MEETING_BOOKED_DISPOSITIONS:
        await _stop_outreach(
            session,
            contact,
            changes,
            reason=f"disposition={disposition}",
            blocklist=disposition == "do_not_contact_dnc",
        )

    # Meeting booked on the phone → link the contact to any open deal(s) on
    # the account directly, right now — no dependency on an SDR/AE existing
    # to notify (most prospects here have neither, which silently starved
    # the bell-alert path below).
    if disposition in _MEETING_BOOKED_DISPOSITIONS:
        if await link_contact_as_meeting_booked(session, contact):
            changes["meeting_contact_link"] = "linked"

    # Meeting booked on the phone → suggest creating a deal (bell alert; accept
    # auto-creates the deal). Deduped + skipped when a deal already exists.
    if await _maybe_suggest_deal_from_disposition(session, contact, disposition, activity_id=activity_id):
        changes["deal_suggestion"] = "created"

    # Meeting booked on the phone → reflect it on the parent account's status.
    # Server-side source of truth so the deal-page call logger (which records
    # the disposition in event_metadata and never PATCHes the contact) still
    # advances the account. Forward-only; a parked account may be revived by a
    # booked meeting.
    if disposition in _MEETING_BOOKED_DISPOSITIONS and contact.company_id:
        from app.services.account_status import bump_company_account_status

        new_status = await bump_company_account_status(
            session, contact.company_id, "meeting_booked"
        )
        if new_status:
            changes["account_status"] = f"{contact.account_status} -> {new_status}"

    if refresh_tasks:
        # Delayed import to avoid a circular dependency with app.services.tasks
        from app.services.tasks import refresh_system_tasks_for_entity

        await refresh_system_tasks_for_entity(session, "contact", contact.id)

    return changes


async def backfill_orphaned_meeting_booked_calls(
    session: AsyncSession, *, company_id: UUID, deal_id: UUID, deal_created_at: datetime
) -> None:
    """Link any orphaned meeting-booked call activities on this account to
    the just-created deal.

    Covers the manual create-deal path (POST /deals), which — unlike
    accepting the meeting_booked_suggest_deal bell notification — has no
    single activity_id to backfill directly: a rep can create the deal
    straight from the Pipeline UI after logging the call, bypassing the
    notification entirely. Without this, the call Activity that triggered
    the booking keeps deal_id=NULL forever, so the sales report's meeting
    date shows "Pending" even though a deal with a Date of Meeting exists.
    Same contact/company matching and 7-day window as migration 130's
    historical backfill and notifications._backfill_call_activity_deal_id;
    caller is responsible for commit.
    """
    from app.models.activity import Activity

    window_start = deal_created_at - timedelta(days=7)
    orphans = (
        await session.execute(
            select(Activity)
            .join(Contact, Contact.id == Activity.contact_id)
            .where(
                Activity.type == "call",
                Activity.deal_id.is_(None),
                Activity.contact_id.is_not(None),
                Contact.company_id == company_id,
                Activity.event_metadata["call_disposition"].astext.in_(
                    ["demo_scheduled_booked", "meeting_confirmed"]
                ),
                Activity.created_at >= window_start,
                Activity.created_at <= deal_created_at,
            )
        )
    ).scalars().all()
    for activity in orphans:
        activity.deal_id = deal_id
        session.add(activity)


async def apply_linkedin_status_effects(
    session: AsyncSession,
    contact: Contact,
    *,
    linkedin_status: Optional[str],
    refresh_tasks: bool = True,
) -> dict[str, str]:
    """Mirror of apply_call_disposition_effects for LinkedIn."""
    changes: dict[str, str] = {}
    if not linkedin_status:
        return changes

    new_status = derive_status_from_linkedin(
        linkedin_status, contact.sequence_status
    )
    if new_status and new_status != contact.sequence_status:
        changes["sequence_status"] = f"{contact.sequence_status} -> {new_status}"
        contact.sequence_status = new_status
        contact.updated_at = datetime.utcnow()
        session.add(contact)

    # A meeting booked (or hard-rejected) over LinkedIn must stop the Instantly
    # sequence too — otherwise the prospect keeps getting cadence emails after
    # the meeting is set, the same awkwardness the call path already guards.
    if linkedin_status in {"meeting_booked", "meeting_rejected"}:
        await _stop_outreach(session, contact, changes, reason=f"linkedin={linkedin_status}")
    # Accepted, logged by hand: a campaign's LinkedIn messages that waited on the acceptance come back to their rep, as when Watchtower reads it.
    if linkedin_status in {"accepted", "follow_up"}:
        from gtm.modules.linkedin_send import events as linkedin_events

        await linkedin_events.accepted_by_hand(session, contact.id, datetime.utcnow())

    # A meeting booked over LinkedIn should advance the parent account's status
    # just like the call path does (LogLinkedInDialog writes the activity + the
    # contact, and the activity hook bumps the account to in_progress, but the
    # booked-meeting itself only lives in the effects function).
    if linkedin_status == "meeting_booked" and contact.company_id:
        from app.services.account_status import bump_company_account_status

        new_status = await bump_company_account_status(
            session, contact.company_id, "meeting_booked"
        )
        if new_status:
            changes["account_status"] = f"{contact.account_status} -> {new_status}"

    if refresh_tasks:
        from app.services.tasks import refresh_system_tasks_for_entity

        await refresh_system_tasks_for_entity(session, "contact", contact.id)

    return changes
