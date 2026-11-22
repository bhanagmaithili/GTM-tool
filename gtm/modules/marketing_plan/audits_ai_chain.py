"""The AI answers monitor's calls, one after another (hand C wiring of hand B's ``audits_in_ai_answers``). The Marketing agent's monitor takes at most 2 items per call, so a bounded run (up to 6 items) is up to 3 calls.

* REQUEST: ``plan.query_of(n, run_id)`` exactly: ``crm_run_id`` and the monitor's own keys, NEVER a key named ``run_id`` (the agent then replies with a community card check, the wrong shape).
* CHAIN: one run row per call (its own crm_run_id), linked by ``part`` / ``of``; the next call goes out when the previous one was answered. The remaining calls' inputs are kept on the run (``next``), so a later call never re-reads BeaconTrack.
* FOLD: each answer's ``results`` are kept (``folded``) and handed to the next call's run; only after the LAST call the findings are derived ONCE (``derive_output``: the channel's competitor domains decide a gap). A call that fails is a failed run, with its part named, and the chain stops.
Nothing here sends on its own: ``audits_run.start`` and the callback call it, behind the audit switches.
"""
from __future__ import annotations

import dataclasses
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.marketing_plan import audits_preflight
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord
from gtm.platform.types import utc_now_naive

KEY = "ai_answers"


def part_output(sent: dict[str, Any], warnings: list, part: int, of: int, rest: list[dict[str, Any]], folded: list | None = None) -> dict[str, Any]:
    return {"sent": sent, "warnings": warnings, "part": part, "of": of, "next": rest, **({"folded": folded} if folded else {})}


def request(plan: Any, n: int, run_id: Any) -> dict[str, Any]:
    return plan.query_of(n, run_id)


def later_calls(plan: Any) -> list[dict[str, Any]]:
    """The inputs of calls 2.. (without a run id: each call's own id is put in when it is sent)."""
    return [plan.query_of(n) for n in range(1, len(plan.chunks))]


async def begin(session: AsyncSession, audit: AuditRecord, run: AuditRunRecord, access: Any, gate: Any) -> AuditRunRecord:
    """The first call of a run: its own record of what was sent, the later calls kept for after the answer."""
    from gtm.modules.marketing_plan import audits_run

    plan = gate.plan
    first = request(plan, 0, run.id)
    run.output = part_output(audits_preflight.sent_of(first), [audits_run.audits_words.refusal(w) for w in gate.warnings], 1, len(plan.chunks), later_calls(plan))
    await session.commit()
    await audits_run._send(session, audit, run, access, first)  # noqa: SLF001 - the one place a Studio call is made
    return run


async def start_next(session: AsyncSession, audit: AuditRecord, previous: AuditRunRecord) -> AuditRunRecord | None:
    """The next call after ``previous`` was answered (None when there is none, or the audit switches were turned off meanwhile)."""
    from gtm.modules.marketing_plan import audits_run
    from gtm.modules.sourcing import connection

    out = previous.output if isinstance(previous.output, dict) else {}
    left = out.get("next") or []
    if not left or audits_preflight.blocked_words(audit, audits_run.blocked(audit, await audits_run.enabled(session))):
        return None
    try:
        access = dataclasses.replace(await connection.agent_access(session), callback_url=audits_run._callback_url())  # noqa: SLF001
    except StudioError:
        return None
    run = AuditRunRecord(audit_id=audit.id, status="running", started_by_id=previous.started_by_id, started_at=utc_now_naive())
    session.add(run)
    await session.flush()
    query = {**left[0], "crm_run_id": str(run.id)}
    run.output = part_output(audits_preflight.sent_of(query), out.get("warnings") or [], int(out.get("part") or 1) + 1, int(out.get("of") or 1), left[1:], out.get("folded"))
    await session.commit()
    await audits_run._send(session, audit, run, access, query)  # noqa: SLF001
    return run


async def fold(session: AsyncSession, out: dict[str, Any], carried: dict[str, Any]) -> tuple[dict[str, Any], list | None]:
    """The answer of one call as the callback should treat it: ``(answer, folded)``.
    An answer with no ``results`` list (an error, or an older shape) is returned unchanged. Before the last call: every result so far is kept (``folded``) and the answer is marked ``chunk_only`` (nothing is derived or closed yet).
    After the last call: all results together go through ``derive_output`` once, and the CRM's findings answer comes back."""
    from gtm.modules.marketing_plan import audits_in_ai_answers

    results = out.get("results")
    if not isinstance(results, list):
        return out, None
    every = [*(carried.get("folded") or []), *results]
    part, of = int(carried.get("part") or 1), int(carried.get("of") or 1)
    if carried.get("next"):
        pairs = [f"{r.get('question_id')}|{r.get('engine')}" for r in results if isinstance(r, dict)]
        return {"status": "ok", "chunk_only": True, "findings": [], "checked": pairs, "complete": False, "summary": f"Part {part} of {of} read: {len(results)} answers checked. The findings come after the last part."}, every
    return await audits_in_ai_answers.derive_output(session, {**out, "results": every}), None


def failed_words(error: str | None, carried: dict[str, Any]) -> str | None:
    """A failed call of a chain says which part failed, in plain words (the chain stops there)."""
    of = int(carried.get("of") or 1)
    if of < 2 or not error:
        return error
    return f"Part {int(carried.get('part') or 1)} of {of} failed: {error}"[:500]
