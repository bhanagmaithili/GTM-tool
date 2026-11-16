"""The ``events.pass_suggestions`` Studio job (agent, seeded OFF): who might get a pass. The answer is only stored; nobody is nominated from it by itself."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.events import accounts_match as match
from gtm.modules.events import passes
from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.events.passes_models import EventPassSuggestionRecord, EventPassRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import workspace

SLOT = "events.pass_suggestions"


def _event_id(run: Any) -> uuid.UUID:
    return uuid.UUID(str((run.request or {}).get("event_id")))


async def build(session: AsyncSession, run: Any, now: datetime) -> dict[str, Any]:
    event = await session.get(EventRecord, _event_id(run))
    if event is None:
        raise StudioError("That event was deleted before its suggestions started.")
    ids = [r.account_id for r in (await session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event.id, EventAccountRecord.review_state == "approved"))).all() if r.account_id]
    personas: dict[uuid.UUID, list[str]] = {}
    for company_id, persona in (await session.execute(select(ProspectRecord.company_id, ProspectRecord.persona).where(ProspectRecord.company_id.in_(ids)))).all() if ids else []:
        if persona:
            personas.setdefault(company_id, []).append(persona)
    history: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for company_id, year, role in (await session.execute(select(EventParticipationRecord.company_id, EventParticipationRecord.edition_year, EventParticipationRecord.role).where(EventParticipationRecord.company_id.in_(ids)))).all() if ids else []:
        history.setdefault(company_id, []).append({"edition_year": year, "role": role})
    states = await match.states_of(session, ids)
    accounts = [{"company_id": str(i), "persona": sorted(set(personas.get(i, []))), "history": history.get(i, []), "crm_group": states[i].group} for i in ids]
    taken = len((await session.scalars(select(EventPassRecord.id).where(EventPassRecord.event_id == event.id, EventPassRecord.state != "declined", EventPassRecord.sponsored.is_(False)))).all())
    data = {"event": {"id": str(event.id), "name": event.name}, "accounts": accounts, "passes_left": max(0, await passes.included_for(session, event.id) - taken)}
    return {"data": json.dumps(data), "event_id": str(event.id)}


async def finish(session: AsyncSession, run: Any, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    if output and run.ingested_at is None:
        found = [s for s in (output.get("suggestions") or []) if isinstance(s, dict)]
        event_id, ws = _event_id(run), workspace.current(session)
        if await session.get(EventRecord, event_id) is not None:
            row = await session.scalar(select(EventPassSuggestionRecord).where(EventPassSuggestionRecord.event_id == event_id, EventPassSuggestionRecord.workspace == ws))
            if row is None:
                row = EventPassSuggestionRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws)
                session.add(row)
            row.suggestions, row.run_id, row.scored_at = found, run.id, now
        run.ingested_at = now
        run.counts = {**(run.counts or {}), "suggestions": len(found), "partial": partial}
    run.status, run.ended_at, run.error = status, now, error
