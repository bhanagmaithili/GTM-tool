"""M1 lead flow (15 Nov 2026): when the automation gives a lead an SDR, its person becomes a prospect and joins the marketing sequence for its lead type.

Behind ``lead_automation.sequence_on`` (ships OFF). Nothing here sends: the sequence must be a reviewed one (Review and send), so every step lands in the SDR's Review as a draft.
Every step runs in its own savepoint and a failure or a hold is written to the lead's history; nothing in here can undo or block the assignment.

  1. the prospect: matched by email or LinkedIn (never overwritten), else inserted on the lead's existing account (lead_origin marketing, SDR = the assigned person).
     No account yet -> nothing is invented: a history line and stop (the accepted lead's company waits in Sales sourcing for Annie, and the account is made there).
  2. enrichment: the existing enrichment hooks only fill from Apollo after a Studio prospecting run, and this flow does no Apollo and no people search, so it is skipped (said in history).
  3. the sequence from the first active rule (lead_sequence_rules, in order) that matches the lead, enrolled with the same checks a rep's enrolment gets (rules.checks, reviewed, not automatic, sending as the SDR).
Partnership leads (motion M3/M5 or the partner workspace) are not enrolled until Rakesh decides.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intake import activity
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadAutomationRecord, LeadSequenceRuleRecord
from gtm.modules.prospects.commands import normalize_linkedin, same_linkedin
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import workspace
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import TEST_LEAD_ORIGIN

AGENT = "Lead automation"
LEAD_TYPES = ("demo_request", "event", "ad_content")
PARTNER_MOTIONS = frozenset({"M3", "M5"})
_DEMO = frozenset({"demo", "demos", "contact", "pricing", "trial", "meeting", "request"})
_EVENT = frozenset({"event", "events", "webinar", "conference", "summit", "booth", "expo", "trade", "tradeshow", "meetup"})
_AD = frozenset({"ad", "ads", "paid", "ppc", "adwords", "content", "ebook", "whitepaper", "guide", "report", "download", "gated", "newsletter", "linkedin", "google", "campaign"})


def lead_type(channel: str | None, form: str | None, raw: dict[str, Any] | None = None) -> str | None:
    """The type a website form was mapped to (raw["lead_type"], set by the webhook), else demo_request, event or ad_content from the lead's channel and form words; None when neither says (such a lead is not enrolled)."""
    mapped = (raw or {}).get("lead_type")
    if isinstance(mapped, str) and mapped in ("demo_request", "contact_sales", "content_download", "event"):
        return {"content_download": "ad_content"}.get(mapped, mapped)
    words = set(re.split(r"[^a-z0-9]+", f"{channel or ''} {form or ''}".lower()))
    for name, vocabulary in (("demo_request", _DEMO), ("event", _EVENT), ("ad_content", _AD)):
        if words & vocabulary:
            return name
    return None


def rule_matches(rule: LeadSequenceRuleRecord, *, workspace_name: str, motion: str | None, kind: str | None, key_id: uuid.UUID | None, channel: str | None, form: str | None) -> bool:
    """A null field on the rule matches anything; every field that is set must match."""
    return (
        (rule.workspace is None or rule.workspace == workspace_name)
        and (rule.motion is None or (motion or "").upper() == rule.motion.upper())
        and (rule.lead_type is None or rule.lead_type == kind)
        and (rule.key_id is None or rule.key_id == key_id)
        and (not (rule.channel_prefix or "").strip() or (channel or "").lower().startswith(rule.channel_prefix.strip().lower()))
        and (not (rule.form_contains or "").strip() or rule.form_contains.strip().lower() in (form or "").lower())
    )


def pick_rule(rules: list[LeadSequenceRuleRecord], **facts: Any) -> LeadSequenceRuleRecord | None:
    return next((rule for rule in sorted(rules, key=lambda r: (r.position, r.created_at or datetime.min)) if rule.active and rule_matches(rule, **facts)), None)


def is_partner_lead(lead: Lead, motion: str | None, session: AsyncSession | None = None) -> bool:
    raw = lead.raw or {}
    return (str(raw.get("motion") or motion or "").upper() in PARTNER_MOTIONS) or str(raw.get("workspace") or "").lower() == "partner" or workspace.current(session) == workspace.PARTNER


async def _say(session: AsyncSession, lead: Lead, kind: str, text: str, **detail: Any) -> None:
    await activity.record(session, lead.id, kind, text, agent=AGENT, detail=detail)


async def _account_of(session: AsyncSession, lead: Lead) -> AccountRecord | None:
    if lead.account_id:
        found = await session.get(AccountRecord, lead.account_id)
        if found is not None and found.deleted_at is None and found.merged_into_id is None:
            return found
    domain = (lead.domain or "").strip().lower()
    if not domain:
        return None
    return await session.scalar(select(AccountRecord).where(AccountRecord.domain == domain, AccountRecord.deleted_at.is_(None), AccountRecord.merged_into_id.is_(None)).limit(1))


async def find_or_add_prospect(session: AsyncSession, lead: Lead, account: AccountRecord, person: UserRecord, now: datetime) -> tuple[ProspectRecord, bool]:
    """The lead's person as a prospect: the same email or LinkedIn is matched and left as it is; otherwise one row is inserted on the account."""
    email = (lead.email or "").strip().lower() or None
    try:
        address = normalize_linkedin((lead.raw or {}).get("linkedin_url"))
    except Unprocessable:
        address = None
    found = await session.get(ProspectRecord, lead.prospect_id) if lead.prospect_id else None
    if found is not None and lead.is_test != (found.lead_origin == TEST_LEAD_ORIGIN):
        found = None
    if found is None and email:
        found = await session.scalar(select(ProspectRecord).where(func.lower(ProspectRecord.email) == email).order_by(ProspectRecord.company_id == account.id, ProspectRecord.created_at.desc()).limit(1))
    if lead.is_test and found is not None and found.lead_origin != TEST_LEAD_ORIGIN:
        # one email is one prospect, so a test lead can't have its own row beside a real person's; it never touches that record
        raise Unprocessable(f"{email} already belongs to a real prospect, and a test lead never uses a real person's record. Use another test address (for example name+zztest-2@beacon.li).")
    if found is None and address and not lead.is_test:
        for one in (await session.scalars(select(ProspectRecord).where(ProspectRecord.linkedin_url.is_not(None), ProspectRecord.company_id == account.id))).all():
            if same_linkedin(one.linkedin_url, address):
                found = one
                break
    if found is not None:
        return found, False
    notes = "; ".join(part for part in (f"Marketing lead: form {lead.form}" if lead.form else "Marketing lead", f"channel {lead.channel}" if lead.channel else None, f"message: {lead.message.strip()[:500]}" if (lead.message or "").strip() else None) if part)
    row = ProspectRecord(
        id=uuid.uuid4(), company_id=account.id, first_name=(lead.first_name or "").strip() or (lead.email or "Lead").split("@")[0], last_name=(lead.last_name or "").strip(), email=email, title=(lead.title or "").strip() or None,
        phone=(lead.phone or "").strip() or None, linkedin_url=address, events=[], email_open_count=0, email_click_count=0, assigned_to_id=account.assigned_to_id, sdr_id=person.id, sdr_name=person.name, sdr_assigned_at=now,
        lead_origin=TEST_LEAD_ORIGIN if lead.is_test else "marketing", marketing_channel=lead.channel, source="marketing_lead", source_detail=f"lead:{lead.id}", personalization_notes=notes,
        enrichment_data={"source": "marketing_lead", "lead_id": str(lead.id), "form": lead.form, "added_at": now.isoformat()}, created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    return row, True


async def _motion_of(session: AsyncSession, lead: Lead) -> str | None:
    from gtm.modules.sourcing.models import SourcingAccountRecord

    return await session.scalar(select(SourcingAccountRecord.motion).where(SourcingAccountRecord.source_id == f"lead:{lead.id}").limit(1))


async def start(session: AsyncSession, lead: Lead, person: UserRecord, cfg: LeadAutomationRecord, now: datetime) -> str:
    """Returns "enrolled", "held", "queued" or "skipped". Never raises: every problem becomes a history line."""
    stage = "start"
    try:
        stage = "partner check"
        async with session.begin_nested():
            motion = await _motion_of(session, lead)
            partner = is_partner_lead(lead, motion, session)
        if partner:
            await _say(session, lead, "sequence_held", "Partner lead: not enrolled until decided.", reason="partner")
            return "skipped"
        stage = "sequence rule"
        kind = lead_type(lead.channel, lead.form, lead.raw)
        rules = list((await session.scalars(select(LeadSequenceRuleRecord).where(LeadSequenceRuleRecord.active.is_(True)))).all())
        rule = pick_rule(rules, workspace_name=workspace.current(session), motion=motion, kind=kind, key_id=lead.key_id, channel=lead.channel, form=lead.form)
        if rule is None:
            await _say(session, lead, "sequence_held", "No sequence rule matched." + ("" if kind else " The lead's type can't be told from its channel and form either."), reason="no_rule", lead_type=kind)
            return "skipped"
        sequence_id = rule.sequence_id
        if lead.is_test:
            stage = "simulation"
            return await _simulate(session, lead, person, sequence_id, kind)
        stage = "account"
        account = await _account_of(session, lead)
        if account is None:
            await _say(session, lead, "sequence_held", "The company is not an account yet (Annie approves it in Sales sourcing), so no prospect was added and no sequence started.", reason="no_account", lead_type=kind)
            return "skipped"
        stage = "prospect"
        async with session.begin_nested():
            prospect, added = await find_or_add_prospect(session, lead, account, person, now)
            lead.prospect_id = prospect.id
            if lead.account_id is None:
                lead.account_id = account.id
        await _say(session, lead, "prospect_added", (f"Added {prospect.name or prospect.email} as a prospect at {account.name}, SDR {person.name}." if added else f"{prospect.name or prospect.email} is already a prospect at their account; matched by email or LinkedIn and left as it is."), prospect_id=str(prospect.id), added=added)
        await _say(session, lead, "prospect_added", "Enrichment skipped: the enrichment hooks fill from Apollo after a prospecting run, and this flow uses no Apollo and no people search.", enrichment="skipped")
        return await _enrol(session, lead, person, prospect, account, kind or "other", sequence_id, now)
    except Exception as error:  # noqa: BLE001 - nothing here may undo the assignment
        await _say(session, lead, "sequence_held", f"The marketing sequence step failed at {stage} and was skipped: {str(error)[:200]}", reason="error")
        return "held"


async def _simulate(session: AsyncSession, lead: Lead, person: UserRecord, sequence_id: uuid.UUID, kind: str | None) -> str:
    """A test lead never makes an account, a prospect, an enrolment or a draft, so nothing lands in Sales sourcing or anyone's lists. History says what the rule picked
    and how step 1 would read for this lead, signed as the person it was assigned to: it proves the rule match, the merge fields and the signature, nothing more."""
    from gtm.modules.sequences import engine
    from gtm.modules.sequences.merge import SIGN_OFF, render, values_for
    from gtm.modules.sequences.models import SequenceRecord

    sequence = await session.get(SequenceRecord, sequence_id)
    if sequence is None or sequence.archived_at is not None:
        await _say(session, lead, "sequence_held", "[TEST] Simulation only: the sequence the rule picks no longer exists.", reason="sequence_gone", simulated=True, lead_type=kind)
        return "skipped"
    steps = await engine.steps_of(session, sequence.current_version_id)
    sender = person.name if person.name and person.role != "ceo" else None
    values = values_for(first_name=lead.first_name, last_name=lead.last_name, title=lead.title, company=lead.company_name, sender_name=sender)
    if not steps:
        reads = "the sequence has no published step 1 yet"
    elif steps[0].kind == "email":
        subject, body = render(steps[0].subject, values)[0] or "(no subject)", render(steps[0].body, values)[0].strip()
        reads = f"step 1 is an email, subject {subject!r}, reading: {body[:600]}{'…' if len(body) > 600 else ''}"
    else:
        reads = f"step 1 is a {steps[0].kind} task: {render(steps[0].title, values)[0] or steps[0].kind}"
    await _say(session, lead, "sequence_held", f"[TEST] SIMULATION ONLY: no account, no prospect, no enrolment and no draft was made, and nothing is sent. The rule picks the sequence {sequence.name} ({kind or 'no type'}); {reads}. Signed as {sender or SIGN_OFF}.",
               reason="simulation", simulated=True, sequence_id=str(sequence_id), lead_type=kind)
    return "skipped"


async def _enrol(session: AsyncSession, lead: Lead, person: UserRecord, prospect: ProspectRecord, account: AccountRecord, kind: str, sequence_id: uuid.UUID, now: datetime) -> str:
    from gtm.modules.sequences import engine, enroll, rules
    from gtm.modules.sequences.models import SequenceRecord

    sequence = await session.get(SequenceRecord, sequence_id)
    why = None
    if sequence is None or sequence.archived_at is not None:
        why = "the chosen sequence no longer exists"
    elif sequence.workspace != workspace.current(session):
        why = f"{sequence.name} belongs to another workspace"
    elif not sequence.reviewed:
        why = f"{sequence.name} is not a Review and send sequence, so it would send on its own"
    elif sequence.status != "active" or sequence.current_version_id is None:
        why = f"sequence not live: {sequence.name} is not published yet"
    if why:
        await _say(session, lead, "sequence_held", f"Held: {why}." if not why.startswith("sequence not live") else f"Not enrolled, {why}.", reason="sequence_not_usable", lead_type=kind, sequence_id=str(sequence_id))
        return "held"
    conf = await engine.settings(session)
    async with session.begin_nested():
        found = (await rules.checks(session, actor_id=person.id, is_admin=False, prospect_ids=[prospect.id], emails=False, settings=conf, reviewed=True, automatic=False, as_sender=person.id, role=person.role))[0]
    if not found.ok:
        await _say(session, lead, "sequence_held", f"Held, not enrolled in {sequence.name}: {found.reason or 'a sequence rule applies'}", reason="rule", rule=found.reason, lead_type=kind, sequence_id=str(sequence.id))
        return "held"
    try:
        async with session.begin_nested():
            enrollment = await enroll.begin(session, sequence, prospect, account, by=person.id, sender=person.id, conf=conf)
            if enrollment.status != "queued":
                await engine.schedule_next(session, enrollment, after=0, base=engine.now_utc(), conf=conf)
    except IntegrityError:
        await _say(session, lead, "sequence_held", f"Held: {prospect.name or prospect.email} is already in a sequence with {person.name} as sender.", reason="already_enrolled")
        return "held"
    queued = enrollment.status == "queued"
    drafting = "" if queued else await _draft_day_one(session, enrollment, sequence, person, now)
    await _say(session, lead, "sequence_started", f"{'Queued for' if queued else 'Enrolled in'} {sequence.name} ({kind.replace('_', ' ')}), sender {person.name}: " + ("waits for room in their day." if queued else "every step lands in their Review as a draft; nothing sends by itself." + drafting) + (" It is a test lead: every draft is labelled TEST and nothing is ever sent." if lead.is_test else ""), sequence_id=str(sequence.id), enrollment_id=str(enrollment.id), lead_type=kind)
    return "queued" if queued else "enrolled"


async def _draft_day_one(session: AsyncSession, enrollment: Any, sequence: Any, person: UserRecord, now: datetime) -> str:
    """The first written drafts are asked for now, due today whatever the hour (as outreach/draft_now.py does), when the drafter is on; otherwise the normal tick writes them. Never fails the enrolment."""
    from gtm.modules.outreach import drafter
    from gtm.modules.outreach.models import OutreachDraftRecord as Draft
    from gtm.modules.outreach.vocabulary import WRITTEN_CHANNELS
    from gtm.modules.sequences.models import RunRecord

    try:
        async with session.begin_nested():
            slot = await drafter.usable_slot(session, sequence.workspace)
            if slot is None:
                return " The drafter is not switched on, so the normal drafting tick writes them."
            drafts = list((await session.scalars(select(Draft).where(Draft.enrollment_id == enrollment.id, Draft.channel.in_(WRITTEN_CHANNELS), Draft.status == "draft", Draft.drafting_run_id.is_(None)).order_by(Draft.created_at))).all())
            if not drafts:
                return " Nothing for the drafter to write on day one."
            for draft in drafts:
                run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
                if run is not None:
                    run.due_at = now  # so it shows under Due today, whatever the hour
            await drafter._queue(session, slot, drafts, person.id, "batch", now)
            return f" {len(drafts)} draft(s) asked for from the drafter now."
    except Exception as error:  # noqa: BLE001
        return f" Drafting could not be started now ({str(error)[:120]}); the normal tick will write them."
