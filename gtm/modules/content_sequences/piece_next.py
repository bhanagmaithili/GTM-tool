"""The sequence's next step for a PIECE: Review & send's second line and My day's piece row read it here, so they say what the Sequences page says.

It builds the same ``Facts`` the Sequences page builds (rows_api.py) for the run that made the piece and hands them to ``next_action.resolve``: there is no second rule. A piece with no run
has no answer (None), and its row keeps the plain status words. Read only; Marketing only.
"""
from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import competitor, piece_extras
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import next_action
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.events.checklist import local_due_date, zone_for
from gtm.modules.tasks.repo import tasks
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive


async def resolved(session: AsyncSession, piece: Piece, today: date | None = None) -> next_action.Resolved | None:
    """The sequence's resolved next step for the run that made this piece (with ``kind`` = the step's kind), or None when no run made it."""
    run = await piece_extras.run_of(session, piece.id)
    seq = await session.get(Sequence, run.sequence_id) if run else None
    if run is None or seq is None:
        return None
    steps = list((await session.scalars(select(Step).where(Step.sequence_id == seq.id).order_by(Step.position))).all())
    keys = {f"content_run:{run.id}:{st.id}": st for st in steps}
    open_tasks: dict[uuid.UUID, next_action.OpenTask] = {}
    for tid, key, due, assignee in (await session.execute(select(tasks.c.id, tasks.c.system_key, tasks.c.due_at, tasks.c.assigned_to_id).where(tasks.c.status == "open", tasks.c.system_key.in_(list(keys))))).all():
        zone = await zone_for(session, assignee)
        open_tasks[keys[key].id] = next_action.OpenTask(tid, local_due_date(due, zone) if due else None, assignee)
    ids = {i for i in (seq.owner_id, piece.owner_id, piece.approver_id, piece.author_id, *[st.user_id for st in steps]) if i}
    names = {i: n for i, n in (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    day = today or utc_now_naive().date()
    rival_missing = piece.id not in await competitor.values(session, [piece])
    facts = next_action.Facts(seq=seq, steps=steps, run=run, piece=piece, tasks=open_tasks, names=names, today=day, rival_missing=rival_missing, checker_items=len(piece.check_issues or []) if piece.check_verdict in ("flag", "fail") else 0)
    out = next_action.resolve(facts)
    step = next((st for st in steps if st.position == out.position), None)
    return replace(out, kind=step.kind if step else None)
