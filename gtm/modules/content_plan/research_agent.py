"""Research by the Studio v2 Research agent for a Plan slot (marketing.agent.research): the trigger and the answer.

TRIGGER. Two doors, the same gates (a real call is only ever made behind the new-flow flag, the channel's Live agent mode, the agent switch, a ready slot, the daily spend cap and one real run in flight per channel; the in-CRM test agent never calls Studio):
  * a person presses "Run research now" on a slot (ask first: a paid Studio run), whatever the setting below says;
  * when a slot is made (the sweep, or an unplanned piece added by hand) AND the CEO's setting "Research runs by itself on new slots" is ON (ships OFF).
ANSWER. keywords -> the slot's research set (state "suggested", awaiting the researcher's approval on Content > Research: the existing set record, no second copy); questions and gaps -> up to 5 suggested themes on the slot; sources -> the slot's sources
(both kept in the run's brief JSON under ``research``: no table). A failed or empty answer is said in plain words on the slot. Nothing here posts, sends a message or starts a draft.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import flag, research
from gtm.modules.marketing_backlog.inputs import published_titles
from gtm.modules.marketing_backlog.published import overlaps
from gtm.modules.content_plan.models import ContentResearchSetRecord as ResearchSet
from gtm.modules.content_sequences import agent_binding, pipeline
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable

KEY = "content_research_auto"  # the Marketing settings map (no table): true = research runs by itself on new slots; absent or false = only a person starts it
MAX_THEMES = 5
OPEN = ("queued", "running")


async def auto_on(session: AsyncSession) -> bool:
    return ((await load_settings(session)).event_sweeps or {}).get(KEY) is True


async def set_auto(session: AsyncSession, on: bool) -> bool:
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: bool(on)}
    await session.flush()
    return on


MAX_TRIES = 3  # the daily catch-up starts a slot's research at most this many times


def _tries(run: Run) -> int:
    found = (run.brief or {}).get("research") if isinstance(run.brief, dict) else None
    return int((found or {}).get("tries") or 0) if isinstance(found, dict) else 0


def _note(run: Run, **research_state: Any) -> None:
    brief = run.brief if isinstance(run.brief, dict) else {}
    research_state.setdefault("tries", _tries(run))  # how many times it was started, kept across every state
    run.brief = {**brief, "research": research_state}


async def _in_flight(session: AsyncSession, run: Run) -> bool:
    rows = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["content_run_id"].astext == str(run.id), StudioRunRecord.status.in_(OPEN)))).all()
    return any((r.request or {}).get("stage") == "research" for r in rows)


async def why_not(session: AsyncSession, run: Run) -> str | None:
    """Why research cannot start for this slot now, in plain words; None when it can. Read only."""
    from gtm.modules.content_sequences.run_seq import seq_of  # noqa: PLC0415

    if run.slot_state not in ("to_plan", "in_queue") or run.piece_id is not None:
        return "Research is for a slot that has not been drafted yet."
    if run.sequence_id is not None or flag.norm(run.channel_key) not in await flag.channels_on(session):
        return "Research is only for a slot of a channel on the new flow."
    if await _in_flight(session, run):
        return "Research is already running for this slot."
    seq = await seq_of(session, run)
    bound = await agent_binding.for_stage(session, seq, run, "research") if seq is not None else None
    if bound is None or bound.refusal:
        return "This channel's Research step names no agent, so nothing runs."
    if bound.stub:
        return "This channel's Research step is on the test agent: no real research runs. An admin switches the channel to Live agents first."
    if (why := await agent_binding._reason(session, "pipeline", bound)) is not None:  # noqa: SLF001 - the switch, the slot and its readiness, in words
        return why
    slot = await agent_binding.slot_of(session, bound, "")
    if slot is None:
        return f"The Studio agent '{bound.name}' is not set up yet."
    return None


async def start(session: AsyncSession, run: Run, now: datetime, *, person: bool) -> str | None:
    """Queue ONE Studio research run for the slot. A person pressing the button gets the reason as an error (422/409); the automatic door just leaves a note and returns the reason. None once queued."""
    from gtm.modules.content_sequences import agent  # noqa: PLC0415
    from gtm.modules.content_sequences.run_seq import seq_of  # noqa: PLC0415

    why = await why_not(session, run)
    if why is not None:
        if person:
            raise (Conflict if "already running" in why else Unprocessable)(why)
        return why
    from gtm.modules.content_sequences import agent_spend  # noqa: PLC0415

    if await agent_spend.blocker_for(session, run) is not None:  # one real run per channel: a second would be refused at the tick, so it waits (the catch-up starts it later)
        busy = f"{agent_spend.BUSY}. Try again in a few minutes."
        if person:
            raise Conflict(busy)
        return busy
    seq = await seq_of(session, run)
    bound = await agent_binding.for_stage(session, seq, run, "research")
    slot = await agent_binding.slot_of(session, bound, "")
    studio = agent._queue(session, run, agent="pipeline", stage="research", now=now, extra=bound.extra, slot=slot)  # type: ignore[arg-type]
    _note(run, state="running", started_at=now.isoformat(timespec="seconds"), by="a person" if person else "the sweep", tries=_tries(run) + 1)
    await session.flush()
    return None if studio is not None else "Research could not be queued."


async def catch_up(session: AsyncSession, now: datetime) -> int:
    """For the daily sweep, while the setting is ON and a real agent call is allowed (the daily cap is above 0): start the research of slots that never had it, or whose last try failed (up to MAX_TRIES tries), soonest publish date first, at most
    one per channel (a channel runs one real agent at a time). Every gate of a person's press still applies; a slot that cannot start just stays as it is. Returns how many were queued."""
    from gtm.modules.content_sequences import agent_spend  # noqa: PLC0415

    try:
        if not await auto_on(session) or (await agent_spend.read(session))[0] <= 0:
            return 0
        on = await flag.channels_on(session)
        runs = (await session.scalars(select(Run).where(Run.sequence_id.is_(None), Run.slot_state.in_(("to_plan", "in_queue")), Run.piece_id.is_(None)).order_by(Run.publish_on.asc().nulls_last()))).all()
    except Exception:  # noqa: BLE001 - the daily sweep never stops for this
        return 0
    queued, used = 0, set()
    for run in runs:
        found = (run.brief or {}).get("research") if isinstance(run.brief, dict) else None
        state = found.get("state") if isinstance(found, dict) else None
        key = flag.norm(run.channel_key)
        if state not in (None, "failed") or _tries(run) >= MAX_TRIES or key not in on or key in used:
            continue
        try:
            async with session.begin_nested():
                if await start(session, run, now, person=False) is None:
                    used.add(key)
                    queued += 1
        except Exception:  # noqa: BLE001 - one slot is never lost to another's problem
            continue
    return queued


async def maybe_auto(session: AsyncSession, run: Run, now: datetime) -> None:
    """When a slot is made: start the research by itself only when the CEO's setting is ON (it ships OFF) and every real-call gate allows it. Never raises."""
    try:
        if await auto_on(session):
            async with session.begin_nested():
                await start(session, run, now, person=False)
    except Exception:  # noqa: BLE001 - a slot is never lost to its research
        return


def _themes(found: dict[str, Any], published: list[str] | None = None) -> list[str]:
    """Up to 5 themes from the questions and gaps, leaving out any that repeats a title already live (the Research agent's contract has no field to send those titles to it, so they are checked here)."""
    out: list[str] = []
    for text in [*found.get("questions", []), *found.get("gaps", [])]:
        text = " ".join(str(text).split())[:200]
        if text and text.lower() not in {t.lower() for t in out} and not (published and overlaps(text, published)):
            out.append(text)
    return out[:MAX_THEMES]


async def finish(session: AsyncSession, studio: StudioRunRecord, *, status: str, output: Any, error: str | None, now: datetime) -> None:
    """Take Studio's research answer in once: the keyword set (suggested, never auto-approved), the themes and the sources on the slot; or a plain reason on the slot."""
    run = await session.get(Run, uuid.UUID(str((studio.request or {}).get("content_run_id")))) if (studio.request or {}).get("content_run_id") else None
    if run is None:
        return
    studio.ingested_at = studio.ingested_at or now
    parsed = pipeline.answer(output) if status == "succeeded" else None
    found = (parsed or {}).get("research") if isinstance(parsed, dict) else None
    problem = error or (pipeline.failure(parsed) if parsed is not None else None) or (None if found else "Studio's answer had no research in it.")
    if status != "succeeded" or problem or not found:
        _note(run, state="failed", reason=f"Research did not finish: {(problem or 'no answer').rstrip('.')}. Nothing was spent beyond Studio's own run; press Run research now to try again.", at=now.isoformat(timespec="seconds"))
        return
    keywords = [{"keyword": k["keyword"][:200], "impressions": 0, "clicks": 0, "source": "research", "intent": k.get("intent"), "priority": k.get("priority"), "why": k.get("why")} for k in found["keywords"]][: research.MAX_KEYWORDS]
    row = await research.get_set(session, run.id)
    if keywords and (row is None or row.state != "approved"):  # an approved set is the researcher's decision: never overwritten
        if row is None:
            row = ResearchSet(id=uuid.uuid4(), run_id=run.id)
            session.add(row)
        row.keywords, row.state, row.min_impressions, row.suggested_at, row.suggested_by_id, row.approved_by_id, row.approved_at, row.updated_at = keywords, "suggested", None, now, None, None, None, now
    _note(run, state="done", at=now.isoformat(timespec="seconds"), themes=_themes(found, await published_titles(session)), sources=found.get("sources", [])[:8], gaps=found.get("gaps", [])[:8], open_questions=found.get("open_questions", [])[:5],
          kept_approved_set=bool(row is not None and row.state == "approved" and keywords))
    await session.flush()


def slot_view(run: Run) -> dict[str, Any]:
    """The slot's research fields for the Plan (status, themes, sources, why it failed), read from the run's brief."""
    found = (run.brief or {}).get("research") if isinstance(run.brief, dict) else None
    found = found if isinstance(found, dict) else {}
    state = found.get("state") if found.get("state") in ("running", "done", "failed") else "none"
    return {"research_status": state, "research_themes": [str(t) for t in found.get("themes") or []][:MAX_THEMES], "research_sources": [s for s in found.get("sources") or [] if isinstance(s, dict) and s.get("url")][:8], "research_note": found.get("reason") if state == "failed" else None}
