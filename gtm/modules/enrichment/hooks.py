"""After a Studio prospecting run: fill what MoltSets left blank from Apollo, and the re-enrich buttons' share of the same order.

``after_run`` only notes who needs it on the run, so the Studio callback stays quick; ``process_pending`` (a sourcing tick step) does the Apollo calls a few at a time.
A run MoltSets failed on also tells the run-problem rules once a day, so admins see that Apollo took over.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.enrichment import providers
from gtm.modules.notifications import events as notification_events
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.prospect_runs import payload
from gtm.modules.prospect_runs.vocabulary import SLOTS, VERIFY_EMAIL
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioRunRecord

KEY = "apollo_fallback"
# People Apollo is asked about on each tick: a few a minute, never dropped, so a big batch finishes over a few minutes.
PER_TICK = 20
FAILED = ("failed", "failed_to_start", "no_result")


async def _people_for(session: AsyncSession, run: StudioRunRecord) -> list[ProspectRecord]:
    request = run.request or {}
    if request.get("mode") == "fix_contact" and request.get("contact_id"):
        found = await session.get(ProspectRecord, uuid.UUID(str(request["contact_id"])))
        return [found] if found is not None else []
    companies = [str(item["company_id"]) for item in request.get("accounts", []) if item.get("company_id")] or ([str(request["company_id"])] if request.get("company_id") else [])
    if not companies:
        return []
    only = set(request.get("only_contacts") or [])
    rows = (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_([uuid.UUID(company) for company in companies]), ProspectRecord.do_not_contact.is_(False), ProspectRecord.prospect_status != "rejected"))).all()
    today = (run.ended_at or run.queued_at).date()
    return [person for person in rows if (not only or str(person.id) in only) and not payload.is_suppressed(person, today)]


async def after_run(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    """Note the people this run left without an email or LinkedIn, if Apollo may fill them. Once per run."""
    if run.job_slot not in SLOTS or (run.request or {}).get("mode") == VERIFY_EMAIL or (run.counts or {}).get(KEY) is not None or run.is_test:
        return
    order = await providers.load_order(session)
    wanted: dict[str, list[str]] = {}
    for person in await _people_for(session, run):
        fields = {field for field in providers.blank_fields(person) if providers.apollo_may_fill(order, field)}
        if fields:
            wanted[str(person.id)] = sorted(fields)
    failed = run.status in FAILED or bool(run.error)
    run.counts = {**(run.counts or {}), KEY: {"state": "pending" if wanted else "none_needed", "people": wanted, "done": 0, "found": 0, "after_failure": failed}}
    key = f"provider-switch:{now.date()}:{run.job_slot}"
    if wanted and failed and await session.scalar(select(NotificationSendRecord.id).where(NotificationSendRecord.dedupe_key == key).limit(1)) is None:
        # Once a day per job, whatever the rule's own dedupe window is.
        await notification_events.provider_switched(session, run.job_slot, "returned nothing (the run failed)", len(wanted), run.id, key, now)


async def process_pending(session: AsyncSession, now: datetime) -> int:
    """Ask Apollo for the next few people of the runs that are waiting. Returns how many it looked at."""
    runs = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.counts["apollo_fallback"]["state"].astext == "pending").order_by(StudioRunRecord.ended_at).limit(5).with_for_update(skip_locked=True))).all()
    looked = 0
    for run in runs:
        state: dict[str, Any] = dict((run.counts or {}).get(KEY) or {})
        people: dict[str, list[str]] = dict(state.get("people") or {})
        for person_id in list(people)[: max(0, PER_TICK - looked)]:
            fields = set(people.pop(person_id))
            changed = await providers.apollo_fill(session, uuid.UUID(person_id), fields, now, run_id=run.id, reason="MoltSets left it blank" if not state.get("after_failure") else "MoltSets failed on the run")
            state["done"], state["found"] = int(state.get("done") or 0) + 1, int(state.get("found") or 0) + len(changed)
            looked += 1
        state["people"], state["state"] = people, "pending" if people else "done"
        run.counts = {**(run.counts or {}), KEY: state}
        await session.commit()
        if looked >= PER_TICK:
            break
    return looked
