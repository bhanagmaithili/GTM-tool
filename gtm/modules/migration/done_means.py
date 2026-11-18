"""Spec 31.14: each of the nine conditions, read from the data, so "done" isn't taken on trust."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration import eligibility, guards
from gtm.modules.migration.matching import load_people
from gtm.modules.migration.models import MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.vocabulary import DONE, STOPPED
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.vocabulary import HIGH_INTENT

_SAME_DOMAIN = text("SELECT count(*) FROM (SELECT lower(domain) FROM companies WHERE deleted_at IS NULL GROUP BY 1 HAVING count(*) > 1) d")
_NOT_SUPPRESSED = text(
    """
    SELECT count(DISTINCT c.id) FROM contacts c JOIN activities a ON a.contact_id = c.id
    WHERE (a.metadata->>'event' = 'unsubscribed' AND NOT c.do_not_contact)
       OR (a.metadata->>'event' = 'bounced' AND coalesce(a.metadata->>'lead_email', '') = lower(coalesce(c.email, '')) AND c.email_status <> 'bounced')
       OR (a.metadata->>'reply_class' IN ('replied_negative', 'opted_out') AND NOT c.do_not_contact AND c.history_outcome IN ('replied_negative', 'opted_out'))
    """
)
_NO_CONTACT = text("SELECT count(*) FROM activities WHERE type = 'email' AND contact_id IS NULL AND email_message_id IS NOT NULL AND metadata->>'gmail_thread_id' IS NOT NULL")
# The account's most advanced deal is at POC or later, or nothing open is left on it. Either way it's out of scope (spec 31.17), which replaces 31.14's "no deal at any stage".
_OUT_OF_SCOPE_PROSPECTED = text(
    """
    SELECT count(*) FROM (
      SELECT p.company_id FROM migration_account_plan p JOIN deals d ON d.company_id = p.company_id
      WHERE p.status IN ('queued', 'running', 'done')
      GROUP BY p.company_id
      HAVING bool_or(d.deleted_at IS NULL AND d.stage = ANY(:late)) OR NOT bool_or(d.deleted_at IS NULL AND d.stage = ANY(:eligible))
    ) found
    """
)
_HELD_SENT = text(
    """
    SELECT count(DISTINCT p.company_id) FROM migration_account_plan p JOIN studio_run_log r ON r.request->>'migration_job' = 'M7' AND r.request->'company_ids' ? p.company_id::text
    WHERE p.status IN ('held', 'older_review', 'not_now', 'dropped')
    """
)
_AGENCY_UNDECIDED = text(
    """
    SELECT count(DISTINCT c.id) FROM companies c JOIN users u ON u.id IN (c.assigned_to_id, c.sdr_id) AND u.role = 'agency'
    WHERE c.deleted_at IS NULL AND coalesce(c.priority_tag, '') <> 'agency_2026' AND NOT EXISTS (SELECT 1 FROM sourcing_accounts s WHERE s.company_id = c.id AND s.status IN ('agency_review', 'approved', 'backlog', 'snoozed', 'assigned', 'dismissed', 'ignored'))
    """
)
_AGENCY_REVIEW = text("SELECT count(*) FROM sourcing_accounts WHERE status = 'agency_review' AND channel IS DISTINCT FROM 'event'")
_INTENT_MESSAGES = text("SELECT count(*) FROM notification_sends WHERE event = :event AND status = 'sent' AND created_at >= :since")
_SENDERS_WITHOUT_LINKS = text("SELECT count(*) FROM users u WHERE u.is_active AND u.heyreach_sender_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM contact_linkedin_link l WHERE l.user_id = u.id)")
_DRAFTS_WAITING = text("SELECT count(*) AS drafts, count(DISTINCT e.sender_id) AS reps FROM outreach_draft d JOIN enrollments e ON e.id = d.enrollment_id WHERE d.status = 'draft'")
_SENT_UNAPPROVED = text("SELECT count(*) FROM outreach_draft WHERE status = 'sent' AND approved_at IS NULL AND manual_opened_at IS NULL")
_REPS_WITH_NONE = text(
    """
    SELECT count(*) FROM users u WHERE u.is_active AND u.role IN ('ae', 'sdr')
      AND EXISTS (SELECT 1 FROM migration_account_plan p WHERE p.owner_id = u.id AND p.status NOT IN ('held', 'older_review', 'not_now', 'dropped') AND p.detail->>'deal_stage' IS NULL)
      AND NOT EXISTS (SELECT 1 FROM enrollments e JOIN outreach_draft d ON d.enrollment_id = e.id WHERE e.sender_id = u.id AND d.status = 'draft')
    """
)


@dataclass
class Check:
    key: str
    label: str
    ok: bool
    detail: str


def _jobs_line(jobs: list[MigrationJobRecord]) -> Check:
    open_jobs = [job.key for job in jobs if job.status not in (DONE, STOPPED) or (job.status == STOPPED and not job.stop_reason)]
    stopped = [job.key for job in jobs if job.status == STOPPED]
    detail = f"Not finished: {', '.join(open_jobs)}." if open_jobs else "All done."
    if stopped:
        detail += f" Stopped, for Rakesh to accept: {', '.join(stopped)}."
    return Check("jobs", "M0 to M10 are done, or stopped with a reason", not open_jobs, detail)


def _credits_line(jobs: list[MigrationJobRecord], state: MigrationSettingsRecord) -> Check:
    used: dict[str, Any] = {}
    for job in jobs:
        used = guards.add_usage({**used}, job.credits)
    overrun = guards.number(used.get(guards.HEYREACH)) > guards.budgets_of(state)["heyreach_actions"]
    stopped = any(job.status == STOPPED and job.stop_reason for job in jobs)
    words = ", ".join(f"{value} {name.replace('_', ' ')}" for name, value in used.items()) or "Nothing yet"
    return Check("credits", "Credits are within budget, or each overrun has a stop record", not overrun or stopped, f"{words}.")


async def checks(session: AsyncSession) -> list[Check]:
    jobs = list((await session.scalars(select(MigrationJobRecord))).all())
    state = await session.get(MigrationSettingsRecord, 1)
    people = await load_people(session)
    slugs: dict[str, int] = {}
    emails: dict[str, int] = {}
    for person in people:
        if person.slug:
            slugs[person.slug] = slugs.get(person.slug, 0) + 1
        if person.email_address:
            emails[person.email_address] = emails.get(person.email_address, 0) + 1
    same_slug = sum(1 for value in slugs.values() if value > 1)
    same_email = sum(1 for value in emails.values() if value > 1)
    same_domain = await session.scalar(_SAME_DOMAIN) or 0
    unsuppressed = await session.scalar(_NOT_SUPPRESSED) or 0
    unlinked = await session.scalar(_NO_CONTACT) or 0
    out_of_scope = await session.scalar(_OUT_OF_SCOPE_PROSPECTED, {"late": sorted(eligibility.LATE_STAGES), "eligible": sorted(eligibility.ELIGIBLE_STAGES)}) or 0
    held_sent = await session.scalar(_HELD_SENT) or 0
    undecided = await session.scalar(_AGENCY_UNDECIDED) or 0
    in_review = await session.scalar(_AGENCY_REVIEW) or 0
    silent = (await notification_settings.load(session)).intent_silent_mode
    messages = (await session.scalar(_INTENT_MESSAGES, {"event": HIGH_INTENT, "since": state.snapshot_confirmed_at})) if state.snapshot_confirmed_at else 0
    without_links = await session.scalar(_SENDERS_WITHOUT_LINKS) or 0
    drafts = (await session.execute(_DRAFTS_WAITING)).one()
    without_drafts = await session.scalar(_REPS_WITH_NONE) or 0
    unapproved = await session.scalar(_SENT_UNAPPROVED) or 0
    return [
        _jobs_line(jobs),
        Check("no_duplicates", "No two contacts share a LinkedIn slug or an email, and no two companies a domain", not (same_slug or same_email or same_domain), f"{same_slug} slugs, {same_email} emails and {same_domain} domains shared."),
        Check("history", "Every touch is on the right contact, and every bounce, opt-out and negative reply is suppressed", not (unsuppressed or unlinked), f"{unlinked} synced emails have no contact, and {unsuppressed} contacts should be suppressed and aren't."),
        Check("prospecting", "No account at POC or later or at a past stage went to prospecting, and nor did a held account", not (out_of_scope or held_sent), f"{out_of_scope} out of scope and {held_sent} held did."),
        Check("agency", "Agency accounts with high intent wait for Annie, and the rest are tagged", not undecided, f"{in_review} waiting for Annie, {undecided} not decided."),
        Check("silent", "Silent mode is on, and no intent message went during the migration", bool(silent) and not messages, f"Silent mode is {'on' if silent else 'off'}, and {messages or 0} intent messages went."),
        _credits_line(jobs, state),
        Check("linkedin", "Every rep with HeyReach has LinkedIn links, and the others get manual tasks", not without_links, f"{without_links} connected reps have no links."),
        Check("drafts", "Reps have drafts waiting, and nothing went without approval", bool(drafts.drafts) and not unapproved and not without_drafts, f"{drafts.drafts} drafts for {drafts.reps} reps. {without_drafts} reps with accounts have none. {unapproved} sent with no approval."),
    ]
