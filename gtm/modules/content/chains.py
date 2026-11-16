"""Content pieces: approval chains per kind (Ask 12). An admin can give a kind of piece several approval steps (product check, then Raghav; account owner, then Raghav).

A kind with no chain behaves as before: one approver, one approval. The chain is copied onto the piece when it is sent for review, so changing the setting later never moves a
piece already in review. Nothing here sends or posts anything.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import links
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import ChainState, ChainStep, ChainStepIn
from gtm.modules.marketing.tables import companies
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

CHAINS_KEY, MAX_STEPS = "content_approval_chains", 5


async def stored(session: AsyncSession) -> dict[str, list[dict]]:
    return dict(((await load_settings(session)).event_sweeps or {}).get(CHAINS_KEY) or {})


async def view(session: AsyncSession) -> dict[str, list[ChainStep]]:
    """The chains as the settings screen shows them: label, who, or the account's owner."""
    raw = await stored(session)
    ids = {uuid.UUID(s["approver_id"]) for steps in raw.values() for s in steps if s.get("approver_id")}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    return {kind: [ChainStep(label=s["label"], account_owner=bool(s.get("account_owner")),
                             approver=PersonRef(id=people[uuid.UUID(s["approver_id"])].id, name=people[uuid.UUID(s["approver_id"])].name) if s.get("approver_id") and uuid.UUID(s["approver_id"]) in people else None)
                    for s in steps] for kind, steps in raw.items() if steps}  # fmt: skip


async def save(session: AsyncSession, current: dict, change: dict[str, list[ChainStepIn] | None]) -> dict:
    """Validate and merge an admin's change: null clears a kind, a list replaces it. Every named person must be an active teammate."""
    out = dict(current)
    for kind, steps in change.items():
        if not steps:
            out.pop(kind, None)
            continue
        if len(steps) > MAX_STEPS:
            raise Unprocessable(f"A chain can have at most {MAX_STEPS} steps.")
        rows = []
        for step in steps:
            if step.account_owner == (step.approver_id is not None):
                raise Unprocessable("Each step needs either a person or the account's owner, not both and not neither.")
            if step.approver_id and await session.scalar(select(UserRecord.id).where(UserRecord.id == step.approver_id, UserRecord.is_active.is_(True))) is None:
                raise Unprocessable("Each approver must be an active teammate.")
            rows.append({"label": step.label.strip(), "approver_id": str(step.approver_id) if step.approver_id else None, "account_owner": step.account_owner})
        out[kind] = rows
    return out


async def start(session: AsyncSession, actor: Actor, piece: Piece) -> None:
    """On Send for review: copy this kind's chain onto the piece and point it at step one. No chain set: nothing changes (the piece keeps its single approver)."""
    steps = (await stored(session)).get(piece.kind) or []
    if not steps:
        piece.chain, piece.chain_step = None, 0
        return
    owner = None
    if any(s.get("account_owner") for s in steps):
        if piece.account_id is None:
            raise Unprocessable("This kind of piece goes to the account owner first: pick the customer account before sending it for review.")
        owner = (await session.execute(select(companies.c.assigned_to_id).where(companies.c.id == piece.account_id))).scalar()
        if owner is None:
            raise Unprocessable("That account has no owner yet, so the first approval step has no one to go to. Ask for an owner to be set.")
    chain = [{"label": s["label"], "approver_id": str(owner) if s.get("account_owner") else s["approver_id"]} for s in steps]
    if not actor.is_admin and any(c["approver_id"] == str(piece.author_id) for c in chain):
        raise Conflict("You are one of the approvers for this kind of piece, so someone else has to send it for review.")
    piece.chain, piece.chain_step, piece.approver_id = chain, 0, uuid.UUID(chain[0]["approver_id"])


def step_text(piece: Piece) -> str | None:
    if not piece.chain:
        return None
    return f"Step {piece.chain_step + 1} of {len(piece.chain)}: {piece.chain[piece.chain_step]['label']}"


async def approve(session: AsyncSession, actor: Actor, piece: Piece) -> bool:
    """Approve the current step. True when that was the last one (the piece is approved); False when it moved on to the next approver and is still in review."""
    chain = piece.chain or []
    if chain and piece.chain_step < len(chain) - 1:
        done = chain[piece.chain_step]["label"]
        piece.chain_step += 1
        piece.approver_id = piece.owner_id = uuid.UUID(chain[piece.chain_step]["approver_id"])
        session.add(Event(piece_id=piece.id, kind="step_approved", by_id=actor.user_id, body=done, created_at=utc_now_naive()))
        return False
    await links.need_clear_to_approve(session, piece)
    return True


async def states(session: AsyncSession, pieces: list[Piece], people: dict) -> dict[uuid.UUID, list]:
    out = {}
    for p in pieces:
        if not p.chain:
            continue
        rows = []
        for i, c in enumerate(p.chain):
            who = people.get(uuid.UUID(c["approver_id"])) if c.get("approver_id") else None
            done = i < p.chain_step or (i == p.chain_step and p.status in ("approved", "posted"))
            rows.append(ChainState(label=c["label"], approver=PersonRef(id=who.id, name=who.name) if who else None, state="done" if done else ("current" if i == p.chain_step else "waiting")))
        out[p.id] = rows
    return out
