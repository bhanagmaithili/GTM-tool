from datetime import datetime
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.visibility import unscoped_for_background_job
from app.models.company import Company
from app.models.contact import Contact
from app.services.sequences import follow_owner_change
from gtm.modules.deals import owners as deal_owners
from gtm.modules.tasks import handover as task_handover


class CascadeResult(NamedTuple):
    """Outcome of cascading a company-level owner change to its contacts.

    ``kept_divergent`` are deliberate per-contact overrides (a third rep holds
    the prospect) that the cascade leaves alone — callers MUST surface the
    count to the user instead of letting the divergence stay invisible; silent
    skips are how account and prospect ownership drifted apart in prod.
    """

    contacts: list[Contact]
    moved: list[Contact]
    kept_divergent: list[Contact]


def reset_contact_outreach_progress(contact: Contact) -> None:
    """Clear current prospect progress when SDR ownership changes.

    Two things happen here:

    1. The denormalized per-channel state (the columns the prospect table and
       ProgressCell read directly) is wiped so the incoming SDR sees an
       untouched prospect.
    2. `sdr_assigned_at` is stamped. Counts that are *aggregates* over the
       Activity table — call attempts, latest-activity signal, sequence step
       state — cannot be zeroed without destroying the audit trail, so read
       paths compare against this watermark and ignore anything older.

    Raw Activity rows are deliberately left untouched: they are the record of
    what the previous SDR actually did.
    """
    now = datetime.utcnow()
    # Instantly holds LIFETIME totals per lead and the poller only ever moves
    # the count upwards, so remember what we wiped — otherwise the next sync
    # restores the previous SDR's opens/clicks. See app/tasks/instantly_sync.py.
    contact.instantly_open_baseline = (contact.instantly_open_baseline or 0) + (
        contact.email_open_count or 0
    )
    contact.instantly_click_baseline = (contact.instantly_click_baseline or 0) + (
        contact.email_click_count or 0
    )
    contact.email_open_count = 0
    contact.email_click_count = 0
    contact.email_last_opened_at = None
    contact.call_status = None
    contact.call_disposition = None
    contact.call_notes = None
    contact.call_last_at = None
    contact.next_followup_at = None
    contact.linkedin_status = None
    contact.linkedin_last_at = None
    contact.sequence_status = None
    contact.instantly_status = None
    contact.sdr_assigned_at = now


def instantly_counts_since_assignment(contact: Contact, lead: dict) -> tuple[int, int]:
    """Return the (opens, clicks) an Instantly lead has earned under the current SDR.

    Instantly's API reports LIFETIME totals per lead and has no notion of our
    reassignments, so the raw numbers would resurrect the previous SDR's
    engagement on the first poll after a reset. Subtracting the baseline
    recorded at reassignment leaves only what accrued since.
    """
    opens = int(lead.get("email_open_count") or 0) - (contact.instantly_open_baseline or 0)
    clicks = int(lead.get("email_click_count") or 0) - (contact.instantly_click_baseline or 0)
    return max(0, opens), max(0, clicks)


def open_timestamp_within_assignment(
    contact: Contact, opened_at: datetime | None
) -> datetime | None:
    """Drop an Instantly open timestamp that predates the current SDR's tenure."""
    if opened_at is None:
        return None
    watermark = contact.sdr_assigned_at
    if watermark is not None and opened_at < watermark:
        return None
    return opened_at


def status_within_assignment(
    contact: Contact, last_activity_at: datetime | None
) -> bool:
    """Whether an Instantly-derived STATUS may be applied to this prospect.

    Instantly has no notion of our reassignments, so on every poll it re-offers
    the campaign outcome it has always held ("bounced", "unsubscribed", …). For a
    prospect that changed hands, re-applying an outcome earned under the previous
    SDR undoes the reset — the count reset alone is not enough, because the
    status is what lights the channel lane up in the UI.

    `last_activity_at` is when Instantly last did something with this lead
    (normally `timestamp_last_contact`). A prospect that was never reassigned is
    unaffected. A missing timestamp means Instantly cannot show the activity is
    the current owner's, so for a reassigned prospect it is treated as stale.

    NOTE: suppressing the status does NOT lose the "do not email this address"
    signal — a bounce also clears `email_verified`, which is never restored by
    the reset, and the bounce Activity row is kept for the timeline.
    """
    watermark = contact.sdr_assigned_at
    if watermark is None:
        return True
    if last_activity_at is None:
        return False
    return last_activity_at >= watermark


def _cascade_contacts_stmt(company: Company):
    """Contacts an account-level (sourcing) AE/SDR change may cascade to.

    A SHARED account (a regular account that also has marketing prospects) keeps
    its marketing prospects out of the sourcing cascade: they follow the account's
    separate marketing owners instead. Marketing-only accounts cascade to all
    their prospects, which are all marketing.
    """
    stmt = unscoped_for_background_job(Contact, "sdr reassignment system work").where(Contact.company_id == company.id)
    if company.lead_origin != "marketing":
        stmt = stmt.where(or_(Contact.lead_origin.is_(None), Contact.lead_origin != "marketing"))
    return stmt


async def sync_company_sdr_assignment_to_contacts(
    session: AsyncSession,
    company: Company,
    previous_sdr_id: UUID | None,
) -> CascadeResult:
    """Cascade company SDR changes to every prospect of the account.

    The account's owners are always its prospects' (Rakesh, 4 Nov): the old
    per-contact split (a timezone handoff) is retired, so a prospect with a
    different SDR follows too. An account with no SDR leaves its prospects as
    they are. ``kept_divergent`` stays in the result for callers, and is empty.
    """
    sdr_changed = company.sdr_id != previous_sdr_id
    if sdr_changed:
        company.sdr_assigned_at = datetime.utcnow()

    contacts = (
        await session.execute(_cascade_contacts_stmt(company))
    ).scalars().all()
    moved: list[Contact] = []
    kept_divergent: list[Contact] = []
    for contact in contacts:
        if company.sdr_id is None or contact.sdr_id == company.sdr_id:
            continue
        previous_contact_sdr_id = contact.sdr_id
        contact.sdr_id = company.sdr_id
        contact.sdr_name = company.sdr_name
        reset_contact_outreach_progress(contact)
        # Open sequence steps the outgoing SDR held move with the prospect.
        await follow_owner_change(
            session,
            contact_id=contact.id,
            previous_owner_id=previous_contact_sdr_id,
            new_owner_id=contact.sdr_id,
        )
        contact.updated_at = datetime.utcnow()
        session.add(contact)
        moved.append(contact)

    # The other open tasks the last SDR had on the account go too (spec 53.4).
    await task_handover.follow_account_owner(session, company.id, previous_sdr_id, company.sdr_id, datetime.utcnow())
    # Its deals with no SDR take the new one, and its live deals the same SDR as the account (spec 45 and 45.5).
    await deal_owners.follow_account(session, company.id, datetime.utcnow(), sync_live=True)
    return CascadeResult(contacts=list(contacts), moved=moved, kept_divergent=kept_divergent)


async def sync_company_ae_assignment_to_contacts(
    session: AsyncSession,
    company: Company,
    previous_ae_id: UUID | None,
) -> CascadeResult:
    """AE mirror of the SDR cascade: every prospect follows the account's AE.

    Previously this logic was copy-pasted inline in both assignment endpoints
    (single + bulk), which is exactly how the two drifted. AE moves never reset
    outreach progress — the cadence belongs to the SDR motion.
    """
    contacts = (
        await session.execute(_cascade_contacts_stmt(company))
    ).scalars().all()
    moved: list[Contact] = []
    kept_divergent: list[Contact] = []
    for contact in contacts:
        if company.assigned_to_id is None or contact.assigned_to_id == company.assigned_to_id:
            continue
        previous_contact_ae_id = contact.assigned_to_id
        contact.assigned_to_id = company.assigned_to_id
        contact.assigned_rep_email = company.assigned_rep_email
        await follow_owner_change(
            session,
            contact_id=contact.id,
            previous_owner_id=previous_contact_ae_id,
            new_owner_id=contact.assigned_to_id,
        )
        contact.updated_at = datetime.utcnow()
        session.add(contact)
        moved.append(contact)

    # The other open tasks the last AE had on the account go too (spec 53.4).
    await task_handover.follow_account_owner(session, company.id, previous_ae_id, company.assigned_to_id, datetime.utcnow())
    # Its deals with no owner take the new AE, and its live deals the same AE as the account (spec 45 and 45.5).
    await deal_owners.follow_account(session, company.id, datetime.utcnow(), sync_live=True)
    return CascadeResult(contacts=list(contacts), moved=moved, kept_divergent=kept_divergent)


def set_company_slot(company: Company, user, *, is_sdr: bool) -> None:
    """Write an account's AE or SDR, with the name and email kept beside it. None clears it."""
    if is_sdr:
        company.sdr_id, company.sdr_email, company.sdr_name = (user.id, user.email, user.name) if user else (None, None, None)
    else:
        company.assigned_to_id, company.assigned_rep, company.assigned_rep_email, company.assigned_rep_name = (user.id, user.name, user.email, user.name) if user else (None, None, None, None)


async def deal_owner_to_account(session: AsyncSession, deal, *, is_sdr: bool) -> None:
    """Someone changed the AE or SDR on a live deal: the account, and so its other live deals, take the same (spec 45.5).

    Clearing a deal's slot leaves the account as it is, and someone who's left is never written to an account.
    The account's AE and SDR are its sales owners, so a partner deal never writes them (spec 46.4).
    """
    from app.models.user import User
    from gtm.platform import workspace

    if workspace.current(session) == workspace.PARTNER:
        return

    company = await session.get(Company, deal.company_id) if deal.company_id else None
    person_id = deal.sdr_id if is_sdr else deal.assigned_to_id
    user = await session.get(User, person_id) if person_id else None
    if company is None or user is None or not user.is_active:
        return
    previous = company.sdr_id if is_sdr else company.assigned_to_id
    if previous == user.id:
        # The account has them already, so it's only its other live deals that may not.
        await deal_owners.follow_account(session, company.id, datetime.utcnow(), sync_live=True)
        return
    set_company_slot(company, user, is_sdr=is_sdr)
    company.updated_at = datetime.utcnow()
    session.add(company)
    if is_sdr:
        await sync_company_sdr_assignment_to_contacts(session, company, previous)
    else:
        await sync_company_ae_assignment_to_contacts(session, company, previous)


async def prospects_take_account_owners(session: AsyncSession, company_id: UUID | None, contact_ids) -> None:
    """Prospects just linked to (or moved onto) an account take its owners: the account's owners are always theirs
    (Rakesh, 4 Nov). Only those prospects: the rest of the account is the repair tool's. A slot the account has empty is
    left. Flushes first, so the links are in place. Caller commits."""
    ids = [contact_id for contact_id in contact_ids if contact_id]
    if company_id is None or not ids:
        return
    from gtm.modules.accounts import handover

    await session.flush()
    await handover.align_prospects(session, company_id, datetime.utcnow(), only=ids)


OWNERS_FROM_ACCOUNT = "Owners come from the account; change them there."


async def owner_set_by_account(session: AsyncSession, contact, *, is_sdr: bool) -> UUID | None:
    """The owner the account gives this prospect in that slot, or None when the account leaves it empty (and the prospect's
    own may be set). A shared account's marketing prospects go by its marketing owners."""
    if not contact.company_id:
        return None
    company = await session.get(Company, contact.company_id)
    if company is None:
        return None
    if contact.lead_origin == "marketing" and company.lead_origin != "marketing":
        return company.marketing_sdr_id if is_sdr else company.marketing_ae_id
    return company.sdr_id if is_sdr else company.assigned_to_id


def take_account_slots(contact: Contact, company: Company) -> None:
    """In memory, for a prospect being linked: the account's owners become theirs (its marketing ones for a shared account's
    marketing prospect). A slot the account has empty leaves theirs."""
    marketing = contact.lead_origin == "marketing" and company.lead_origin != "marketing"
    ae, ae_email = (company.marketing_ae_id, company.marketing_ae_email) if marketing else (company.assigned_to_id, company.assigned_rep_email)
    sdr, sdr_name = (company.marketing_sdr_id, company.marketing_sdr_name) if marketing else (company.sdr_id, company.sdr_name)
    if ae and contact.assigned_to_id != ae:
        contact.assigned_to_id, contact.assigned_rep_email = ae, ae_email
    if sdr and contact.sdr_id != sdr:
        contact.sdr_id, contact.sdr_name = sdr, sdr_name
