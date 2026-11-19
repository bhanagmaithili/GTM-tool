"""
Celery task: the sourcing tick. Every minute, fire scheduled research runs, start queued ones and poll running ones.

The work lives in the rebuilt app (gtm.modules.sourcing.runs). Each run is claimed with SKIP LOCKED, so a tick that
overlaps the last one just skips what's taken, and a run's progress is in the database, not in this process.
"""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from uuid import UUID

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task
from sqlalchemy import text

logger = logging.getLogger(__name__)
# A spoken comment is a few sentences; anything this long was left recording by mistake.
MAX_VOICE_MINUTES = 30


@celery_app.task(name="app.tasks.sourcing.sourcing_tick", bind=True, soft_time_limit=300, time_limit=360)
def sourcing_tick(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.sourcing.runs import tick
    from gtm.modules.sourcing.tick_steps import Steps, TickStepsFailed

    async with task_session() as session:
        result = await tick(session)
        # The syncs go on one at a time too: a failing one doesn't hold back the others (sourcing/tick_steps.py).
        steps = Steps(session)
        result["assignments_synced"] = await steps.run("assignments", lambda: sync_assignments(session), 0)
        result["sdr_assignments_synced"] = await steps.run("SDR assignments", lambda: sync_sdr_assignments(session), 0)
        result["signal_assignments_synced"] = await steps.run("signal assignments", lambda: sync_signal_assignments(session), 0)
        result["pre_event_alerts"] = await steps.run("pre-event alerts", lambda: send_pre_event_alerts(session), 0)
        result["apollo_looked_up"] = await steps.run("Apollo fallback", lambda: _apollo_fallback(session), 0)
        result["sources_reopened"] = await steps.run("source state", lambda: _reopen_sources(session), 0)
        result["apollo_phones_expired"] = await steps.run("Apollo phone wait", lambda: _expire_phone_waits(session), 0)
        failed = [*result.get("failed_steps", []), *steps.failed]
        result["failed_steps"] = failed
        if failed:
            # Everything that could run has. Failing the task keeps a step that never works visible in its failures, not hidden by the rest.
            raise TickStepsFailed(failed)
        return result


async def sync_assignments(session) -> int:
    """Write the owner of each newly assigned account, with the same cascade to its prospects as any assignment, and tell the AE."""
    from app.models.company import Company
    from app.models.user import User
    from app.services.notifications import create_notification
    from gtm.modules.linkedin_watch import signals_run
    from gtm.modules.outreach import campaign as outreach_campaign
    from gtm.modules.sourcing.backlog import pending_assignments
    from gtm.platform.types import utc_now_naive

    done = 0
    for row in await pending_assignments(session):
        company = await session.get(Company, row.company_id)
        ae = await session.get(User, row.assigned_ae_id)
        if company is None or ae is None:
            logger.warning("sourcing: assignment %s has no company or AE", row.id)
            continue
        await _write_ae(session, company, ae)
        await create_notification(
            session, user_id=ae.id, type="sourcing_assigned", title=f"New account: {row.company_name}", body="Assigned to you from the Account Backlog.",
            action_payload={"company_id": str(company.id), "url": f"/accounts/{company.id}"}, dedup_key=f"sourcing:assigned:{row.id}:{row.assigned_at.isoformat()}", commit=False,
        )
        row.assign_synced_at = utc_now_naive()
        await outreach_campaign.on_assigned(session, row, utc_now_naive())
        # An account found from LinkedIn posts: the post that found it is the owner's first thing to engage on (spec 47.4).
        await signals_run.first_items(session, row, utc_now_naive())
        done += 1
    await session.commit()
    return done


async def _write_ae(session, company, ae) -> None:
    """The account's AE, with the same cascade to its prospects as any assignment."""
    from app.models.user import User
    from app.services.sdr_reassignment import sync_company_ae_assignment_to_contacts, sync_company_sdr_assignment_to_contacts
    from gtm.platform.types import utc_now_naive

    previous = company.assigned_to_id
    company.assigned_to_id = ae.id
    company.assigned_rep = ae.name
    company.assigned_rep_name = ae.name
    company.assigned_rep_email = ae.email
    company.updated_at = utc_now_naive()
    session.add(company)
    await sync_company_ae_assignment_to_contacts(session, company, previous)
    # A person has it now, so Agency doesn't stay on as its SDR. Left there, it would still read as Agency's account.
    was_sdr = await session.get(User, company.sdr_id) if company.sdr_id else None
    if was_sdr is not None and was_sdr.role == "agency":
        company.sdr_id, company.sdr_name = None, None
        await sync_company_sdr_assignment_to_contacts(session, company, was_sdr.id)
        # An empty account slot leaves prospects' own, but Agency comes off them too: nobody chose it for them.
        await session.execute(
            text("UPDATE contacts SET sdr_id = NULL, sdr_name = NULL, updated_at = :now WHERE company_id = :company AND sdr_id = :agency"),
            {"now": utc_now_naive(), "company": company.id, "agency": was_sdr.id},
        )


async def _write_sdr(session, company, sdr) -> bool:
    """The account's SDR, with the same cascade to its prospects as any SDR change. False when they're its SDR already."""
    from app.services.sdr_reassignment import sync_company_sdr_assignment_to_contacts
    from gtm.platform.types import utc_now_naive

    previous = company.sdr_id
    if previous == sdr.id:
        return False
    company.sdr_id, company.sdr_name, company.sdr_email, company.sdr_assigned_at, company.updated_at = sdr.id, sdr.name, sdr.email, utc_now_naive(), utc_now_naive()
    session.add(company)
    await sync_company_sdr_assignment_to_contacts(session, company, previous)
    return True


async def sync_sdr_assignments(session) -> int:
    """Write the SDR Annie chose in the Account Backlog onto its account, with the same cascade to its prospects as any SDR change, and tell them."""
    from app.models.company import Company
    from app.models.user import User
    from app.services.notifications import create_notification
    from gtm.modules.sourcing.backlog import pending_sdr_assignments
    from gtm.platform.types import utc_now_naive

    done = 0
    for row in await pending_sdr_assignments(session):
        company = await session.get(Company, row.company_id)
        sdr = await session.get(User, row.assigned_sdr_id)
        if company is None or sdr is None:
            logger.warning("sourcing: SDR assignment %s has no company or SDR", row.id)
            continue
        if await _write_sdr(session, company, sdr):
            await create_notification(
                session, user_id=sdr.id, type="sourcing_assigned", title=f"New account: {row.company_name}", body="You're its SDR, from the Account Backlog.",
                action_payload={"company_id": str(company.id), "url": f"/accounts/{company.id}"}, dedup_key=f"sourcing:sdr:{row.id}:{sdr.id}", commit=False,
            )
        row.sdr_synced_at = utc_now_naive()
        done += 1
    await session.commit()
    return done


async def sync_signal_assignments(session) -> int:
    """Write the AE and SDR picked with the Signals tab's Assign, as the Account Backlog's are, tell them, and send them the signal."""
    from app.models.company import Company
    from app.models.user import User
    from app.services.notifications import create_notification
    from gtm.modules.watchtower import triage
    from gtm.platform.types import utc_now_naive

    done = 0
    for signal in await triage.pending_assignments(session):
        company = await session.get(Company, signal.company_id)
        ae_id, sdr_id = triage.planned(signal)
        ae = await session.get(User, ae_id) if ae_id else None
        sdr = await session.get(User, sdr_id) if sdr_id else None
        if company is None:
            logger.warning("sourcing: signal assignment %s has no company", signal.id)
            continue
        told = []
        if ae is not None and company.assigned_to_id != ae.id:
            await _write_ae(session, company, ae)
            told.append(ae)
        if sdr is not None and await _write_sdr(session, company, sdr):
            told.append(sdr)
        for person in told:
            await create_notification(
                session, user_id=person.id, type="sourcing_assigned", title=f"New account: {company.name}", body="Assigned to you from Signals, with the signal that found it.",
                action_payload={"company_id": str(company.id), "url": f"/accounts/{company.id}"}, dedup_key=f"signals:assigned:{company.id}:{person.id}", commit=False,
            )
        await session.flush()
        await triage.synced(session, signal, utc_now_naive())
        done += 1
    await session.commit()
    return done


async def _apollo_fallback(session) -> int:
    """What MoltSets left blank on finished prospecting runs, filled from Apollo a few people a minute (gtm/modules/enrichment)."""
    from gtm.modules.enrichment import hooks
    from gtm.platform.types import utc_now_naive

    return await hooks.process_pending(session, utc_now_naive())


async def _reopen_sources(session) -> int:
    """A source whose month of rest is up is read again (gtm/modules/sourcing/source_state.py)."""
    from gtm.modules.sourcing import source_state
    from gtm.platform.types import utc_now_naive

    count = await source_state.clear_expired(session, utc_now_naive().date())
    await session.commit()
    return count


async def _expire_phone_waits(session) -> int:
    """A phone number Apollo was asked for and never sent: the person is "not found", and a late number is still taken (gtm/modules/enrichment)."""
    from gtm.modules.enrichment import phone_reveals
    from gtm.platform.types import utc_now_naive

    count = await phone_reveals.expire_stale(session, utc_now_naive())
    await session.commit()
    return count


async def send_pre_event_alerts(session) -> int:
    """14 and 3 days out, tell an event's Beacon attendees who's taking part: here, and by the notification rule's email and chat."""
    from app.services.notifications import create_notification
    from gtm.modules.events.brief import due_alerts, mark_sent
    from gtm.modules.notifications import events as notification_events
    from gtm.platform.types import utc_now_naive

    sent = 0
    now = utc_now_naive()
    for alert in await due_alerts(session, now.date()):
        count = len(alert.companies)
        listed = ", ".join(alert.companies[:5]) + (f" and {count - 5} more" if count > 5 else "")
        for person in alert.recipients:
            await create_notification(
                session, user_id=person, type="event_pre_alert", title=f"{alert.event.name} is in {alert.days} days", body=f"{count} watched {'company is' if count == 1 else 'companies are'} taking part: {listed}" if count else "No watched companies found yet.",
                action_payload={"url": f"/events/{alert.event.id}"}, dedup_key=f"events:pre:{alert.event.id}:{alert.days}", commit=False,
            )  # fmt: skip
            sent += 1
        date_text = alert.event.date_start.isoformat() if alert.event.date_start else ""
        await notification_events.pre_event(session, alert.event.id, alert.event.name, alert.days, date_text, alert.event.location, alert.recipients, alert.lines, now)
        mark_sent(alert.event, alert.days)
    await session.commit()
    return sent


@celery_app.task(name="app.tasks.sourcing.transcribe_sourcing_voice", bind=True, soft_time_limit=540, time_limit=600)
def transcribe_sourcing_voice(self, audio_id: str) -> dict:
    return _run_async_task(_transcribe(UUID(audio_id)))


async def _transcribe(audio_id: UUID) -> dict:
    from sqlalchemy import select

    from app.database import task_session
    from app.services.text_extraction import MediaTooLongError, TranscriptionUnavailable, transcribe_audio_path
    from gtm.modules.dealcycle import notes as deal_notes
    from gtm.modules.deals import stage_notes
    from gtm.modules.feedback import service as feedback
    from gtm.modules.sourcing.models import CommentAudioRecord
    from gtm.modules.sourcing.review import finish_transcript
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        data = await session.scalar(select(CommentAudioRecord.data).where(CommentAudioRecord.id == audio_id))
        text, error = None, None
        if data is None:
            error = "The recording is gone."
        else:
            handle, path = tempfile.mkstemp(prefix="sourcing_voice_", suffix=".webm")
            try:
                with os.fdopen(handle, "wb") as out:
                    out.write(data)
                text = await asyncio.to_thread(transcribe_audio_path, path, max_minutes=MAX_VOICE_MINUTES)
            except TranscriptionUnavailable:
                error = "Transcription isn't set up here. The recording is kept."
            except MediaTooLongError:
                error = f"This recording is over {MAX_VOICE_MINUTES} minutes. It's kept."
            except Exception:
                logger.exception("sourcing: transcribing %s failed", audio_id)
                error = "Transcription failed. The recording is kept."
            finally:
                os.unlink(path)
        changed = await finish_transcript(session, audio_id, text, error, utc_now_naive())
        notes = await stage_notes.finish_transcript(session, audio_id, text, error)
        await deal_notes.finish_transcript(session, audio_id, text, utc_now_naive())
        await feedback.finish_transcript(session, audio_id, text, error)
        return {"audio_id": str(audio_id), "comments": changed, "stage_notes": notes, "transcribed": bool(text)}
