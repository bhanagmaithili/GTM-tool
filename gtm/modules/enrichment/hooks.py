"""After a Studio prospecting run: fill what MoltSets left blank from Apollo, then what both left blank from Crustdata (the third step, its own switch), and the re-enrich buttons' share of the same order.

``after_run`` only notes who needs it on the run, so the Studio callback stays quick; ``process_pending`` (a sourcing tick step) does the Apollo calls a few at a time.
A run MoltSets failed on also tells the run-problem rules once a day, so admins see that Apollo took over.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.enrichment import alerts, crustdata_fill, prospeo_fill, providers, spend
from gtm.modules.enrichment.models import ProviderCallRecord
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
    listed = [uuid.UUID(str(item)) for item in (request.get("wanted") or {})]
    if listed:
        # A run made from a list: its people are the list, whatever Studio was or wasn't asked for (a phone-only person may have nothing for Studio to look up).
        people = (await session.scalars(select(ProspectRecord).where(ProspectRecord.id.in_(listed), ProspectRecord.do_not_contact.is_(False), ProspectRecord.prospect_status != "rejected"))).all()
        today = (run.ended_at or run.queued_at).date()
        return [person for person in people if not payload.is_suppressed(person, today)]
    companies = [str(item["company_id"]) for item in request.get("accounts", []) if item.get("company_id")] or ([str(request["company_id"])] if request.get("company_id") else [])
    if not companies:
        return []
    only = set(request.get("only_contacts") or [])
    # Only the people the run was about: those it was asked to look up, and those it reported on (it stamps them with its id). Not everyone else at the account.
    asked = [uuid.UUID(str(item)) for item in (run.counts or {}).get("asked_contacts") or []]
    rows = (await session.scalars(select(ProspectRecord).where(
        ProspectRecord.company_id.in_([uuid.UUID(company) for company in companies]), ProspectRecord.do_not_contact.is_(False), ProspectRecord.prospect_status != "rejected",
        or_(ProspectRecord.prospect_run_id == run.id, ProspectRecord.id.in_(asked)),
    ))).all()  # fmt: skip
    today = (run.ended_at or run.queued_at).date()
    return [person for person in rows if (not only or str(person.id) in only) and not payload.is_suppressed(person, today)]


async def _tell(session: AsyncSession, run: StudioRunRecord | None, slot: str, kind: str, problem: str, also_tell: list[str], now: datetime) -> None:
    """Once a day per job and kind, whatever the rule's own dedupe window is."""
    key = f"provider:{kind}:{now.date()}:{slot}"
    if await session.scalar(select(NotificationSendRecord.id).where(NotificationSendRecord.dedupe_key == key).limit(1)) is None:
        await notification_events.provider_problem(session, slot, problem, run.id if run else None, key, also_tell, now)


async def _close_click(session: AsyncSession, run: StudioRunRecord) -> None:
    """The rep's Re-enrich click that queued this Contact Fixer run stops saying it is looking."""
    from datetime import timezone

    from gtm.modules.prospecting.models import EnrichmentRun

    ref = (run.request or {}).get("enrichment_run")
    found = await session.get(EnrichmentRun, uuid.UUID(str(ref))) if ref else None
    if found is not None and found.status == "running":
        found.status, found.finished_at = "succeeded", datetime.now(timezone.utc)


async def after_run(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    """Note the people this run left without an email, LinkedIn or phone, if Apollo may fill them. Once per run.

    A phone is Apollo's to fill for Director and above, or for the person a rep clicked Re-enrich on; email and LinkedIn for anyone the run was asked about.
    """
    from gtm.modules.meetings.levels import seniority

    if run.job_slot not in SLOTS or (run.request or {}).get("mode") == VERIFY_EMAIL or (run.counts or {}).get(KEY) is not None or run.is_test:
        return
    settings = await providers.load_settings(session)
    clicked = (run.request or {}).get("origin") == "click"
    if not (settings.apollo_fill_on or settings.crustdata_fill_on or settings.prospeo_fill_on) and not clicked:
        # An admin has Apollo's and Crustdata's fill off: nothing is noted, so turning it on later doesn't dig up this run. A rep's own Re-enrich click still gets its fill.
        run.counts = {**(run.counts or {}), KEY: {"state": "off", "people": {}, "done": 0, "found": 0, "after_failure": False}}
        await _close_click(session, run)
        return
    wanted: dict[str, list[str]] = {}
    listed = (run.request or {}).get("wanted") or {}
    phone_listed = set((run.request or {}).get("phone_listed") or [])
    for person in await _people_for(session, run):
        if listed and str(person.id) not in listed:
            continue
        fields = {field for field in providers.blank_fields(person, phone=clicked or bool(seniority(person.title)) or str(person.id) in phone_listed or bool((run.request or {}).get("no_holds"))) if providers.apollo_may_fill(settings.order, field) or settings.crustdata_fill_on or settings.prospeo_fill_on}
        if listed:
            # A run for a list of people names what each needs: Apollo fills only that, for only them.
            fields &= set(listed.get(str(person.id), []))
        if fields:
            wanted[str(person.id)] = sorted(fields)
    failed = run.status in FAILED or bool(run.error)
    blocked = await providers.note_moltsets_error(session, run.error, now) if failed else []
    run.counts = {**(run.counts or {}), KEY: {"state": "pending" if wanted else "none_needed", "people": wanted, "done": 0, "found": 0, "after_failure": failed}}
    if not wanted:
        await _close_click(session, run)
        return
    unavailable = list((run.counts or {}).get("moltsets_unavailable") or [])
    if failed:
        await _tell(session, run, run.job_slot, "failed", f"MoltSets returned nothing (the run failed{': ' + ', '.join(blocked) + ' now off for a while' if blocked else ''}): Apollo is filling {len(wanted)} {'person' if len(wanted) == 1 else 'people'} instead", settings.alert_emails, now)
    elif unavailable:
        await _tell(session, run, run.job_slot, "unavailable", f"MoltSets can't serve {', '.join(unavailable)} right now (tokens at the floor or the hourly limit reached): Apollo is filling {len(wanted)} {'person' if len(wanted) == 1 else 'people'} instead", settings.alert_emails, now)


async def process_pending(session: AsyncSession, now: datetime) -> int:
    """Ask Apollo for the next few people of the runs that are waiting. Returns how many it looked at."""
    await spend.check(session, now)
    await alerts.check(session, now)
    settings = await providers.load_settings(session)
    waiting = select(StudioRunRecord).where(StudioRunRecord.counts["apollo_fallback"]["state"].astext == "pending").order_by(StudioRunRecord.ended_at).with_for_update(skip_locked=True)
    active = settings.apollo_fill_on or settings.crustdata_fill_on or settings.prospeo_fill_on
    runs = (await session.scalars(waiting.limit(5 if active else 1000))).all()
    looked = 0
    if not active:
        # Off: what is waiting is dropped, not held (a rep's click excepted), so turning the fill on later starts fresh instead of draining an old backlog.
        for run in [item for item in runs if (item.request or {}).get("origin") != "click"]:
            run.counts = {**(run.counts or {}), KEY: {**((run.counts or {}).get(KEY) or {}), "state": "cancelled", "people": {}}}
            await _close_click(session, run)
        await session.commit()
        runs = [item for item in runs if (item.request or {}).get("origin") == "click"]
    for run in runs:
        state: dict[str, Any] = dict((run.counts or {}).get(KEY) or {})
        people: dict[str, list[str]] = dict(state.get("people") or {})
        for person_id in list(people)[: max(0, PER_TICK - looked)]:
            wanted = set(people.pop(person_id))
            click = (run.request or {}).get("origin") == "click"
            fields = {field for field in wanted if providers.apollo_may_fill(settings.order, field)} if (settings.apollo_fill_on or click) else set()
            why, forced = "MoltSets left it blank" if not state.get("after_failure") else "MoltSets failed on the run", bool((run.request or {}).get("no_holds"))
            changed = await providers.apollo_fill(session, uuid.UUID(person_id), fields, now, run_id=run.id, reason=why, force=forced) if fields else []
            crustdata_asked = settings.crustdata_fill_on and bool(left := await crustdata_fill.still_blank(session, uuid.UUID(person_id), wanted))
            if crustdata_asked:
                # The third step: what MoltSets and Apollo (or an Apollo that is off) left blank.
                changed = [*changed, *await crustdata_fill.crustdata_fill(session, uuid.UUID(person_id), left, now, run_id=run.id, reason=why, force=forced)]
            prospeo_asked = settings.prospeo_fill_on and bool(left := await prospeo_fill.still_blank(session, uuid.UUID(person_id), wanted & {"phone"}))  # only a mobile is asked of Prospeo
            if prospeo_asked:
                # The fourth step: what MoltSets, Apollo and Crustdata all left blank.
                changed = [*changed, *await prospeo_fill.prospeo_fill(session, uuid.UUID(person_id), left, now, run_id=run.id, reason=why, force=forced)]
            if not (fields or crustdata_asked or prospeo_asked):
                continue
            ref = (run.request or {}).get("enrichment_run")
            held = await providers.pending_reveal(session, uuid.UUID(person_id)) if ref and "phone" in fields else None
            if held is not None:
                held.enrichment_run_id, state["holding"] = uuid.UUID(str(ref)), True
            state["done"], state["found"] = int(state.get("done") or 0) + 1, int(state.get("found") or 0) + len(changed)
            looked += 1
        state["people"], state["state"] = people, "pending" if people else "done"
        if not people and not state.get("holding"):
            await _close_click(session, run)
        failures = int((await session.scalar(select(func.count()).select_from(ProviderCallRecord).where(ProviderCallRecord.run_id == run.id, ProviderCallRecord.provider == "apollo", ProviderCallRecord.outcome.in_(("error", "out_of_credits"))))) or 0)
        if failures:
            await _tell(session, run, run.job_slot, "apollo", f"Apollo returned errors on {failures} lookups for this run, so those people kept what they had", (await providers.load_settings(session)).alert_emails, now)
        run.counts = {**(run.counts or {}), KEY: state}
        await session.commit()
        if looked >= PER_TICK:
            break
    return looked
