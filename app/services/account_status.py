"""Account-level status automation.

Company ``account_status`` is normally set manually by reps on the detail page,
but the source of truth should also reflect strong engagement signals without
the rep having to touch the dropdown twice. This module owns the forward-only
advance rules and the single helper the various activity / deal funnels call.

Rules (see ``should_advance_account_status``):
  * Lifecycle only moves FORWARD: cold -> in_progress -> meeting_booked ->
    meeting_done -> in_pipeline. A later signal never downgrades an account
    that has already progressed.
  * What a person decided (``not_a_fit``, ``dnd``, ``reach_out_later``,
    ``cold``) is never overwritten, however strong the signal. A new deal,
    a booked meeting or a positive reply raises a task asking them instead
    (gtm.modules.accounts.upkeep), and their answer is final.

It also owns the DISABLE cascade (``apply_account_disable_effects``): when a
rep parks an account as ``not_a_fit``/``dnd``, its prospects leave the
prospecting queue via query-level gating (see
``ContactRepository.active_account_contact_filter``) — no per-contact state is
rewritten, so re-enabling the account restores everything — but Instantly
sends are an EXTERNAL side effect that query filters cannot stop, so the
account's prospects are taken out of their campaigns here.
"""
from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.visibility import unscoped_for_background_job
from app.models.company import Company
from app.models.contact import Contact

logger = logging.getLogger(__name__)

# Strong lifecycle signals, ordered weakest -> strongest. Everything in this
# map is a value we automate TOWARD. Anything absent (e.g. the manual parked
# states) can never be a target of automation.
ACCOUNT_STATUS_LIFECYCLE_RANK: dict[str, int] = {
    "cold": 0,
    "in_progress": 1,
    "meeting_booked": 2,
    "meeting_done": 3,
    "in_pipeline": 4,
}

# What a person decides about an account. Automation never overrides these.
PERSON_DECISIONS: frozenset[str] = frozenset(
    {"not_a_fit", "dnd", "reach_out_later", "cold"}
)


def should_advance_account_status(
    current: Optional[str],
    target: str,
) -> bool:
    """Whether an automated bump from ``current`` to ``target`` is allowed.

    Forward-only lifecycle semantics, and never over a person's decision. Pure
    function so it is trivially unit-testable.
    """
    target_rank = ACCOUNT_STATUS_LIFECYCLE_RANK.get(target)
    if target_rank is None:
        return False  # never automate toward a negative/manual status
    if current == target:
        return False
    if current in PERSON_DECISIONS:
        return False
    current_rank = ACCOUNT_STATUS_LIFECYCLE_RANK.get(current or "cold", 0)
    return target_rank > current_rank


async def bump_company_account_status(
    session: AsyncSession,
    company_id,
    target: str,
) -> Optional[str]:
    """Advance ``Company.account_status`` to ``target`` if the lifecycle allows.

    No-op when the company is missing or the move would be a downgrade or an
    override of a parked state. Returns the new status when it changed, else
    None. Caller is responsible for committing.

    Like every other status write it leaves an AccountStatusHistory row
    (changed_by_id None = automation), and it clears account_status_reason:
    that text explains a parked status (not a fit, DND, reach out later) the
    account just left, and none of the automated targets takes a reason.
    """
    from app.services.account_status_history import record_account_status_change

    company = await session.get(Company, company_id)
    if company is None:
        return None
    if not should_advance_account_status(company.account_status, target):
        return None
    await record_account_status_change(
        session,
        company_id=company.id,
        from_status=company.account_status,
        to_status=target,
    )
    company.account_status = target
    company.account_status_reason = None
    session.add(company)
    return target


async def _in_instantly(session: AsyncSession, contacts) -> set:
    """Which of these prospects were pushed to Instantly: on the contact, or through a legacy OutreachSequence campaign."""
    from app.models.outreach import OutreachSequence

    contact_ids = {c.id for c in contacts}
    in_instantly = {c.id for c in contacts if c.instantly_campaign_id}
    if contact_ids:
        in_instantly.update(
            (
                await session.execute(
                    select(OutreachSequence.contact_id).where(
                        OutreachSequence.contact_id.in_(contact_ids),
                        OutreachSequence.instantly_campaign_id.is_not(None),
                    )
                )
            ).scalars().all()
        )
    return in_instantly


async def _remove(contact: Contact, reason: str) -> bool:
    from app.services.disposition_effects import remove_from_instantly

    if not await remove_from_instantly(contact, reason=reason):
        return False
    contact.instantly_status = "removed"
    return True


async def remove_account_from_instantly(session: AsyncSession, company: Company, *, reason: str) -> int:
    """Only the Instantly half of the disable cascade: a rep's Not a fit marked in the rebuilt app (gtm rep_not_a_fit),
    which can't reach Instantly itself. Nothing else changes; campaigns in the CRM stay, their steps held. Caller commits."""
    contacts = (
        await session.execute(unscoped_for_background_job(Contact, "account status system work").where(Contact.company_id == company.id))
    ).scalars().all()
    in_instantly = await _in_instantly(session, contacts)
    removed = 0
    for contact in contacts:
        if contact.id in in_instantly and await _remove(contact, reason):
            session.add(contact)
            removed += 1
    return removed


async def apply_account_disable_effects(
    session: AsyncSession,
    company: Company,
    *,
    reason: str,
) -> dict:
    """Stop OUTBOUND for a freshly-disabled (not_a_fit/dnd) account.

    Every prospect of the account that was pushed to Instantly (contact-level
    ``instantly_campaign_id`` or a legacy ``OutreachSequence`` campaign) is
    taken out of the campaigns they are in — just their lead record — and, for
    DND, any active sequence enrollment is ended (never for Not a fit). Campaigns are never paused: they are
    shared across accounts, so pausing one stopped other accounts' prospects,
    while the old pause-unless-shared rule usually did nothing and the parked
    account's prospects kept getting steps.

    Deliberately does NOT touch per-prospect sales fields (``sequence_status``,
    ``next_followup_at``): those describe per-prospect truth and must survive a
    re-enable. Visibility and reminder gating are query-level. Re-enabling does
    NOT put prospects back into Instantly — restarting outreach after a park is
    a deliberate rep decision, not a status flip side effect.

    Best-effort per prospect: an Instantly failure is logged and skipped so the
    status update itself never fails. Caller commits.
    """
    from app.services.sequences import stop_contact_enrollments

    contacts = (
        await session.execute(unscoped_for_background_job(Contact, "account status system work").where(Contact.company_id == company.id))
    ).scalars().all()
    in_instantly = await _in_instantly(session, contacts)
    leads_removed = 0
    enrollments_stopped = 0
    # Not a fit never ends a campaign by itself (Rakesh, 4 Nov): its steps are held at send time (gtm fit_hold), and only the
    # rep's Pause, which Annie reviews, stops them. Instantly sends outside that hold, so its leads still come out.
    ends_campaigns = company.account_status != "not_a_fit"
    for contact in contacts:
        if contact.id in in_instantly and await _remove(contact, reason):
            session.add(contact)
            leads_removed += 1
        if ends_campaigns:
            enrollments_stopped += await stop_contact_enrollments(session, contact_id=contact.id, reason=reason)

    if leads_removed or enrollments_stopped:
        logger.info(
            "Account disable (%s) for company %s: %d lead(s) removed from Instantly, %d enrollment(s) ended",
            reason, company.id, leads_removed, enrollments_stopped,
        )
    return {
        "contacts": len(contacts),
        "instantly_leads_removed": leads_removed,
        "enrollments_stopped": enrollments_stopped,
    }


def resolve_status_reason(
    update_data: dict,
    previous_status: str | None,
) -> str | None:
    """Validate + normalise the reason for an account_status change.

    Moving an account INTO not_a_fit / reach_out_later / dnd requires a written
    reason. Mutates ``update_data`` (trimmed reason; cleared when the account
    leaves those statuses) and returns the reason to log, or None.
    Raises HTTPException(422) when a required reason is missing/too short.
    """
    from fastapi import HTTPException

    from app.models.company import (
        ACCOUNT_STATUS_REASON_MIN_LEN,
        REASON_REQUIRED_ACCOUNT_STATUSES,
    )

    if "account_status" not in update_data:
        if "account_status_reason" in update_data:
            raw = (update_data.get("account_status_reason") or "").strip()
            update_data["account_status_reason"] = raw or None
        return None
    new_status = update_data.get("account_status")
    raw = (update_data.get("account_status_reason") or "").strip()
    if new_status in REASON_REQUIRED_ACCOUNT_STATUSES and new_status != previous_status:
        if len(raw) < ACCOUNT_STATUS_REASON_MIN_LEN:
            raise HTTPException(
                status_code=422,
                detail=f"A reason (at least {ACCOUNT_STATUS_REASON_MIN_LEN} characters) is required to move an account to this status.",
            )
        update_data["account_status_reason"] = raw
        return raw
    if new_status not in REASON_REQUIRED_ACCOUNT_STATUSES:
        update_data["account_status_reason"] = None
        return None
    update_data["account_status_reason"] = raw or None
    return None
