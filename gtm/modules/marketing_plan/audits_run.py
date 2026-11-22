"""Run an audit: a Studio agent (the answer comes back on the callback) or a report the CRM computes. Behind an OFF switch, admin only, nothing is sent.

The switch is ``marketing_plan_audits_enabled`` in the sourcing settings' intent block (default OFF): every run costs Studio spend, so none starts until it is on.
A run Studio never answers is marked Failed after 30 minutes, with a retry.
"""
from __future__ import annotations

import dataclasses
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError, studio_client
from gtm.modules.marketing_plan import audits_known, audits_preflight, audits_site_query, audits_words, findings
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord
from gtm.modules.marketing_plan.models import MotionRecord
from gtm.modules.sourcing import connection
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

SWITCH = "marketing_plan_audits_enabled"
TIMEOUT = timedelta(minutes=30)
CALLBACK_PATH = "/api/v2/marketing/control/audits/callback"


async def enabled(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).intent or {}).get(SWITCH))


async def set_enabled(session: AsyncSession, on: bool) -> None:
    row = await load_settings(session)
    row.intent = {**(row.intent or {}), SWITCH: on}


def blocked(audit: AuditRecord, on: bool) -> str | None:
    """Why this audit cannot run now, in words; None when it can."""
    if not on:
        return "Audit runs are switched off (they use Studio)."
    if not audit.enabled:
        return "This audit is switched off."
    if audit.blocked_reason:
        return audit.blocked_reason
    if audit.kind == "studio" and not audit.agent_id and audit.key != "answer_check":  # the answer check reads Reddit answers itself; only other platforms would need an agent
        return "No Studio agent id yet."
    return None


async def load_known(session: AsyncSession) -> int:
    """Add the audits that are missing, by key. Returns how many were added."""
    existing = {a.key: a for a in await session.scalars(select(AuditRecord))}
    have = set(existing)
    for row in audits_known.KNOWN:  # only blanks are filled: the agent id and mode the Marketing agent gave, never an admin's edit
        found = existing.get(row["key"])
        if found is not None:
            found.agent_id = found.agent_id or row.get("agent_id")
            found.mode = found.mode or row.get("mode") or None
            if found.mode == "LINK TAG" and row.get("mode") == "LINK_TAG":  # the Marketing agent's spelling of 17 Nov; any other edit stays
                found.mode = "LINK_TAG"
            found.slot = found.slot or row.get("slot")
    motions = {m.key: m.id for m in await session.scalars(select(MotionRecord))}
    added = 0
    for order, row in enumerate(audits_known.KNOWN):
        if row["key"] in have:
            continue  # an existing audit is never touched, so an edit stays (an empty agent id or mode is filled below)
        session.add(AuditRecord(key=row["key"], name=row["name"], kind=row["kind"], agent_id=row.get("agent_id"), mode=row.get("mode"), motion_id=motions.get(row["motion"]),
                                blocked_reason=row.get("blocked_reason"), sort_order=order,
                                slot=row.get("slot"), schedule=row.get("schedule", "manual"), schedule_day=row.get("day"), enabled=not row.get("off", False)))  # fmt: skip
        added += 1
    return added


async def expire(session: AsyncSession, now: datetime | None = None) -> int:
    """Running audits Studio never answered, past the timeout, become Failed."""
    now = now or utc_now_naive()
    stale = (await session.scalars(select(AuditRunRecord).where(AuditRunRecord.status == "running", AuditRunRecord.started_at < now - TIMEOUT))).all()
    for run in stale:
        run.status, run.ended_at, run.error = "failed", now, "Studio did not answer within 30 minutes. Run it again."
        worded = await session.scalar(select(AuditRecord.key).where(AuditRecord.id == run.audit_id))
        if worded in audits_preflight.WORDED:  # the mock's words, kept on the run for the screen and the API
            run.error = audits_words.NO_ANSWER[1]
            run.output = {**(run.output if isinstance(run.output, dict) else {}), "refusal": audits_words.refusal(audits_words.NO_ANSWER)}
        from gtm.modules.community_watch import answer_check

        await answer_check.release(session, run.id, "the check did not answer in time")  # its cards go back to Not checked, never stay Waiting
    return len(stale)


def _callback_url() -> str:
    return f"{get_settings().frontend_url.rstrip('/')}{CALLBACK_PATH}"


async def is_running(session: AsyncSession, audit: AuditRecord) -> bool:
    return await _running(session, audit)


async def _running(session: AsyncSession, audit: AuditRecord) -> bool:
    return bool(await session.scalar(select(func.count()).select_from(AuditRunRecord).where(AuditRunRecord.audit_id == audit.id, AuditRunRecord.status == "running")))


async def _skipped(session: AsyncSession, audit: AuditRecord, run: AuditRunRecord, reason: str, word: tuple[str, str, str] | None = None, sent: dict | None = None) -> AuditRunRecord:
    """Nothing to send: no paid Studio call, a plain reason, and nothing found before is called fixed (never run blind). ``word`` is the mock's refusal (stored on the run for the screen and the API); ``sent`` the key names and sizes."""
    out: dict[str, Any] = {"findings": [], "summary": reason}
    if word:
        out["refusal"] = audits_words.refusal(word)
    if sent:
        out["sent"] = sent
    await findings.apply(session, audit, run, out, complete=False)
    run.status, run.ended_at, run.summary, run.output = "succeeded", utc_now_naive(), reason, out
    await session.commit()
    return run


async def start(session: AsyncSession, audit: AuditRecord, by: uuid.UUID | None, event: dict | None = None, subject: dict | None = None) -> AuditRunRecord:
    """Start one run. Raises with the reason when it cannot. The run row is saved before Studio is called, so the answer always finds it."""
    await expire(session)
    word = audits_preflight.blocked_words(audit, blocked(audit, await enabled(session)))
    if word:
        raise Unprocessable(word[1])
    await session.execute(select(AuditRecord.id).where(AuditRecord.id == audit.id).with_for_update())  # one start at a time: a beat tick and a Run now cannot both pass the check below
    if await _running(session, audit):
        raise Unprocessable(audits_words.BUSY[1])
    run = AuditRunRecord(audit_id=audit.id, status="running", started_by_id=by, started_at=utc_now_naive())
    session.add(run)
    await session.flush()
    if audit.kind == "crm_report":
        from gtm.modules.marketing_plan import audits_reports

        out = await audits_reports.compute(session, audit)
        await findings.apply(session, audit, run, out, complete=bool(out.get("complete", True)))
        run.status, run.ended_at, run.summary, run.output = "succeeded", utc_now_naive(), out.get("summary"), out
        await session.commit()
        return run
    if audit.key == "answer_check":  # Reddit answers: checked by the CRM through Reddit's API (no Studio call, no paid call)
        from gtm.modules.community_cards.models import CommunityCardRecord as CardRecord
        from gtm.modules.community_watch import answer_check

        ok, bad, other = await answer_check.check_reddit_cards(session)
        if not audit.agent_id:  # no Studio check exists for other platforms: they say so and stay Not checked
            for card in await session.scalars(select(CardRecord).where(CardRecord.status == "answered", CardRecord.verify_status == answer_check.WAITING)):
                if not answer_check.is_reddit(card.answer_url):
                    card.verify_status, card.verify_run_id, card.verify_note = answer_check.NOT_CHECKED, None, "no reader for this platform"
            summary = f"Reddit answers: {ok} verified, {bad} not verified, {other} not checked."
            run.status, run.ended_at, run.summary, run.output, run.found, run.new_found, run.fixed = "succeeded", utc_now_naive(), summary, {"findings": [], "summary": summary}, ok + bad + other, ok, bad
            await session.commit()
            return run
    try:
        access = dataclasses.replace(await connection.agent_access(session), callback_url=_callback_url())
    except StudioError as problem:
        raise Unprocessable(str(problem)) from None
    clients, pages = None, None
    if audit.key == "expansion_triggers":  # the CRM picks who the agent may look at: holds, open deals and plays already in hand are left out here, not by the model
        from gtm.modules.marketing_plan import audits_advocacy

        clients = await audits_advocacy.expansion_clients(session)
        if not clients:
            out = {"findings": [], "summary": "No customer is free to check (all are on hold, in an open deal or already have a play)."}
            await findings.apply(session, audit, run, out, complete=False)  # nobody was checked, so nothing found before is called fixed
            run.status, run.ended_at, run.summary, run.output = "succeeded", utc_now_naive(), out["summary"], out
            await session.commit()
            return run
    claims_input: dict = {}
    if audit.key in ("claims", "claims_site"):  # R-126: the approved facts (end dates, wording) and who may be named; an anonymised customer never appears by name
        from gtm.modules.marketing_plan import audits_claims

        claims_input = await audits_claims.inputs(session, audit.key, run.id)
    gate = await audits_preflight.gate(session, audit, subject, event)  # the same gate the dry run uses: nothing to send = no paid run, a plain reason; a required input missing = Needs input, no paid run
    inputs, sent = gate.inputs, audits_preflight.sent_of(gate.inputs)
    if gate.refusal and gate.refusal[0] == "needs_input":
        out = {"findings": [], "summary": gate.refusal[1], "refusal": audits_words.refusal(gate.refusal), "sent": sent}
        run.status, run.ended_at, run.error, run.summary, run.output = "failed", utc_now_naive(), gate.refusal[1], gate.refusal[1], out  # nothing is filed or closed
        await session.commit()
        return run
    if gate.refusal:
        return await _skipped(session, audit, run, gate.refusal[1], gate.refusal, sent)
    site = audit.key in audits_preflight.WORDED  # the Site audit agent's own request shape (audits_site_query): {slot, run_id, crm_run_id, data}, 5 pages per call
    calls = audits_site_query.parts(inputs.get("pages") or []) if site else []
    if site:
        sent = audits_preflight.sent_of(audits_site_query.data_of(inputs, calls[0]))
    if audit.key == "ai_answers":  # the monitor's own request (crm_run_id only, never run_id) and its calls one after another
        from gtm.modules.marketing_plan import audits_ai_chain

        return await audits_ai_chain.begin(session, audit, run, access, gate)
    run.output = {"sent": sent, "warnings": [audits_words.refusal(w) for w in gate.warnings], **_part_of(1, calls)}  # what this run was sent, kept until the answer comes back (the callback keeps it)
    answers = None
    if audit.key == "answer_check":  # W1: the answer links of cards still waiting or not checked
        from gtm.modules.community_watch import answer_check

        answers = await answer_check.attach(session, run)
        if not answers:
            out = {"findings": [], "summary": "No answered card is waiting for a check."}
            run.status, run.ended_at, run.summary, run.output = "succeeded", utc_now_naive(), out["summary"], out
            await session.commit()
            return run
    watch_rows: list = []
    if audit.key == "community_scout":  # W1: the watch list in Settings (the audit's plain watch text is used only while the list is empty)
        from gtm.modules.community_watch import service as watch_service

        watch_rows = await watch_service.for_scout(session)
    if audit.key == "community_scout" and not watch_rows and not (audit.watch or "").strip():
        return await _skipped(session, audit, run, "No data yet: the watch list is empty.")
    await session.commit()
    motion = await session.get(MotionRecord, audit.motion_id) if audit.motion_id else None
    if site:
        await _send(session, audit, run, access, audits_site_query.request(run.id, inputs, calls[0]))
        return run
    query = {"audit": audit.key, "mode": audit.mode, "motion": motion.key if motion else None, "audit_id": str(audit.id), "run_id": str(run.id), "watch": watch_rows or [w for w in (audit.watch or "").splitlines() if w.strip()], "clients": clients, "pages": pages, "answers": answers, **claims_input, **inputs, "crm_run_id": str(run.id), "idempotency_key": str(run.id), "callback": inputs.get("callback") or "Answer with {findings:[{title, detail, channel, severity, fingerprint?, asset_ref?}], summary, complete: true only if you checked everything you were sent, checked: [the pages or assets you did check]}"}
    if event:  # the event an Events hook started this run for: {id, name, date_start, date_end}
        query["event"] = event
    if audit.key == "answer_check":
        query["callback"] = "For each item in answers, open answer_url and check it is live and answers thread_url. Answer with {findings:[{card_id, answer_url, verified: true|false, reason}], summary}. Never say verified: true without opening the link."
    if audit.key == "listing_check":  # the weekly directory check is told which listings to open
        from gtm.modules.directories import check as listing_check

        query["listings"] = await listing_check.studio_listings(session)
        await session.commit()
    try:
        await studio_client().run_agent(access, agent_id=audit.agent_id or "", query=json.dumps({k: v for k, v in query.items() if v or (k in audits_preflight.ALWAYS_SENT and audit.key in audits_preflight.WORDED)}, default=str), metadata={"crm_run_id": str(run.id), "job": "marketing_audit", "entity_type": "", "entity_id": ""})
    except StudioError as problem:
        run.status, run.ended_at, run.error = "failed", utc_now_naive(), str(problem)
    await session.commit()
    return run


def _part_of(part: int, calls: list[list[dict]]) -> dict[str, Any]:
    """Which call of the run this is: ``{part, of, scope (the page addresses of THIS call), next (the pages of the calls still to send)}``; empty for an audit that is sent in one call."""
    if not calls:
        return {}
    return {"part": part, "of": part - 1 + len(calls), "scope": [p["url"] for p in calls[0]], "next": calls[1:]}


async def _send(session: AsyncSession, audit: AuditRecord, run: AuditRunRecord, access: Any, query: dict[str, Any]) -> None:
    try:
        await studio_client().run_agent(access, agent_id=audit.agent_id or "", query=json.dumps(query, default=str), metadata={"crm_run_id": str(run.id), "job": "marketing_audit", "entity_type": "", "entity_id": ""})
    except StudioError as problem:
        run.status, run.ended_at, run.error = "failed", utc_now_naive(), str(problem)
    await session.commit()


async def start_next(session: AsyncSession, audit: AuditRecord, previous: AuditRunRecord) -> AuditRunRecord | None:
    """The next call of a run whose last call was answered: the agent audits 5 pages a call, so a run of 10 pages is two calls one after another. A new run row per call (its own crm_run_id), linked by ``part`` / ``of``;
    nothing is sent when the audit switches have been turned off meanwhile or there is no call left."""
    out = previous.output if isinstance(previous.output, dict) else {}
    left = out.get("next") or []
    if not left or audits_preflight.blocked_words(audit, blocked(audit, await enabled(session))):
        return None
    try:
        access = dataclasses.replace(await connection.agent_access(session), callback_url=_callback_url())
    except StudioError:
        return None
    gate = await audits_preflight.gate(session, audit)
    if gate.refusal:
        return None
    run = AuditRunRecord(audit_id=audit.id, status="running", started_by_id=previous.started_by_id, started_at=utc_now_naive())
    session.add(run)
    await session.flush()
    calls = left
    sent = audits_preflight.sent_of(audits_site_query.data_of(gate.inputs, calls[0]))
    run.output = {"sent": sent, "warnings": out.get("warnings") or [], **_part_of(int(out.get("part") or 1) + 1, calls)}
    run.output["of"] = int(out.get("of") or 1)
    await session.commit()
    await _send(session, audit, run, access, audits_site_query.request(run.id, gate.inputs, calls[0]))
    return run


async def run_now(session: AsyncSession, key: str, by: uuid.UUID) -> AuditRunRecord:
    """Run now: start one audit by its key. A refusal is a Conflict (HTTP 409) with the exact words, never an exception text from inside; nothing is sent unless the audit switch, the audit's own switch and its inputs allow."""
    from gtm.platform.errors import Conflict, NotFound

    audit = await session.scalar(select(AuditRecord).where(AuditRecord.key == key))
    if audit is None:
        raise NotFound("That audit isn't in the plan.")
    try:
        return await start(session, audit, by)
    except Unprocessable as why:
        raise Conflict(why.detail or "Audit not run.") from None


async def run_all(session: AsyncSession, by: uuid.UUID) -> list[dict[str, Any]]:
    """Start every audit that can run; the others are listed with the reason they were skipped."""
    out = []
    keys = list(await session.scalars(select(AuditRecord.key).order_by(AuditRecord.sort_order, AuditRecord.name)))
    for key in keys:
        audit = await session.scalar(select(AuditRecord).where(AuditRecord.key == key))
        try:
            run = await start(session, audit, by)
            out.append({"key": key, "started": True, "status": run.status, "reason": run.error})
        except Unprocessable as why:
            await session.rollback()
            out.append({"key": key, "started": False, "status": None, "reason": why.detail or "Skipped"})
    return out
