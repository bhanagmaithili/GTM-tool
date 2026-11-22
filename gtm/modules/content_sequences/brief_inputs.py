"""The three inputs Studio's Brief agent refuses to start without: the sales motion (M1 to M5), the persona and the tier. The content calls DERIVE them from what the CRM knows and never invent a default: when one can't be derived the run
stops with a plain reason shown on the run ("Set a motion", "Set a persona") and no Studio call is made. Studio's Brief agent rejects a missing or "unknown" motion; a tier it accepts as null, so a tier nobody has set goes as null and never stops a run. Read only; nothing is sent or written here.

- motion: an M1 to M5 token in the sequence's Motion text, else the piece account's motion (M1, M2, M4); never guessed.
- persona: the sequence's Persona text (the CRM keeps no persona on an account).
- tier: the piece account's ABM tier, else the one customer the facts are about, else a "Tier 1/2/3" (or T1/T2/T3) token written in the sequence's Motion or Persona text (a sequence has no field of its own for it).
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import String, column, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts import brief as brief_facts
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.marketing.tables import companies

SALES_MOTIONS = ("M1", "M2", "M3", "M4", "M5")
_MOTION = re.compile(r"(?<![A-Za-z0-9])M([1-5])(?![A-Za-z0-9])", re.IGNORECASE)
_TIER = re.compile(r"(?<![A-Za-z0-9])(?:tier[ _-]?|t)([1-3])(?![A-Za-z0-9])", re.IGNORECASE)


async def _account_value(session: AsyncSession, account_id: uuid.UUID | None, name: str) -> str:
    if account_id is None:
        return ""
    return str(await session.scalar(select(column(name, String)).select_from(companies).where(companies.c.id == account_id)) or "").strip()  # the marketing companies table does not list these columns, so they are named here


async def sales_motion_of(session: AsyncSession, seq: Any, piece: Piece | None) -> str | None:
    """M1 to M5 from the sequence's Motion text, else from the piece account's motion; None when neither says (never guessed)."""
    found = _MOTION.search(seq.motion or "")
    if found:
        return f"M{found.group(1)}"
    said = (await _account_value(session, piece.account_id if piece is not None else None, "motion")).upper()
    return said if said in SALES_MOTIONS else None


def persona_of(seq: Any) -> str | None:
    return (seq.persona or "").strip() or None


async def tier_of(session: AsyncSession, seq: Any, piece: Piece | None, words: str = "") -> str | None:
    """The account's ABM tier (tier_1 to tier_3), else a tier written in the sequence's text; None when nothing says."""
    own = piece.account_id if piece is not None else None
    if own is None:
        chosen = await brief_facts.for_brief(session, None, words)
        own = next(iter(chosen.accounts)) if len(chosen.accounts) == 1 else None  # the one customer the facts are about
    said = await _account_value(session, own, "abm_tier")
    if said:
        return said
    found = _TIER.search(f"{seq.motion or ''} {seq.persona or ''}")
    return f"tier_{found.group(1)}" if found else None


async def derive(session: AsyncSession, seq: Any, piece: Piece | None, words: str = "") -> tuple[dict[str, str | None], list[str]]:
    """({motion, persona, tier}, the plain reasons for each required one that is missing: the motion and the persona; the tier may be None)."""
    got = {"motion": await sales_motion_of(session, seq, piece), "persona": persona_of(seq), "tier": await tier_of(session, seq, piece, words)}
    asks = {
        "motion": "Set a motion: write the sales motion (M1 to M5) in this sequence's Motion, for example \"M3 - SI partner leads\".",
        "persona": "Set a persona: say who the content is for in this sequence's Persona.",
    }
    return got, [asks[key] for key in ("motion", "persona") if not got[key]]


async def gap_message(session: AsyncSession, seq: Any, piece: Piece | None, words: str = "") -> str | None:
    """Why the agent can't be asked yet, in plain words; None when all three are known."""
    _, missing = await derive(session, seq, piece, words)
    return f"Not started: the Brief agent needs a motion and a persona, and the CRM never guesses them. {' '.join(missing)} Save the brief again once they are set (the daily check also starts it)." if missing else None


async def approval_gap(session: AsyncSession, seq: Any, said: Any = None) -> str | None:
    """On approving: the motion and persona the approver says (kept on the sequence, which is being approved now, so it isn't sent back) and, for a sequence whose Draft step has an agent, why it can't be approved yet in plain words; None when fine or when no agent drafts it."""
    if said is not None:
        for field in ("motion", "persona"):
            value = getattr(said, field, None)
            if value is not None:
                setattr(seq, field, value.strip() or None)
    if not await session.scalar(select(Step.id).where(Step.sequence_id == seq.id, Step.kind == "agent", Step.agent.isnot(None), Step.agent != "").limit(1)):
        return None
    _, missing = await derive(session, seq, None)
    return " ".join(missing) or None
