"""Outreach: reusable sequences and one prospect's outreach state.

Reads only. Building and running sequences, and the AI sequence's Instantly
launch, write through the classic /api/v1 endpoints that own the step tasks,
the Instantly campaigns and the stop rules.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.outreach import prospect, sequences
from gtm.modules.outreach.schemas import ProspectOutreach, SequenceDetail, SequenceSummary
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(tags=["outreach"])


@router.get("/sequences", response_model=list[SequenceSummary])
async def list_sequences(session: DbSession, actor: CurrentActor) -> list[SequenceSummary]:
    """Your sequences and the team's shared ones, most recently changed first."""
    return sequences.summaries(await sequences.list_sequences(session, actor))


@router.get("/sequences/{sequence_id}", response_model=SequenceDetail)
async def get_sequence(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    return await sequences.get_sequence(session, actor, sequence_id)


@router.get("/outreach/prospects/{prospect_id}", response_model=ProspectOutreach)
async def get_prospect_outreach(prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ProspectOutreach:
    """Where the prospect's outreach stands: enrollment and step tasks, the AI sequence, engagement and the stop rule."""
    return await prospect.prospect_outreach(session, actor, prospect_id)
