"""What a Studio run was working on, put back when the run ends with nothing to take in (split out of runs.py)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import reference_slot, review_ask_slot
from gtm.modules.content_plan import tsia_slot
from gtm.modules.dealcycle import intake as deal_cycle_intake
from gtm.modules.dealcycle.vocabulary import SLOTS as DEAL_CYCLE_SLOTS
from gtm.modules.enrichment import hooks as enrichment_hooks
from gtm.modules.migration import unknown_domains
from gtm.modules.outreach import drafter as outreach_drafter, pieces as outreach_pieces
from gtm.modules.outreach import replies as outreach_replies
from gtm.modules.outreach.vocabulary import DRAFTER_SLOTS, REPLY_SLOTS
from gtm.modules.prospect_runs import batches as prospect_batches, domain_fit
from gtm.modules.prospect_runs import results as prospect_results
from gtm.modules.prospect_runs.vocabulary import SLOTS as PROSPECT_SLOTS
from gtm.modules.sequences import template_writer
from gtm.modules.sourcing import qualify, rework
from gtm.modules.sourcing.models import StudioRunRecord


async def after_failure(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    """A run that ended with nothing to take in. What it was working on shouldn't look as if it's still going."""
    if run.job_slot in PROSPECT_SLOTS:
        await (prospect_batches.note_failure(session, run) if prospect_batches.is_batch(run) else prospect_results.note_failure(session, run))
        await enrichment_hooks.after_run(session, run, now)
    elif run.job_slot in DRAFTER_SLOTS.values():
        await outreach_drafter.note_failure(session, run)
    elif run.job_slot in REPLY_SLOTS.values():
        await outreach_replies.note_failure(session, run, now)
    elif run.job_slot in DEAL_CYCLE_SLOTS:
        await deal_cycle_intake.note_failure(session, run)
    elif run.job_slot in rework.SLOTS and not unknown_domains.is_lookup(run):
        await rework.note_failure(session, run, run.error, now)
    elif run.job_slot == qualify.SLOT:
        await qualify.note_failure(session, run)
    elif run.job_slot in domain_fit.SLOTS:
        await domain_fit.note_failure(session, run, now)
    elif run.job_slot == template_writer.SLOT:
        await template_writer.note_failure(session, run)
    elif run.job_slot in outreach_pieces.SLOTS.values():
        await outreach_pieces.note_failure(session, run, now)
    elif run.job_slot == reference_slot.SLOT:
        await reference_slot.note_failure(session, run, now)
    elif run.job_slot == tsia_slot.SLOT:
        await tsia_slot.note_failure(session, run, now)
    elif run.job_slot == review_ask_slot.SLOT:
        await review_ask_slot.note_failure(session, run, now)
    elif run.job_slot.startswith("marketing.agent.") or run.job_slot in ("marketing.content_pipeline", "marketing.content_sequence_run"):
        from gtm.modules.content_sequences import agent_silent  # noqa: PLC0415 - content_sequences imports sourcing

        await agent_silent.settle_failed_start(session, run, now)  # a content run refused at build time, never started or stuck queued: the run, the piece and the task say why
