"""The byline check for a founder or leader post: is the post for someone real, is the approval chain going to that person, and do the agents have their voice to work from.

Read at view time, nothing stored, nothing blocks here: ``blocking`` issues are the ones Send for review would refuse anyway (no byline, or an inactive one); the rest are warnings. It sits beside the pipeline Checker
(which judges the draft's words) and judges the post's byline instead."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.author_voice import service
from gtm.modules.author_voice.schemas import BylineCheck, BylineIssue
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.platform.identity import UserRecord

KIND = "founder_post"
THIN_SAMPLES = 2


async def check(session: AsyncSession, piece: Piece) -> BylineCheck:
    if piece.kind != KIND:
        return BylineCheck(piece_id=piece.id, applies=False, ok=True, issues=[])
    issues: list[BylineIssue] = []
    if piece.byline_id is None:
        issues.append(BylineIssue(rule="no_byline", message="Pick the person this post is written for (Who is it for) before sending it for review.", blocking=True))
    else:
        active = await session.scalar(select(UserRecord.is_active).where(UserRecord.id == piece.byline_id))
        if not active:
            issues.append(BylineIssue(rule="byline_inactive", message="The person this post is for is no longer an active teammate: pick someone else.", blocking=True))
        issues += _chain_issues(piece)
        voice = await service.get_row(session, piece.byline_id)
        if voice is None or not voice.samples:
            issues.append(BylineIssue(rule="no_voice", message="No voice is recorded for this person, so the draft is written without their style. They or an admin can add samples.", blocking=False))
        elif len(voice.samples) < THIN_SAMPLES:
            issues.append(BylineIssue(rule="voice_thin", message="Only one sample of their writing is recorded; two or more give the agent a better read.", blocking=False))
    return BylineCheck(piece_id=piece.id, applies=True, ok=not any(i.blocking for i in issues), issues=issues)


def _chain_issues(piece: Piece) -> list[BylineIssue]:
    """The chain copied onto the piece (once it is sent for review) must have a byline step, and that step must be held by the byline person."""
    chain: list[dict[str, Any]] = list(piece.chain or [])
    if not chain:
        return []  # not sent for review yet: the chain is built from the setting on Send for review
    steps = [s for s in chain if s.get("role") == "byline"]
    if not steps:
        return [BylineIssue(rule="byline_not_in_chain", message="The approval chain has no step for the person the post is for. Ask an admin to add the Byline check to this kind's chain.", blocking=False)]
    if any(s.get("approver_id") != str(piece.byline_id) for s in steps):
        return [BylineIssue(rule="byline_step_mismatch", message="The byline step is with someone other than the person the post is for (the byline changed after it was sent): send it back and for review again.", blocking=False)]
    return []

