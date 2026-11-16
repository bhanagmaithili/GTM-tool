"""The Advocacy Agent's reference pool slot (D41-2): a request goes to Studio as the slot ``marketing.advocacy.reference_pool`` (REFERENCE_POOL), behind an OFF switch and an off slot.

Studio gets the need and the usable pool as tags only (no customer names, no contacts). It answers with ranked pool ids and a reason each; whatever it answers is checked against the pool again
before it is shown, and a failure falls back to the plain ranking, so a request is never lost. Nothing here contacts a customer.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.advocacy import reference
from gtm.modules.advocacy.reference_models import ReferenceRequestRecord as Request
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings

SLOT = "marketing.advocacy.reference_pool"
RUN_TYPE = "reference_pool"
SWITCH_KEY = "reference_agent_on"  # beside the other agent switches in the Marketing settings map: no migration
LABEL = "the Advocacy Agent"


async def switch_on(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).event_sweeps or {}).get(SWITCH_KEY))


async def unavailable(session: AsyncSession) -> str | None:
    """Why the agent can't be asked now, in plain words; None when it can."""
    if not await switch_on(session):
        return "The Advocacy Agent is switched off."
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if slot is None or not slot.ready:
        return "The Studio slot for the Advocacy Agent isn't on yet."
    return None


async def queue(session: AsyncSession, request: Request, now: datetime) -> str | None:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if slot is None:
        return "The Studio slot for the Advocacy Agent isn't set up."
    studio = StudioRunRecord(
        id=uuid.uuid4(), job_slot=SLOT, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={}, skipped=[],
        request={"run_type": RUN_TYPE, "reference_request_id": str(request.id)},
    )  # fmt: skip
    session.add(studio)
    request.agent_run_id = studio.id
    return None


def _request_of(studio: StudioRunRecord) -> uuid.UUID | None:
    value = (studio.request or {}).get("reference_request_id")
    return uuid.UUID(str(value)) if value else None


async def build(session: AsyncSession, studio: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """What Studio gets: the need, and each usable customer as tags and counts under its pool id. Never a name, an email or a phone number."""
    found = _request_of(studio)
    request = await session.get(Request, found) if found else None
    if request is None or request.status != "asking_agent":
        raise StudioError("That reference request has gone, or was answered, since this was queued.")
    pool = await reference.usable_entries(session)
    return {
        "run_type": RUN_TYPE, "crm_request_id": str(request.id), "need": request.need, "industry": request.industry, "region": request.region, "use_case": request.use_case, "max_candidates": reference.TOP,
        "pool": [{"pool_id": str(e.id), "industry": e.industry, "region": e.region, "use_cases": list(e.use_cases or []), "times_used": e.times_used, "calls_given": e.calls_given,
                  "last_used_on": e.last_used_on.isoformat() if e.last_used_on else None} for e in pool],
        "nothing_is_sent": True,
    }  # fmt: skip


def candidates_in(output: Any) -> list[dict[str, Any]]:
    """The ranked candidates in what Studio answered; tolerant of plain text or a list."""
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            return []
    items = output.get("candidates") or output.get("references") or output.get("ranked") if isinstance(output, dict) else output
    found = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            found.append({"pool_id": item.get("pool_id") or item.get("id"), "score": item.get("score"), "why": item.get("why") or item.get("reason")})
    return found


async def finish(session: AsyncSession, studio: StudioRunRecord, *, status: str, output: Any, error: str | None, now: datetime, partial: bool = False) -> None:
    """Take in the answer once (the run is stamped). A failed, partial or empty answer leaves the plain ranking, with the reason shown."""
    studio.status, studio.ended_at, studio.error = status, now, error
    if studio.ingested_at is not None:
        return
    studio.ingested_at = now
    found = _request_of(studio)
    request = await session.get(Request, found) if found else None
    if request is None or request.status != "asking_agent":
        return
    proposed = await reference.keep_valid(session, candidates_in(output)) if status == "succeeded" and not partial else []
    if proposed:
        request.candidates, request.agent_message = proposed, f"Proposed by {LABEL}."
    else:
        request.candidates = await reference.rank_locally(session, request, now.date())
        said = error or ("the answer was only partial" if partial else "it gave no usable candidates")
        request.agent_message = f"{LABEL.capitalize()} couldn't help ({said}). Ranked here by matching industry, region and use case."
    request.status, request.updated_at = "proposed", now
    await reference.log(session, request, "proposed", None, f"{len(request.candidates)} candidate(s)", now)


async def note_failure(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    """A run that never started: the request gets the plain ranking at once instead of waiting for an answer that won't come."""
    found = _request_of(run)
    request = await session.get(Request, found) if found else None
    if request is None or request.status != "asking_agent":
        return
    request.candidates = await reference.rank_locally(session, request, now.date())
    request.agent_message = f"{LABEL.capitalize()} couldn't be reached ({run.error or 'the run did not start'}). Ranked here by matching industry, region and use case."
    request.status, request.updated_at = "proposed", now
    await reference.log(session, request, "proposed", None, f"{len(request.candidates)} candidate(s), ranked here", now)
