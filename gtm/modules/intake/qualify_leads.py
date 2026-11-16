"""Qualification on arrival (R21 release 3): a new marketing lead is sent to the same Sourcing 3 qualifier the accounts use, by its company web address.

No account is written for it: the answer (Target, Needs review or Non-target, with a reason) goes into the lead's history. Fit means Target. With the
auto-accept switch on, a fit lead is taken on (intake/automation.py) and a Non-target one is marked Not a fit; "Needs review" waits for Annie with no label.
A lead with no company web address can't be qualified and waits for a person. Never lost: an unanswered lead is sent again (up to 3 tries) and is
in the inbox, acceptable by hand, the whole time.
"""
from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts import icp_verdict
from gtm.modules.intake import activity, automation, side, test_identity
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.intake.models import LeadAutomationRecord
from gtm.modules.prospecting.sources import normalize_domain
from gtm.modules.sourcing import qualify
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

BATCH = qualify.BATCH
RETRY_AFTER = timedelta(minutes=15)
TRIES = 3
RUN_TYPE = "qualify"  # the payload shape the qualifier workflow takes; the account qualifier uses the same words
AGENT = "Qualification agent"
SLOT = "marketing.qualify"  # its own Studio workflow and slot (Rakesh, 16 Nov): separate from account research (sourcing.qualify), so spend and logic are tracked and edited apart


def _domain(lead: Lead) -> str | None:
    """The company web address the qualifier judges. A test lead never goes by our own domain: it is judged as the company typed on it (test_identity)."""
    domain = normalize_domain(lead.domain or "") or None
    if lead.is_test and (domain is None or test_identity.is_own_domain(domain)):
        return test_identity.stand_in(lead.company_name)
    return domain


async def plan(session: AsyncSession, now: datetime, cfg: LeadAutomationRecord) -> int:
    """One run for the next leads waiting on a verdict. Needs the marketing.qualify slot on (the qualify switch is checked by the caller); off, the lead waits for a person."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if slot is None or not slot.ready or cfg.active_since is None:
        return 0
    answered = select(Event.lead_id).where(Event.kind.in_(("qualification_run", "fit", "not_a_fit")))
    leads = (await session.scalars(
        select(Lead).where(Lead.status == "pending", Lead.source.in_(("api", "import")), Lead.received_at >= cfg.active_since, Lead.id.not_in(answered)).order_by(Lead.received_at).limit(200).with_for_update(skip_locked=True)
    )).all()  # fmt: skip
    events = await automation.events_of(session, [lead.id for lead in leads])
    send: list[Lead] = []
    canned_done = 0
    for lead in leads:
        if lead.is_test and test_identity.is_marked_test(lead.email, _domain(lead)):
            canned_done += await _settle(session, lead, canned(lead), "canned", cfg, now)  # the agent is not asked
            continue
        if _domain(lead) is None:
            activity.add(session, lead.id, "qualification_run", "No company web address on the lead, so it can't be qualified: it waits for a person.", agent=AGENT, detail={"verdict": None, "why": "no_domain"})
            continue
        tries = [event for event in events[lead.id] if event.kind == "qualification_sent"]
        if len(tries) >= TRIES:
            if len(tries) == TRIES and not any(e.kind == "qualification_run" for e in events[lead.id]):
                activity.add(session, lead.id, "qualification_run", f"The qualification agent gave no answer after {TRIES} tries: it waits for a person.", agent=AGENT, detail={"verdict": None, "why": "no_answer"})
            continue
        if tries and now.replace(tzinfo=UTC) - tries[-1].at.astimezone(UTC) < RETRY_AFTER:
            continue
        send.append(lead)
        if len(send) == BATCH:
            break
    if send:
        session.add(StudioRunRecord(
            id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={"leads": len(send)}, skipped=[],
            request={"run_type": RUN_TYPE, "lead_ids": [str(lead.id) for lead in send]},
        ))  # fmt: skip
        for lead in send:
            activity.add(session, lead.id, "qualification_sent", f"Sent to the qualification agent ({_domain(lead)}).", agent=AGENT, detail={"domain": _domain(lead)}, at=now.replace(tzinfo=UTC))
    await session.commit()
    return len(send) + canned_done


async def _leads(session: AsyncSession, run: StudioRunRecord) -> list[Lead]:
    ids = [uuid.UUID(str(value)) for value in (run.request or {}).get("lead_ids") or []]
    return list((await session.scalars(select(Lead).where(Lead.id.in_(ids)).with_for_update())).all()) if ids else []


def _email_kind(lead: Lead) -> str | None:
    """"free" (a personal mailbox), "company" or None (no email): the qualifier is told what kind of address the lead wrote from."""
    from gtm.modules.intake.service import FREE_MAIL

    host = (lead.email or "").rpartition("@")[2].lower()
    return None if not host else "free" if host in FREE_MAIL else "company"


async def build(session: AsyncSession, run: StudioRunRecord) -> dict[str, Any]:
    items: dict[str, dict[str, Any]] = {}
    for lead in await _leads(session, run):
        domain = _domain(lead)
        if domain and domain not in items:
            items[domain] = {"domain": domain, "company_name": lead.company_name or domain, "signals": [], "past_context": {"lead": {"title": lead.title, "country": lead.country, "form": lead.form, "channel": lead.channel, "source": "marketing",
                                                                                                                 "message": (lead.message or "").strip()[:800] or None, "email_domain_kind": _email_kind(lead),
                                                                                                                 "lead_type": (lead.raw or {}).get("lead_type"), "test_lead": bool(lead.is_test)}}}
    if not items:
        raise StudioError("Those leads have gone since this was queued.")
    return {"run_type": RUN_TYPE, "accounts": list(items.values())[: BATCH]}


def _tidy(reason: str | None) -> str | None:
    """The agent's reason as a sentence part: no code words (not_a_fit -> not a fit), no stray spaces, and no full stop at the end (the line adds its own, never two)."""
    if not reason:
        return reason
    words = re.sub(r"\b(not_a_fit|non_target|needs_review|a_fit)\b", lambda m: m.group(1).replace("_", " "), reason, flags=re.I)
    return re.sub(r"\s+", " ", words).strip().rstrip(".。 ") or None


def canned(lead: Lead) -> dict[str, Any]:
    """The test verdict of a marked test lead: Target, side by the type it was given (a partnership type goes to the partner side). The agent is never called for it: no spend and no lookup of a real company by name."""
    partner = (lead.raw or {}).get("lead_type") == "partnership"
    return {"verdict": "Target", "reason": "A marked test lead: the qualification agent was not called (no spend, no real-company lookup), so it counts as verified. It never sends.",
            "side": "partnership" if partner else "sales", "motion": "M3" if partner else "M1", **({"partner_fit": "strong"} if partner else {})}


def _whole(text: str | None) -> str | None:
    """A long reason with no ending was cut off upstream (Studio's reply limit): drop the broken last word rather than show half of it."""
    if text and len(text) >= 150 and text[-1].isalpha() and " " in text:  # a finished reason ends in a stop, a quote, a digit, a bracket or a symbol, so only a bare letter looks cut
        return text.rsplit(" ", 1)[0].rstrip(",;: ") + "…"
    return text


def _could_be_partner(lead: Lead) -> bool:
    """A Non-target lead is set aside unless it might be a partner: only a partnership side, a flag, or a strong or possible partner fit keeps it for a person (an Unclear side alone does not)."""
    return lead.side == "partnership" or bool(lead.also_partner) or lead.partner_fit in ("strong", "possible")


async def _settle(session: AsyncSession, lead: Lead, item: dict[str, Any] | None, run_id: str, cfg: LeadAutomationRecord, now: datetime) -> int:
    """One lead's answer (the agent's, or the canned test verdict): written to its history, its side stored, and a fit or a Non-target dealt with. 1 when it was answered."""
    verdict = qualify._verdict(item.get("verdict")) if item else None
    if verdict is None:
        return 0  # no answer: it is sent again by the next tick, up to 3 tries
    reason = _tidy(_whole(qualify._text(item.get("reason")) if item else None))  # whole first (it needs the raw ending), then tidy
    overridden = verdict == "Needs review" and lead.is_test and test_identity.is_marked_test(lead.email, _domain(lead))
    if overridden:
        verdict, reason = "Target", "A marked test lead: counted as verified so accept, SDR, chat and sequence can be exercised. It never sends" + (f"; the agent said: {reason}" if reason else "")  # the .example site can't be checked
    tier = qualify._one_of(item.get("tier"), icp_verdict.TIERS) if item else None
    answer = side.parse(item)
    await side.store_importance(session, lead, None if overridden else item)  # the card must not show the agent's own words once the verdict is overridden
    partner = answer is not None and answer["side"] == "partnership" and lead.side_set_by_id is None
    said = f"The qualification agent says {verdict}" + (f" (tier {tier})" if tier else "") + (f": {reason}." if reason else ".") + (" It waits for Annie to decide." if verdict == "Needs review" else "")
    if run_id == "canned":
        said = "[TEST] " + said.replace("The qualification agent says", "Test verdict (the agent was not called):", 1)
    if partner:
        said = side.headline(verdict, answer, reason) + " The customer verdict doesn't apply: it waits for a person."  # a customer Non-target is never the headline for a partner
    activity.add(session, lead.id, "qualification_run", said, agent=AGENT, detail={"verdict": verdict, "tier": tier, "reason": reason, "run_id": run_id, "domain": _domain(lead)})
    if answer is not None:
        await side.apply_answer(session, lead, answer, verdict, reason, run_id)
    if lead.side == "partnership":
        # Never auto Not a fit, and never headlined by the customer verdict: a partner is no customer. A strong or possible partner is a fit for the partner route.
        if answer is not None and side.is_partner_fit(lead, verdict, answer):
            activity.add(session, lead.id, "fit", f"Fit: a {answer['partner_fit']} partner fit.", agent=AGENT)
    elif verdict == "Target":
        activity.add(session, lead.id, "fit", "Fit: a Target account.", agent=AGENT)
    elif verdict == "Non-target" and cfg.auto_accept_on and not (_could_be_partner(lead) or (lead.side == "unclear" and answer is not None)):  # a contradictory side answer is a person's call; no side signal at all is not
        lead.status, lead.reason, lead.decided_at = "not_a_fit", reason or "Not a target account", now
        activity.add(session, lead.id, "not_a_fit", f"Not a fit: {lead.reason}. No account research and no SDR unless an approver overturns it.", agent=AGENT, detail={"reason": lead.reason})
    return 1


async def finish(session: AsyncSession, run: StudioRunRecord, *, output: dict[str, Any] | None, now: datetime) -> int:
    """Read the answers. Without the auto-accept switch they are only written to each lead's history."""
    cfg = await automation.load(session)
    found: dict[str, dict[str, Any]] = {}
    for key in ("accounts", "others", "cross_routed", "results"):
        raw = (output or {}).get(key) or []
        for item in raw if isinstance(raw, list) else []:
            domain = normalize_domain(qualify._text(item.get("domain")) or "") if isinstance(item, dict) else None
            if domain and domain not in found:
                found[domain] = item
    answered = 0
    for lead in await _leads(session, run):
        if lead.status != "pending":
            continue  # a person decided it meanwhile
        answered += await _settle(session, lead, found.get(_domain(lead) or ""), str(run.id), cfg, now)
    return answered


async def end(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """End a marketing.qualify run and take in its answers. A failed run changes nothing: each lead is tried again later, then waits for a person."""
    run.status, run.ended_at, run.error = status, now, error
    answered = await finish(session, run, output=output, now=now)
    run.counts = {**(run.counts or {}), "answered": answered, "qualified_count": answered}  # the run log reads qualified_count: it said 0 though every verdict was written
    run.ingested_at = now
