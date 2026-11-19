"""One write path for prospect edits.

``PUT /contacts/{id}`` and ``PUT /account-sourcing/contacts/{id}`` (the status
pill on the account page) used to carry separate update loops, and the second
one skipped most of the first one's side effects: marking a prospect Meeting
Booked there never linked them to the deal's Meeting Contacts, a call outcome
left no disposition history, an SDR change kept the previous SDR's progress,
a title edit kept the old persona, and timezone-aware timestamps reached
asyncpg. Both endpoints now call ``apply_contact_update``; authorization stays
with the caller because the two endpoints deliberately differ there.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.company import Company
from app.models.contact import Contact
from app.models.meeting import to_naive_utc
from app.repositories.company import CompanyRepository
from app.repositories.contact import ContactRepository
from app.services.json_merge_patch import merge_patch
from app.services.persona_classifier import classify_persona
from app.core.exceptions import ValidationError
from app.services.sdr_reassignment import OWNERS_FROM_ACCOUNT, owner_set_by_account, prospects_take_account_owners, reset_contact_outreach_progress


async def _contact_company(session: AsyncSession, user, contact: Contact) -> Company | None:
    if not contact.company_id:
        return None
    return (
        await session.execute(
            CompanyRepository.visible_to(user, include_disabled=True).where(
                Company.id == contact.company_id
            )
        )
    ).scalar_one_or_none()


async def apply_contact_update(
    session: AsyncSession,
    user,
    contact: Contact,
    update_data: dict[str, Any],
    *,
    refresh_sourcing_fields: bool = False,
) -> Contact:
    """Apply a ContactUpdate payload (``model_dump(exclude_unset=True)``) and commit.

    ``refresh_sourcing_fields`` additionally rebuilds the account's prospecting
    aggregates — what the account-sourcing page reads back after the edit.
    """
    from app.services.account_sourcing import refresh_company_prospecting_fields
    from app.services.contact_disposition_history import record_disposition_change
    from app.services.contact_status_reason import resolve_contact_status_reason, status_reason_note
    from app.services.disposition_effects import (
        apply_call_disposition_effects,
        apply_linkedin_status_effects,
        link_contact_as_meeting_booked,
    )
    from app.services.sequences import complete_cadence_step, follow_owner_change
    from app.services.timezone_infer import infer_timezone

    # Not a Contact column — pulled out before the generic setattr loop below.
    cadence_task_id = update_data.pop("cadence_task_id", None)
    # A wrong number is about the phone, not the person (Rakesh, 4 Nov): a call logged with it never changes their status, whatever
    # an older screen or a workspace setting sent, so it can't make them DND. apply_call_disposition_effects marks the phone invalid.
    from gtm.modules.prospects.vocabulary import WRONG_NUMBER

    if update_data.get("call_disposition") == WRONG_NUMBER:
        update_data.pop("account_status", None)
    # The account's owners are always its prospects' (Rakesh, 4 Nov): one the account sets is changed on the account. A
    # prospect moved to another account takes that account's owners instead.
    previous_company_id = contact.company_id
    if "company_id" not in update_data or update_data["company_id"] == contact.company_id:
        for key, is_sdr in (("assigned_to_id", False), ("sdr_id", True)):
            if key in update_data and update_data[key] != getattr(contact, key):
                governing = await owner_set_by_account(session, contact, is_sdr=is_sdr)
                if governing is not None and governing != update_data[key]:
                    raise ValidationError(OWNERS_FROM_ACCOUNT)
    previous_call_disposition = contact.call_disposition
    previous_sdr_id = contact.sdr_id
    previous_ae_id = contact.assigned_to_id
    previous_phone = contact.phone
    status_reason = resolve_contact_status_reason(update_data, contact.account_status)

    # A per-prospect SDR change is a handoff, exactly like the assignment
    # endpoints: the incoming rep starts from zero. Reset BEFORE applying the
    # payload so anything sent in the same request (a fresh call outcome) wins.
    if "sdr_id" in update_data and update_data["sdr_id"] != contact.sdr_id:
        reset_contact_outreach_progress(contact)

    for key, value in update_data.items():
        if isinstance(value, datetime) and value.tzinfo is not None:
            # Naive UTC: asyncpg rejects aware datetimes for TIMESTAMP columns
            # (replace() alone would keep the foreign wall-clock time).
            value = to_naive_utc(value)
        elif key == "enrichment_data" and value is not None:
            # Merge per key: the email-log dialog sends its whole (possibly
            # stale) copy, which used to erase keys written meanwhile.
            value = merge_patch(contact.enrichment_data, value)
        setattr(contact, key, value)
    if "title" in update_data or "seniority" in update_data:
        contact.persona = classify_persona(contact)
    # A new number hasn't been shown to be wrong. The classic model has no phone_status field.
    if contact.phone != previous_phone:
        await session.execute(text("UPDATE contacts SET phone_status = 'unknown' WHERE id = :id"), {"id": contact.id})
        from gtm.modules.outreach import system_tasks
        from gtm.modules.prospects.vocabulary import new_number_key
        from gtm.platform.types import utc_now_naive

        await system_tasks.close(session, now=utc_now_naive(), status="completed", system_key=new_number_key(contact.id))
        from gtm.modules.sequences import phone_steps

        await session.flush()
        await phone_steps.number_found(session, contact.id, utc_now_naive())  # a call step skipped for want of a number comes back (R3.3)

    company = await _contact_company(session, user, contact)
    # If the rep updated the phone (or the contact still has no timezone),
    # re-run inference. A rep explicitly setting `timezone` always wins.
    if "timezone" not in update_data and ("phone" in update_data or not contact.timezone):
        inferred = infer_timezone(
            phone=contact.phone,
            company_hq=getattr(company, "headquarters", None),
            company_region=getattr(company, "region", None),
            company_name=getattr(company, "name", None),
        )
        if inferred and getattr(contact, "timezone_source", None) != "verified":
            from gtm.modules.prospects.zone_trust import FALLBACK, INFERRED, legacy_default

            contact.timezone, contact.timezone_source = inferred, FALLBACK if legacy_default(inferred, contact.phone) else INFERRED
    elif "timezone" in update_data:
        # A rep set it: verified (spec 53.6).
        contact.timezone_source = "verified" if contact.timezone else None

    contact.updated_at = datetime.utcnow()
    if status_reason:
        session.add(
            Activity(
                type="note",
                source="manual",
                contact_id=contact.id,
                content=status_reason_note(contact.account_status, status_reason),
                created_by_id=user.id,
            )
        )
    # Open sequence steps the outgoing owner held move with the prospect.
    for previous_owner_id, new_owner_id in (
        (previous_sdr_id, contact.sdr_id),
        (previous_ae_id, contact.assigned_to_id),
    ):
        await follow_owner_change(
            session,
            contact_id=contact.id,
            previous_owner_id=previous_owner_id,
            new_owner_id=new_owner_id,
        )
    session.add(contact)
    if contact.company_id and contact.company_id != previous_company_id:
        await prospects_take_account_owners(session, contact.company_id, [contact.id])
    await session.commit()
    await session.refresh(contact)

    # This save came from a reused Call/LinkedIn/Email dialog opened off an
    # Outreach Sequence task — advance that step now that the real action
    # already succeeded. It runs before the disposition effects so a terminal
    # outcome (DNC, not interested, meeting booked) completes the step that
    # logged it and then ends the enrollment, instead of the effects ending
    # the enrollment first and the step reading as dismissed. Passing the
    # contact makes a task id belonging to another prospect a no-op.
    if cadence_task_id:
        await complete_cadence_step(session, task_id=cadence_task_id, contact_id=contact.id)
        await session.refresh(contact)

    # Server-side source of truth for the rep-driven state machine: when a
    # call or LinkedIn outcome was just logged, derive the correct
    # sequence_status, pause Instantly if this was a dead-end disposition, and
    # refresh system tasks (book-the-meeting, retry-call, etc.) so the rep
    # sees an accurate next-best-action without waiting for a cron.
    if "call_disposition" in update_data:
        await apply_call_disposition_effects(
            session, contact, disposition=update_data.get("call_disposition")
        )
        if contact.call_disposition != previous_call_disposition:
            await record_disposition_change(
                session,
                contact_id=contact.id,
                from_disposition=previous_call_disposition,
                to_disposition=contact.call_disposition,
                changed_by_id=user.id,
            )
    if "linkedin_status" in update_data:
        await apply_linkedin_status_effects(
            session, contact, linkedin_status=update_data.get("linkedin_status")
        )
    # The status pill (Cold / In Progress / Meeting Booked / ...) writes
    # account_status directly and never goes through the call-disposition
    # effects, so Meeting Booked is linked to the deal's Meeting Contacts here.
    if update_data.get("account_status") == "meeting_booked":
        await link_contact_as_meeting_booked(session, contact)
    if "call_disposition" in update_data or "linkedin_status" in update_data or "account_status" in update_data:
        await session.commit()
        await session.refresh(contact)

    if refresh_sourcing_fields and company is not None:
        company_contacts = (
            await session.execute(
                ContactRepository.unscoped_for_background_job(
                    "authorized prospect update refreshes its account aggregates"
                ).where(Contact.company_id == company.id)
            )
        ).scalars().all()
        refresh_company_prospecting_fields(company, company_contacts)
        company.updated_at = datetime.utcnow()
        session.add(company)
        await session.commit()

    return contact
