"""What a Studio audit agent posts back. No user signs in: Studio proves itself with the service token, like every other Studio result.

The answer is the agent's JSON ``{findings, summary}``. A replay of the same answer changes nothing; a late answer to a run already timed out is still taken in.
"""
from __future__ import annotations

import importlib
import json
import logging
import re
import uuid
from typing import Any

from fastapi import APIRouter, Body, Header, HTTPException, status
from sqlalchemy import select

from gtm.modules.marketing_abm import proposals
from gtm.modules.directories import check as listing_check
from gtm.modules.marketing_plan import audits_preflight, audits_site_query, findings
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord
from gtm.modules.sourcing import connection
from gtm.modules.sourcing.answers import answer_in
from gtm.modules.sourcing.ingest import parse_output
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
router = APIRouter()
_FAILED = frozenset({"failed", "failure", "error", "errored", "cancelled"})
_OWN_ANSWER = ("tier1_propose", "listing_check", "answer_check")  # these read their own answer shape (proposals, listings, links), not findings + complete


def salvage(text: Any) -> list[dict[str, Any]]:
    """The findings that arrived whole in an answer that was cut off: from the ``"findings": [`` of a JSON text, every complete object up to the cut. Nothing is invented; [] when there is none."""
    if not isinstance(text, str):
        return []
    match = re.search(r'"findings"\s*:\s*\[', text)
    if match is None:
        return []
    decoder, at, found = json.JSONDecoder(), match.end(), []
    while True:
        while at < len(text) and text[at] in " \t\r\n,":
            at += 1
        try:
            item, at = decoder.raw_decode(text, at)
        except ValueError:
            break
        if not isinstance(item, dict):
            break
        found.append(item)
    return [f for f in found if f.get("title")]


def needs_input(key: str, out: dict[str, Any]) -> str | None:
    """The agent's reason when it could not do the audit, else None. Its own status error, or an answer with nothing checked, nothing found and not complete, is a run that never looked: never "0 found"."""
    if key in _OWN_ANSWER:
        return None
    said = str(out.get("status") or "").strip().lower()
    reason = str(out.get("reason") or out.get("error") or out.get("summary") or out.get("message") or "").strip()
    if said in _FAILED:
        return reason or "The agent said it could not run."
    if out.get("complete") is not True and not out.get("checked") and not out.get("findings"):
        return reason or "The agent checked nothing and did not say it was complete."
    return None


def _normalised(key: str, out: dict[str, Any]) -> dict[str, Any]:
    """The AI answers monitor's own reader (hand B: audits_in_ai_answers.normalise_output) gives each gap its fingerprint (prompt + engine) before findings.apply; any other audit, or a build without that module, is unchanged."""
    if key != "ai_answers":
        return out
    try:
        module = importlib.import_module("gtm.modules.marketing_plan.audits_in_ai_answers")
    except ImportError:
        return out
    reader = getattr(module, "normalise_output", None)
    return reader(out) if callable(reader) else out


def _run_id(body: dict[str, Any]) -> uuid.UUID | None:
    request_metadata = body.get("requestMetadata") if isinstance(body.get("requestMetadata"), dict) else {}
    metadata = request_metadata.get("metadata") if isinstance(request_metadata.get("metadata"), dict) else body.get("metadata") if isinstance(body.get("metadata"), dict) else {}
    try:
        return uuid.UUID(str(body.get("crm_run_id") or metadata.get("crm_run_id") or ""))
    except ValueError:
        return None


@router.post("/audits/callback", include_in_schema=False)
async def audit_callback(session: DbSession, body: dict[str, Any] = Body(...), authorization: str | None = Header(default=None)) -> dict[str, Any]:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not await connection.token_ok(session, token):
        logger.warning("Audit result refused: not the current service token")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "A service token is required.")
    run_id = _run_id(body)
    run = await session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == run_id).with_for_update()) if run_id else None
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No audit run with that crm_run_id.")
    if run.status == "succeeded":
        return {"ok": True, "ignored": True}  # a repeat: what is kept stays
    audit = await session.get(AuditRecord, run.audit_id)
    said = str(body.get("status") or "").strip().lower()
    out = parse_output(answer_in(body))
    if audit is not None and audit.key in audits_preflight.WORDED and isinstance(out, dict):
        out = audits_site_query.normalise(out)  # the agent's own reply shape or the CRM's: both become the CRM's
    if audit is not None and audit.key == "ai_answers" and isinstance(out, dict) and isinstance(out.get("results"), list):
        from gtm.modules.marketing_plan import audits_ai_chain

        out, folded = await audits_ai_chain.fold(session, out, run.output if isinstance(run.output, dict) else {})  # the monitor's results[]: kept per call, the findings derived once after the last call
        if folded is not None:
            run.output = {**(run.output if isinstance(run.output, dict) else {}), "folded": folded}
    now = utc_now_naive()
    carried = {k: v for k, v in (run.output if isinstance(run.output, dict) else {}).items() if k in ("sent", "warnings", "part", "of", "scope", "next", "folded")}  # what the run was sent stays beside the answer
    if said in _FAILED or body.get("error"):
        run.status, run.ended_at, run.error, run.output = "failed", now, str(body.get("error") or "Studio marked the run failed.")[:500], {**body, **carried}
    elif out is None and (kept := salvage(answer_in(body))):  # a JSON answer cut off mid-way: the findings that arrived whole are kept, nothing is closed
        try:
            async with session.begin_nested():
                await findings.apply(session, audit, run, audits_site_query.normalise({"findings": kept}) if audit.key in audits_preflight.WORDED else {"findings": kept}, complete=False, checked=set())  # a cut-off native answer: finding_key / evidence / suggested_fix are mapped like a whole one
        except Exception:  # noqa: BLE001  the answer must never be lost to a bug in taking it in
            logger.exception("The cut-off answer for run %s could not be taken in", run.id)
            run.status, run.ended_at, run.error, run.output = "failed", now, "The CRM could not take the cut-off answer in. It is kept on the run.", body
        else:
            run.status, run.ended_at, run.error, run.output = "succeeded", now, None, {**body, **carried}
            scope = (carried.get("scope") or []) if isinstance(carried, dict) else []
            seen = {r for r in (findings.norm_ref(f.get("asset_ref") or f.get("url")) for f in kept) if r}
            missed = [u for u in scope if findings.norm_ref(u) not in seen]  # pages of this call no kept finding mentions: not confirmed as checked
            run.summary = f"Partial: the answer was cut off ({len(kept)} findings kept); re-run with fewer pages." + (f" Pages not confirmed as checked: {', '.join(missed)}." if missed else "")
    elif out is None:  # not one findings object: say what the agent said (no finding is guessed from prose); the whole body stays on the run
        words = answer_in(body)
        said_text = " ".join((words if isinstance(words, str) else json.dumps(words, default=str) if words not in (None, "") else "").split())[:300]
        run.status, run.ended_at, run.output = "failed", now, body
        run.error = f"Needs input: the agent did not answer in the findings format. It said: {said_text}" if said_text else "Needs input: the agent did not answer in the findings format. It sent no answer text."
    elif (out := _normalised(audit.key, out)) is not None and (missing := needs_input(audit.key, out)) is not None:
        run.status, run.ended_at, run.error, run.output = "failed", now, f"Needs input: {missing}"[:500], {**out, **carried}  # the answer stays on the run; no finding is filed or closed
    else:
        try:
            async with session.begin_nested():
                if audit.key == proposals.KEY:  # Propose Tier 1 changes: suggestions for John to decide, not findings
                    run.new_found, run.found = (await proposals.take_in(session, run.id, out))[0], len(out.get("proposals") or out.get("findings") or [])
                elif out.get("chunk_only"):  # one call of the AI answers monitor's chain: its results are kept on the run, nothing is derived or closed until the last call
                    pass
                elif audit.key == listing_check.KEY:  # the weekly directory check: it marks listings Posted, it does not file findings
                    await listing_check.take_in(session, audit, run, out)
                else:
                    seen_pages = {r for r in (findings.norm_ref(x) for x in (out.get("checked") or [])) if r}
                    if audit.key in audits_preflight.WORDED:  # a call covers a few of the site's pages: "complete" means every page of THIS call was checked, so only findings about those pages can be closed; a cut-off or partial answer closes NOTHING (its checked list is not trusted)
                        seen_pages = set() if out.get("complete") is not True else seen_pages
                        seen_pages |= {r for r in (findings.norm_ref(x) for x in (carried.get("scope") or [])) if r} if out.get("complete") is True else set()
                        await findings.apply(session, audit, run, out, complete=False, checked=seen_pages)
                    else:
                        await findings.apply(session, audit, run, out, complete=out.get("complete") is True, checked=seen_pages)  # nothing is closed unless the agent says it checked everything (or names what it checked)
        except Exception as problem:  # noqa: BLE001  the answer must never be lost to a bug in taking it in
            logger.exception("Audit result for run %s could not be taken in", run.id)
            run.status, run.ended_at, run.error, run.output = "failed", now, f"The CRM could not take the answer in ({type(problem).__name__}). It is kept on the run.", body
        else:
            run.status, run.ended_at, run.error, run.output = "succeeded", now, None, {**out, **carried}
            if audit.key == "ai_answers":  # A4-2: per-engine numbers beside the findings, when the agent sends them (additive, ignored when absent)
                from gtm.modules.marketing_plan import aeo_metrics

                try:
                    async with session.begin_nested():
                        await aeo_metrics.take_in(session, out, now)
                except Exception:  # noqa: BLE001  the findings are already in: a bad numbers block never loses the answer
                    logger.exception("AI answers numbers for run %s could not be taken in", run.id)
            run.summary = str(out.get("summary") or "")[:1000] or None
    if run.status == "failed" and audit is not None and audit.key == "ai_answers":
        from gtm.modules.marketing_plan import audits_ai_chain

        run.error = audits_ai_chain.failed_words(run.error, carried)  # which call of the chain failed, in plain words
    if run.status == "failed" and audit is not None and audit.key == "answer_check":
        from gtm.modules.community_watch import answer_check

        await answer_check.release(session, run.id, run.error)  # its cards go back to Not checked, to be tried again
    await session.commit()
    if audit is not None and audit.key == "ai_answers" and run.status == "succeeded" and carried.get("next"):
        from gtm.modules.marketing_plan import audits_ai_chain

        await audits_ai_chain.start_next(session, audit, run)  # the monitor takes 2 items a call: the next call goes out after this one was answered
    if audit is not None and audit.key in audits_preflight.WORDED and run.status == "succeeded" and carried.get("next"):
        from gtm.modules.marketing_plan import audits_run

        await audits_run.start_next(session, audit, run)  # the agent audits 5 pages a call: the next call of this run goes out after this one was answered
    if audit is not None and audit.key == "answer_check":
        from gtm.modules.community_watch import answer_check

        await answer_check.follow_up(session, audit)  # cards marked while this run was in flight
    return {"ok": True}
