"""Re-enrich from a campaign's People tab (Rakesh, 12 Nov 2026): the people enrolled who have no phone or no LinkedIn address, looked up again by the
enricher that already exists (gtm.tools.enrich_listed_contacts: MoltSets in a Studio run first, then Apollo for what is still blank, with the
identity check, the phone rules, the token-floor guard and the hourly and Apollo limits). Nothing here asks a provider by itself.

Missing is blank (or a phone known to be wrong); a campaign counts the people still in it. Admins only. The confirm step is a dry run (``plan``)."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import excluded, gone
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.enrichment import providers
from gtm.modules.prospect_runs import queueing, re_enrich_claims as claims
from gtm.modules.prospect_runs.re_enrich_schemas import MissingData, ReEnrichPlan, ReEnrichStarted, ReEnrichStatus
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform import view_as, workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable

log = logging.getLogger(__name__)
BATCH = 25
NEEDS = {"phone": "phone", "linkedin": "linkedin_url"}
FRESH = timedelta(minutes=10)  # a job with no run yet (Apollo asked directly) still counts as running for this long
_p = ProspectRecord


def no_phone():
    return or_(_p.phone.is_(None), func.trim(_p.phone) == "", _p.phone_status == "invalid")


def no_linkedin():
    return or_(_p.linkedin_url.is_(None), func.trim(_p.linkedin_url) == "")


def lacking(which: str):
    """The SQL for one kind of missing, for the People list's filter."""
    return no_phone() if which == "phone" else no_linkedin()


def _in_play(sequence_id: uuid.UUID):
    return and_(EnrollmentRecord.sequence_id == sequence_id, EnrollmentRecord.status.in_(OPEN_ENROLLMENT), gone.not_gone(EnrollmentRecord.contact_id), _p.do_not_contact.is_not(True), _p.prospect_status != "rejected",
               or_(EnrollmentRecord.workspace != workspace.SALES, _p.company_id.not_in(select(AccountRecord.id).where(excluded.company_clause()))))  # an excluded company is not looked up again for Sales


async def _sequence(session: AsyncSession, sequence_id: uuid.UUID) -> str:
    """The campaign's workspace, which decides whose prospecting slot looks its people up."""
    found = await session.get(SequenceRecord, sequence_id)
    if found is None:
        raise NotFound("No such sequence.")
    return found.workspace


async def _slot(session: AsyncSession, of: str) -> Any:
    """A partner campaign is looked up by Partnerships' own prospecting slot, never Sales' (nothing here turns a slot on); Sales is unchanged."""
    if of == workspace.PARTNER:
        return await queueing.usable_slot(session, "new", "partner")
    return await queueing.usable_slot(session) if of == workspace.SALES else None  # a workspace with no prospecting agent (Marketing) never borrows Sales' 


async def counts(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID) -> MissingData:
    await _sequence(session, sequence_id)
    row = (await session.execute(
        select(func.count(func.distinct(_p.id)), func.count(func.distinct(_p.id)).filter(no_phone()), func.count(func.distinct(_p.id)).filter(no_linkedin()))
        .select_from(EnrollmentRecord).join(_p, _p.id == EnrollmentRecord.contact_id).where(_in_play(sequence_id))
    )).one()  # fmt: skip
    return MissingData(people=row[0], phone=row[1], linkedin=row[2], can_re_enrich=view_as.admin_at_keyboard(actor))


async def _missing_ids(session: AsyncSession, sequence_id: uuid.UUID, fields: list[str]) -> list[uuid.UUID]:
    wanted = or_(*[lacking(name) for name in fields])
    rows = await session.scalars(select(_p.id).join(EnrollmentRecord, EnrollmentRecord.contact_id == _p.id).where(_in_play(sequence_id), wanted).distinct())
    return list(rows.all())


def _admin(actor: Actor) -> None:
    """An admin, or an admin viewing as a rep. It changes no campaign, and it is booked to the admin (Rakesh, 14 Nov)."""
    view_as.admin_only(actor, view_as.RE_ENRICH_ADMINS)


async def _planned(session: AsyncSession, sequence_id: uuid.UUID, fields: list[str], now: datetime) -> list[Any]:
    from gtm.tools import enrich_listed_contacts as tool
    from gtm.tools.enrich_list_files import Entry

    ids = await _missing_ids(session, sequence_id, fields)
    needs = [NEEDS[name] for name in fields]
    return await tool.plan(session, [Entry(contact_id=one, needs=list(needs)) for one in ids], now, phone_budget=await tool.phone_budget(session, now), no_holds=True)


async def _split(session: AsyncSession, rows: list[Any], fields: list[str], try_again: bool, now: datetime) -> tuple[list[Any], dict[uuid.UUID, claims.Standing]]:
    """Of the people the enricher would ask, only those someone is on right now are left out (nobody is asked twice at once). An admin's click holds nobody back for a recent
    or not-found answer (R22, 14 Nov); ``try_again`` is kept for older clients and changes nothing."""
    asked = [row for row in rows if row.verdict == "asked"]
    held = await claims.standing(session, [row.entry.contact_id for row in asked], fields, now)
    left_out = {one: why for one, why in held.items() if why.kind == claims.RUNNING}
    return [row for row in asked if row.entry.contact_id not in left_out], left_out


async def plan(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, fields: list[str], now: datetime, try_again: bool = False) -> ReEnrichPlan:
    _admin(actor)
    of = await _sequence(session, sequence_id)
    rows = await _planned(session, sequence_id, fields, now)
    asked, left_out = await _split(session, rows, fields, try_again, now)
    names = {row.entry.contact_id: row.name for row in rows}
    latest = await claims.last(session, sequence_id)
    why: dict[str, int] = {}
    for row in rows:
        if row.verdict != "asked":
            why[row.verdict.replace("not asked: ", "")] = why.get(row.verdict.replace("not asked: ", ""), 0) + 1
    for kind, words in ((claims.RUNNING, "being looked up now by someone"),):
        n = sum(1 for one in left_out.values() if one.kind == kind)
        if n:
            why[words] = n
    settings = await providers.load_settings(session)
    slot = await _slot(session, of)
    below = sum(1 for row in rows if "phone" in fields and row.note.startswith("phone needed by the step, but below Director"))
    return ReEnrichPlan(
        people=len(rows), asked=len(asked), not_asked=len(rows) - len(asked), not_asked_why=why,
        running=sum(1 for one in left_out.values() if one.kind == claims.RUNNING), recent=sum(1 for one in left_out.values() if one.kind == "recent"), not_found=sum(1 for one in left_out.values() if one.kind == "not_found"),
        skipped=[f"{names.get(one, 'Someone')}: {why_.words()}" for one, why_ in list(left_out.items())[:8]], last_by=latest.claimed_by_name if latest else None, last_at=latest.claimed_at.isoformat() if latest else None,
        phones=sum(1 for row in asked if "phone" in row.wanted), linkedins=sum(1 for row in asked if "linkedin_url" in row.wanted), emails=sum(1 for row in asked if "email" in row.wanted),
        apollo_credits_worst_case=sum(row.credits for row in asked), batches=-(-len(asked) // BATCH), apollo_on=settings.apollo_fill_on, studio_ready=slot is not None,
        note=f"Phones are only asked for Director and above: {below} below Director are left out of the phone lookup." if below else None,
    )  # fmt: skip


async def start(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, fields: list[str], now: datetime, background: Any, try_again: bool = False) -> ReEnrichStarted:
    _admin(actor)
    of = await _sequence(session, sequence_id)
    settings = await providers.load_settings(session)
    if not settings.apollo_fill_on:
        raise Unprocessable("Apollo is switched off (Settings, Contact data providers), so a re-enrich can't fill from it. Turn it on first.")
    if await _slot(session, of) is None:
        raise Unprocessable("The prospecting workflow isn't ready right now, so nothing can be looked up.")
    rows, _left = await _split(session, await _planned(session, sequence_id, fields, now), fields, try_again, now)
    if not rows:
        raise Unprocessable("Nobody here can be looked up for that right now: everyone who could be is already being looked up by someone.")
    job = uuid.uuid4().hex
    by_id, by_name, by_email = await view_as.real_person(session, actor)
    # The claim is per person: only those this press wins are asked, so two admins at once never ask the same person twice.
    from gtm.modules.prospect_runs import missing_notice

    won = set(await claims.claim(session, [row.entry.contact_id for row in rows], job_id=job, sequence_id=sequence_id, by_id=by_id, by_name=by_name, fields=fields, forced=True, now=now))
    await missing_notice.resolve(session, sequence_id, now)  # an admin is on it: the notices for this campaign close
    await view_as.note_lookup(session, actor, "re_enrich", "Started a campaign re-enrich", target_type="sequence", target_id=sequence_id)
    await session.commit()
    rows = [row for row in rows if row.entry.contact_id in won]
    if not rows:
        raise Unprocessable("Someone else just started looking them up, so there is nothing left for you to ask.")
    batches = -(-len(rows) // BATCH)
    present = await counts(session, actor, sequence_id)
    tag = {"sequence_id": str(sequence_id), "job_id": job, "job_batches": batches, "job_people": len(rows), "job_started_at": now.isoformat(), "job_by": by_name, "job_fields": list(fields), "job_phone_missing": present.phone, "job_linkedin_missing": present.linkedin, "no_holds": True, "workspace": of}
    background.add_task(_run, [row.entry for row in rows], tag, by_email, sum(row.credits for row in rows))
    return ReEnrichStarted(job_id=job, asked=len(rows), batches=batches)


async def _run(entries: list[Any], tag: dict[str, Any], by: str, worst: int) -> None:
    """The existing enricher, over these people. Its stop reasons and limits apply; it ends quietly with a note in the log."""
    from gtm.tools import enrich_listed_contacts as tool

    try:
        code = await tool.apply_entries(entries, f"campaign {tag['sequence_id']}", size=BATCH, ceiling=max(worst, 1), started_by=by, journal=None, tag=tag)
        log.info("campaign re-enrich %s ended with %s", tag["job_id"], code)
    except SystemExit as stop:  # the tool's own refusals (a switch off, no slot)
        log.warning("campaign re-enrich %s did not run: %s", tag["job_id"], stop)
    except Exception:
        log.exception("campaign re-enrich %s failed", tag["job_id"])
    finally:  # however it ended, the people it claimed are released and what was found is remembered
        from gtm.platform.db import get_session_factory
        from gtm.platform.types import utc_now_naive

        async with get_session_factory()() as session:
            await claims.finish(session, tag["job_id"], utc_now_naive())
            from gtm.modules.prospect_runs import missing_notice

            if not any((await missing_notice.missing(session, uuid.UUID(tag["sequence_id"]))).values()):
                await missing_notice.resolve(session, uuid.UUID(tag["sequence_id"]), utc_now_naive())
                await session.commit()


async def status(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, now: datetime) -> ReEnrichStatus:
    await _sequence(session, sequence_id)
    runs = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["sequence_id"].astext == str(sequence_id)).order_by(StudioRunRecord.queued_at.desc()).limit(200))).all()
    missing = await _missing_ids(session, sequence_id, ["phone", "linkedin"])
    tried = sum(1 for one in (await claims.standing(session, missing, ["phone", "linkedin"], now)).values() if one.kind == "not_found")
    if not runs:
        return ReEnrichStatus(tried_not_found=tried)
    latest = runs[0].request.get("job_id")
    mine = [run for run in runs if run.request.get("job_id") == latest]
    first = mine[-1].request
    started = datetime.fromisoformat(first["job_started_at"])
    active = any(run.status in ACTIVE_RUN_STATES for run in mine)
    batches = int(first.get("job_batches") or len(mine))
    done = sum(1 for run in mine if run.status not in ACTIVE_RUN_STATES)
    now_counts = await counts(session, actor, sequence_id)
    running = active or (done < batches and now - max(run.queued_at for run in mine) < timedelta(hours=2)) or now - started < FRESH
    stopped = None if running or done >= batches else "It stopped before every batch ran (a limit or an error): the log says why."
    return ReEnrichStatus(
        job_id=latest, running=running, started_at=first["job_started_at"], started_by=first.get("job_by"), asked=int(first.get("job_people") or 0), batches=batches, batches_done=done,
        phone_found=max(0, int(first.get("job_phone_missing") or 0) - now_counts.phone) if "phone" in (first.get("job_fields") or []) else 0,
        linkedin_found=max(0, int(first.get("job_linkedin_missing") or 0) - now_counts.linkedin) if "linkedin" in (first.get("job_fields") or []) else 0,
        phone_missing=now_counts.phone, linkedin_missing=now_counts.linkedin, stopped=stopped, tried_not_found=tried,
    )  # fmt: skip
