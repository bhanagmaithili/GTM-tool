"""Content pieces: "Suggested chains" (X-6). One click for an admin fills the approval steps for every kind that has none yet.

The suggestion names no one: each step is a role (the piece's author, the account owner, the product reviewer, ...) or one of two seats, "seo" and "head", that the admin fills
with a teammate on the screen. A kind that already has a chain is never touched, and a kind whose seat is not filled is reported, not guessed. Nothing here sends anything.
"""
from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import chains, roles
from gtm.modules.content.schemas import ChainStepIn, SuggestedChain, SuggestedStep
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

Seat = Literal["seo", "head", "keeper", "final"]
SEATS: tuple[str, ...] = ("seo", "head", "keeper", "final")
SEAT_WORDS = {"seo": "the SEO reviewer", "head": "the head of marketing", "keeper": "the facts and permissions keeper", "final": "the final approver of new facts and permission changes"}
# kind -> steps: (label, role or seat, optional, stage). Product reviewer stays a required step: with nobody named it stops sending and shows on "Needs a person".
TEMPLATES: dict[str, list[tuple[str, str, bool, int]]] = {
    "page": [("Writer check", "author", False, 1), ("SEO check", "seo", False, 1), ("Head approval", "head", False, 1)],
    "comparison_page": [("Writer check", "author", False, 1), ("Product check", "product", False, 1), ("SEO check", "seo", False, 1), ("Head approval", "head", False, 1)],
    "article": [("Writer check", "author", False, 1), ("SEO check", "seo", False, 1), ("Head approval", "head", False, 1)],
    "founder_post": [("Writer check", "author", False, 1), ("Byline check", "byline", False, 1)],  # the person the post is written for
    "post": [("Writer check", "author", False, 1), ("Head approval", "head", False, 1)],
    "newsletter": [("Writer check", "author", False, 1), ("Head approval", "head", False, 1)],  # an issue: same steps as a post, its own kind so a LinkedIn post tool never offers it
    "video": [("Script check", "author", False, 1), ("Script approval", "head", False, 1), ("File check", "author", False, 2), ("Final approval", "head", False, 2)],  # ONE piece, two stages: the script, then the final file
    "listing": [("SEO check", "seo", False, 1), ("Head approval", "head", False, 1)],
    "pitch": [("Writer check", "author", False, 1), ("Head approval", "head", False, 1)],
    "account_page": [("Writer check", "author", False, 1), ("Owner check", "account_owner", False, 1), ("Head approval", "head", False, 1)],
    "case_study": [("Writer check", "author", False, 1), ("Owner check", "account_owner", False, 1), ("Client step", "client", True, 1), ("Head approval", "head", False, 1)],
    "site_fix": [("SEO check", "seo", False, 1), ("Head approval", "head", False, 1)],
    # approved facts (D38-5): a NEW fact goes owner -> keeper -> final approver; an edit needs the owner and the keeper. The owner step is optional so a customer typed by name (no account) still works.
    "fact_new": [("Owner check", "account_owner", True, 1), ("Keeper check", "keeper", False, 1), ("Final approval", "final", False, 1)],
    "fact_edit": [("Owner check", "account_owner", True, 1), ("Keeper check", "keeper", False, 1)],
    # client permission changes (D37-4): the account owner, then the keeper, then the final approver. Only a change that widens use waits (see advocacy/change_chain.py); withdrawing applies at once.
    "permission_change": [("Owner check", "account_owner", True, 1), ("Keeper check", "keeper", False, 1), ("Final approval", "final", False, 1)],
    "review_ask": [("Owner check", "account_owner", False, 1), ("Head approval", "head", False, 1)],
}


def _words(who: str) -> str:
    return SEAT_WORDS.get(who) or roles.WORDS.get(who, who)


async def _active(session: AsyncSession, seats: dict[str, uuid.UUID]) -> None:
    ids = set(seats.values())
    found = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(ids), UserRecord.is_active.is_(True)))).all()) if ids else set()
    if found != ids:
        raise Unprocessable("Each person you pick must be an active teammate.")


def _steps(kind: str, seats: dict[str, uuid.UUID]) -> tuple[list[ChainStepIn], str | None]:
    rows, missing = [], None
    for label, who, optional, stage in TEMPLATES[kind]:
        if who in SEATS:
            if who not in seats:
                missing = missing or f"Pick {_words(who)} first."
                continue
            rows.append(ChainStepIn(label=label, approver_id=seats[who], role=None, optional=optional, stage=stage))
        else:
            rows.append(ChainStepIn(label=label, approver_id=None, role=who, optional=optional, stage=stage))  # type: ignore[arg-type]
    return rows, missing


async def plan(session: AsyncSession, seats: dict[str, uuid.UUID]) -> list[SuggestedChain]:
    """What applying would do, kind by kind, without writing anything: create, skip (a chain already exists) or blocked (a seat is not filled)."""
    await _active(session, seats)
    existing = await chains.stored(session)
    out = []
    for kind in TEMPLATES:
        missing = _steps(kind, seats)[1]
        state = "skip" if existing.get(kind) else ("blocked" if missing else "create")
        shown = [SuggestedStep(label=label, who=_words(who), stage=stage) for label, who, _, stage in TEMPLATES[kind]]
        out.append(SuggestedChain(kind=kind, state=state, steps=shown, reason="It already has steps; they are left as they are." if state == "skip" else missing))
    return out


async def apply(session: AsyncSession, current: dict, seats: dict[str, uuid.UUID]) -> tuple[dict, list[SuggestedChain]]:
    """The chains with the missing ones filled in. Only kinds that have no steps are written; the rest are returned as they were."""
    rows = await plan(session, seats)
    change = {r.kind: _steps(r.kind, seats)[0] for r in rows if r.state == "create"}
    return await chains.save(session, current, change), rows
