"""The named state of a started slot, read from its run (moved out of slots.py). A slot with a real agent is Drafting while the draft is queued, Packaging while the package is, and Needs attention with the run's own words when the draft failed or the approved piece was not packaged: the piece exists before the run is queued, so having a piece is NOT the same as being Done."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import project
from gtm.modules.content_plan.slot_repair import WAITING_NOTE
from gtm.modules.content_sequences import package_state
from gtm.modules.content_sequences.models import ContentRunRecord as Run

DRAFTING = "Drafting: the agent is writing the draft in Studio. Nothing is posted or sent."
PACKAGING = "Packaging: the agent is packaging the approved piece. Nothing is posted or sent."


def of(run: Run) -> tuple[str, str | None]:
    """(lane, note): To plan, In queue, then once started Drafting, Packaging, Running, Needs attention (with the reason) or Done."""
    if run.slot_state != "triggered":
        return (run.slot_state or "to_plan"), None
    if project.is_project(run):
        return ("done" if (run.brief or {}).get("launch_on") else "running"), None
    return of_piece(run)


def of_piece(run: Run) -> tuple[str, str | None]:
    """What the agent run behind a piece says about itself, whichever way the run was made. ``of`` gives a Plan slot's lane and only reads a started slot; a piece page and its Package again must not depend on that: a run the runner made has no
    slot state at all, and one whose slot was put back still made the piece (Pillar piece, run 74fcd51c, 22 Nov 2026: the run said its package failed and the page said nothing)."""
    if run.agent_state in ("needs_attention", "failed"):
        return "needs_attention", run.agent_message
    if run.agent_state == "waiting" and run.agent_message and run.agent_message != WAITING_NOTE:
        return "needs_attention", run.agent_message  # a start the agent refused (its input gap, a switch, a slot): shown in words, exactly as the agent said it
    if run.agent_state == "queued":
        return "drafting", DRAFTING
    if run.agent_state == "package_queued":
        return "packaging", PACKAGING
    if package_state.not_packaged(run):
        return "needs_attention", package_state.reason(run)
    if run.agent_state in ("drafted", "packaged") or run.piece_id is not None:
        return "done", None
    return "running", run.agent_message


BY_HAND = "Posted by hand: this channel has no packaging step, so the approved piece is posted by a person."


async def settle(session: AsyncSession, items: list[Any]) -> None:
    """A slot of a posted-by-hand channel (no packager in its plan) is never 'Not packaged': once its piece is approved it is Done, with the note that a person posts it. Reads the channel's plan, so it runs where the listing is built."""
    cache: dict[str, bool] = {}
    for item in items:
        if item.lane != "needs_attention" or not (item.note or "").startswith("Not packaged") or package_state.tried(item.note):
            continue  # a package that was really tried and failed is never "posted by hand"
        key = item.channel or ""
        if key not in cache:
            cache[key] = await package_state.posted_by_hand(session, key)
        if cache[key]:
            item.lane, item.note = "done", BY_HAND
