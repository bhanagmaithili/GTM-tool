"""The sequence of a run, read through M4's resolver (``run_template.of_run``): the two shapes the readers need.

``seq_of`` returns None for a run with no sequence (the caller gives a plain "no sequence" answer, never a 500). ``require_seq`` is the same with the "not found" error the API routes already raised via ``service.get``.
Top-level import is safe: ``run_template`` imports its siblings lazily.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.platform.errors import NotFound


async def seq_of(session: AsyncSession, run: Run | None) -> Sequence | None:
    return None if run is None else (await run_template.of_run(session, run)).seq


async def require_seq(session: AsyncSession, run: Run) -> Sequence:
    seq = await seq_of(session, run)
    if seq is None:
        raise NotFound("That sequence doesn't exist.")
    return seq
