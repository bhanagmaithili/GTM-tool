"""Who a slot's CURRENT step is on: the one resolver for Plan writes, Research approval and My day (no named-people list decides it).

The planner step is the channel template's owner, else the channel's owner (the author); the research step is the channel setup's People > researcher. A marketing admin may always act. The older named lists
(``content_plan_people``) stay as an EXTRA allow, so nothing that worked stops working. Reads only; nothing is sent, posted or paid for.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import access, flag
from gtm.modules.content_sequences import run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_plan import channel_template
from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord

PLAN_REFUSAL = "Plan is for the marketing admin and the person whose step it is on this channel."
RESEARCH_REFUSAL = "Research is for the marketing admin and the person on this channel's research step."


def planner_of(channel: ChannelRecord | None, seq: Sequence | None = None) -> uuid.UUID | None:
    """The person on the plan step: the sequence's owner when it names one, else the template's owner, else the channel's owner (the author)."""
    template = channel_template.template_of(channel.setup) if channel is not None else None
    return (seq.owner_id if seq is not None else None) or (template.owner_id if template is not None and template.owner_id else None) or (channel.owner_user_id if channel is not None else None)


def researcher_of(channel: ChannelRecord | None) -> uuid.UUID | None:
    raw = (((channel.setup if channel is not None else None) or {}).get("sections") or {}).get("People", {}).get("researcher")
    try:
        return uuid.UUID(str(raw)) if raw else None
    except ValueError:
        return None


async def _name_of(session: AsyncSession, user_id: uuid.UUID | None) -> str | None:
    row = await session.get(UserRecord, user_id) if user_id is not None else None
    return row.name if row is not None and row.name else None


async def plan_refusal(session: AsyncSession, channel: ChannelRecord | None, seq: Sequence | None = None) -> str:
    """The Plan refusal, saying whose step it is on this channel when that is known (the fixed sentence otherwise)."""
    who = await _name_of(session, planner_of(channel, seq))
    return f"Plan on {channel.name} is for the marketing admin and {who}, whose step it is on this channel." if channel is not None and who else PLAN_REFUSAL


async def research_refusal(session: AsyncSession, channel: ChannelRecord | None) -> str:
    who = await _name_of(session, researcher_of(channel))
    return f"Research on {channel.name} is for the marketing admin and {who}, whose step it is on this channel." if channel is not None and who else RESEARCH_REFUSAL


async def may_plan(session: AsyncSession, actor: Actor, channel: ChannelRecord | None, seq: Sequence | None = None) -> bool:
    return is_marketing_admin(actor) or (actor.user_id is not None and actor.user_id == planner_of(channel, seq)) or actor.user_id in (await access.people(session))["planners"]


async def may_research(session: AsyncSession, actor: Actor, channel: ChannelRecord | None) -> bool:
    named = researcher_of(channel)
    return is_marketing_admin(actor) or (actor.user_id is not None and actor.user_id == named) or actor.user_id in (await access.people(session))["researchers"]


async def _channel_of_run(session: AsyncSession, run_id: uuid.UUID) -> tuple[ChannelRecord | None, Sequence | None]:
    run = await session.get(Run, run_id)
    if run is None or run.slot_state is None:
        raise NotFound("That slot doesn't exist.")
    seq = await session.get(Sequence, run.sequence_id) if run.sequence_id is not None else None
    return await flag.channel_of(session, run_template.channel_name(run, seq)), seq


async def require_plan_run(session: AsyncSession, actor: Actor, run_id: uuid.UUID) -> None:
    """Server-side, per slot: a marketing admin or the person on THIS slot's channel plan step. A person on another channel is refused."""
    found = await session.get(Run, run_id)
    if (found is None or found.slot_state is None) and not (is_marketing_admin(actor) or actor.user_id in (await access.people(session))["planners"] or await _planner_of_some_channel(session, actor)):
        raise Forbidden(PLAN_REFUSAL)  # an unknown slot answers 404 only to someone who may plan something: everyone else is refused first (a 404 would tell them whether the run exists)
    channel, seq = await _channel_of_run(session, run_id)
    if not await may_plan(session, actor, channel, seq):
        raise Forbidden(await plan_refusal(session, channel, seq))


async def require_plan_channel(session: AsyncSession, actor: Actor, channel_name: str) -> None:
    channel = await flag.channel_of(session, channel_name)
    if not await may_plan(session, actor, channel):
        raise Forbidden(await plan_refusal(session, channel))


async def _researcher_of_some_channel(session: AsyncSession, actor: Actor) -> bool:
    return actor.user_id is not None and any(researcher_of(row) == actor.user_id for row in (await session.scalars(select(ChannelRecord))).all())


async def _planner_of_some_channel(session: AsyncSession, actor: Actor) -> bool:
    return actor.user_id is not None and any(planner_of(row) == actor.user_id for row in (await session.scalars(select(ChannelRecord))).all())


async def planning_person(session: DbSession, actor: CurrentActor) -> Actor:
    """The lookups on the brief (trending topics, questions, Google Trends, who shows up) are Plan work with no slot in the call: a marketing admin, a person on the plan step or research step of any channel, or one of the older named lists. Everyone else is refused."""
    access._marketing(session)  # noqa: SLF001
    named = await access.people(session)
    if not (is_marketing_admin(actor) or actor.user_id in named["planners"] or actor.user_id in named["researchers"] or await _planner_of_some_channel(session, actor) or await _researcher_of_some_channel(session, actor)):
        raise Forbidden(PLAN_REFUSAL)
    return actor


PlanningPerson = Annotated[Actor, Depends(planning_person)]


async def require_research_run(session: AsyncSession, actor: Actor, run_id: uuid.UUID) -> None:
    run = await session.get(Run, run_id)
    if run is None or run.slot_state is None:  # not a slot: the research route answers 404 / "not a planned slot", but only to someone who may research SOMETHING (an admin, a named researcher, the researcher of some channel): everyone else is refused first
        if is_marketing_admin(actor) or actor.user_id in (await access.people(session))["researchers"] or await _researcher_of_some_channel(session, actor):
            return
        raise Forbidden(RESEARCH_REFUSAL)
    channel, _seq = await _channel_of_run(session, run_id)
    if not await may_research(session, actor, channel):
        raise Forbidden(await research_refusal(session, channel))


async def require_plan_or_research_run(session: AsyncSession, actor: Actor, run_id: uuid.UUID) -> None:
    """Run research now sits in the Plan drawer but is the research step's work: the plan-step person, the research-step person or a marketing admin."""
    try:
        await require_plan_run(session, actor, run_id)
    except Forbidden:
        run = await session.get(Run, run_id)
        if run is None or run.slot_state is None:
            raise  # not a slot: the same answer as every Plan write (it must not say whether the run exists)
        channel, _seq = await _channel_of_run(session, run_id)
        if not await may_research(session, actor, channel):
            planner, researcher = await _name_of(session, planner_of(channel)), await _name_of(session, researcher_of(channel))
            people = " and ".join(name for name in (planner, researcher) if name)
            raise Forbidden(f"Run research on {channel.name} is for the marketing admin and {people}." if channel is not None and people else PLAN_REFUSAL) from None


async def piece_people(session: AsyncSession, piece) -> tuple[frozenset[uuid.UUID], frozenset[uuid.UUID]]:  # noqa: ANN001
    """(people who may do the author's actions, people who may approve or send back) for a NEW-FLOW piece (a slot's piece, no sequence): the channel's owner does the author actions; the persons named on the channel's
    approval steps approve and send back, whoever the author is. Empty for any other piece. The same resolver the Plan page and My day use."""
    from gtm.modules.content import piece_extras  # noqa: PLC0415 - lazy: the content package imports this one

    run = await piece_extras.run_of(session, piece.id)
    if run is None or run.sequence_id is not None or not run.channel_key:
        return frozenset(), frozenset()
    channel = await flag.channel_of(session, run.channel_key)
    owner = planner_of(channel)
    approvers: set[uuid.UUID] = set()  # ONLY the person named on the piece's CURRENT chain step (an earlier or later step's person is refused)
    chain = piece.chain or []
    if piece.status == "in_review" and 0 <= (piece.chain_step or 0) < len(chain) and chain[piece.chain_step or 0].get("approver_id"):
        try:
            approvers.add(uuid.UUID(str(chain[piece.chain_step or 0]["approver_id"])))
        except ValueError:
            pass
    return frozenset({owner} if owner else ()), frozenset(approvers)
