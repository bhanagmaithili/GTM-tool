"""Content pieces: approval chains per kind (Ask 12). An admin can give a kind of piece several approval steps (product check, then Raghav; account owner, then Raghav).

A kind with no chain behaves as before: one approver, one approval. The chain is copied onto the piece when it is sent for review, so changing the setting later never moves a
piece already in review. Nothing here sends or posts anything.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import comments, links, roles
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import ChainDelegate, ChainDelegateIn, ChainState, ChainStep, ChainStepIn
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.identity import UserRecord, capabilities_for
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

CHAINS_KEY, HOLDERS_KEY, DELEGATE_KEY, MAX_STEPS = "content_approval_chains", "content_role_holders", "content_chain_delegate", 5


async def stored(session: AsyncSession) -> dict[str, list[dict]]:
    return dict(((await load_settings(session)).event_sweeps or {}).get(CHAINS_KEY) or {})


async def holders(session: AsyncSession) -> dict[str, str]:
    return dict(((await load_settings(session)).event_sweeps or {}).get(HOLDERS_KEY) or {})


async def delegate(session: AsyncSession) -> dict:
    return dict(((await load_settings(session)).event_sweeps or {}).get(DELEGATE_KEY) or {})


async def delegate_view(session: AsyncSession) -> ChainDelegate:
    """The stand-in for an approver who is away, as the settings screen shows it. Off until an admin turns it on."""
    raw = await delegate(session)
    people = await _people(session, {uuid.UUID(raw[k]) for k in ("from", "to") if raw.get(k)})
    ref = lambda key: PersonRef(id=people[uuid.UUID(raw[key])].id, name=people[uuid.UUID(raw[key])].name) if raw.get(key) and uuid.UUID(raw[key]) in people else None  # noqa: E731
    return ChainDelegate(from_person=ref("from"), to_person=ref("to"), kinds=list(raw.get("kinds") or []), away=bool(raw.get("away")))


async def save_delegate(session: AsyncSession, change: ChainDelegateIn) -> dict:
    for who in (change.from_id, change.to_id):
        if who and await session.scalar(select(UserRecord.id).where(UserRecord.id == who, UserRecord.is_active.is_(True))) is None:
            raise Unprocessable("The stand-in and the person who is away must be active teammates.")
    if change.to_id:
        stand_in = await session.get(UserRecord, change.to_id)
        if stand_in is not None and "marketing_workspace" not in await capabilities_for(session, stand_in.role, stand_in.id):
            raise Unprocessable("The stand-in must be someone who works in the Marketing workspace, or they could not open the piece.")
    if change.away and (change.from_id is None or change.to_id is None or not change.kinds):
        raise Unprocessable("To switch the stand-in on, pick who is away, who stands in, and the kinds it covers.")
    return {"from": str(change.from_id) if change.from_id else None, "to": str(change.to_id) if change.to_id else None, "kinds": sorted(set(change.kinds)), "away": change.away}


def _stand_in(cfg: dict, kind: str, who: uuid.UUID) -> uuid.UUID:
    """While the stand-in is on and covers this kind, the approver who is away is replaced by their stand-in. A role step is never swapped."""
    if cfg.get("away") and kind in (cfg.get("kinds") or []) and cfg.get("from") == str(who) and cfg.get("to"):
        return uuid.UUID(cfg["to"])
    return who


async def _people(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, UserRecord]:
    return {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}


async def view(session: AsyncSession) -> dict[str, list[ChainStep]]:
    """The chains as the settings screen shows them: label, the person or the role, and whether it is optional."""
    raw = await stored(session)
    people = await _people(session, {uuid.UUID(s["approver_id"]) for steps in raw.values() for s in steps if s.get("approver_id")})
    out = {}
    for kind, steps in raw.items():
        if steps:
            who = [people.get(uuid.UUID(s["approver_id"])) if s.get("approver_id") else None for s in steps]
            out[kind] = [ChainStep(label=s["label"], role=s.get("role"), optional=bool(s.get("optional")), stage=int(s.get("stage") or 1), approver=PersonRef(id=w.id, name=w.name) if w else None) for s, w in zip(steps, who, strict=True)]
    return out


async def holders_view(session: AsyncSession) -> dict[str, PersonRef]:
    held = await holders(session)
    people = await _people(session, {uuid.UUID(v) for v in held.values()})
    return {role: PersonRef(id=people[uuid.UUID(v)].id, name=people[uuid.UUID(v)].name) for role, v in held.items() if uuid.UUID(v) in people}


async def save_holders(session: AsyncSession, current: dict, change: dict) -> dict:
    out = dict(current)
    for role, who in change.items():
        if who is None:
            out.pop(role, None)
        elif await session.scalar(select(UserRecord.id).where(UserRecord.id == who, UserRecord.is_active.is_(True))) is None:
            raise Unprocessable("The person for a role must be an active teammate.")
        else:
            out[role] = str(who)
    return out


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
            if (step.role is None) == (step.approver_id is None):
                raise Unprocessable("Each step needs either a person or a role, not both and not neither.")
            if step.approver_id and await session.scalar(select(UserRecord.id).where(UserRecord.id == step.approver_id, UserRecord.is_active.is_(True))) is None:
                raise Unprocessable("Each approver must be an active teammate.")
            rows.append({"label": step.label.strip(), "approver_id": str(step.approver_id) if step.approver_id else None, "role": step.role, "optional": step.optional, "stage": step.stage})
        stages = sorted({int(r["stage"] or 1) for r in rows})
        if stages != list(range(1, len(stages) + 1)):
            raise Unprocessable("Approval stages must run in order: a second stage needs steps in the first.")
        out[kind] = rows
    return out


async def start(session: AsyncSession, actor: Actor, piece: Piece) -> None:
    """On Send for review: copy this kind's chain onto the piece, each step resolved to a person, and point it at step one. No chain set: nothing changes."""
    from gtm.modules.content import new_flow_chain  # noqa: PLC0415

    if (own := await new_flow_chain.chain_for(session, piece)) is not None:  # an AI answers slot piece: the channel's own steps (Author review, then Approval), never the Post chain
        own = await _without_sender(session, actor, piece, own)  # the sender's own Author review is done by sending
        piece.chain, piece.chain_step, piece.approver_id = own, 0, uuid.UUID(own[0]["approver_id"])
        return
    every = (await stored(session)).get(piece.kind) or []
    steps = [s for s in every if int(s.get("stage") or 1) == piece.stage]  # a video in its second stage goes through the steps marked 2
    if not steps:
        if every:  # the kind has steps, just none for this stage: never fall back to one author-chosen approver
            raise Unprocessable("This kind of piece has approval steps, but none for this stage. Ask an admin to check its steps in Approval settings.")
        piece.chain, piece.chain_step = None, 0
        return
    held, away, chain = await holders(session), await delegate(session), []
    wrote_it_themselves = False
    for s in steps:
        who = _stand_in(away, piece.kind, uuid.UUID(s["approver_id"])) if s.get("approver_id") else await roles.resolve(session, s["role"], account_id=piece.account_id, author_id=piece.author_id, byline_id=piece.byline_id, holders=held)
        if who is not None and await session.scalar(select(UserRecord.id).where(UserRecord.id == who, UserRecord.is_active.is_(True))) is None:
            who = None  # a deactivated person is nobody: the piece is never routed to them
        if who is None:
            if s.get("optional"):
                continue  # nobody behind an optional role: the step is skipped
            raise Unprocessable(_missing(s.get("role") or "named person", piece))
        if s.get("role") == "byline" and who == piece.author_id:
            wrote_it_themselves = True  # a founder wrote their own post: their byline step is dropped, the next step approves, nobody approves their own piece
            continue
        chain.append({"label": s["label"], "approver_id": str(who), "role": s.get("role")})
    if wrote_it_themselves and not any(c["approver_id"] != str(piece.author_id) for c in chain):
        raise Unprocessable("The person this post is for wrote it themselves, so their own step is dropped, and no one else is left to approve it. Ask an admin to add another step for this kind (for example the head of marketing) in Approval settings.")
    if not chain:
        if every:  # every step of this stage was optional with nobody behind it: say so instead of skipping the stage
            raise Unprocessable("Nobody is named for this stage's approval steps yet. Ask an admin to set them in Approval settings.")
        piece.chain, piece.chain_step = None, 0
        return
    chain = await _without_sender(session, actor, piece, chain)
    if not actor.is_admin and any(c["approver_id"] == str(piece.author_id) and c["role"] != "author" for c in chain):
        head = await _head_seat(session, every, piece.author_id)
        if head is None:  # no Head seat to hand the step to (or the head wrote it): the old rule stands
            raise Conflict("You are one of the approvers for this kind of piece, so someone else has to send it for review. Nobody else is named as head approval for this kind yet, so an admin has to set that in Approval settings.")
        for c in chain:
            if c["approver_id"] == str(piece.author_id) and c["role"] != "author":
                session.add(Event(piece_id=piece.id, kind="comment", by_id=actor.user_id, body=f"{head.name} approves this step because you wrote it: {c['label']}.", created_at=utc_now_naive()))
                c.update(approver_id=str(head.id), role=None, handed_from=str(piece.author_id))  # never the author: they cannot approve their own piece
    piece.chain, piece.chain_step, piece.approver_id = chain, 0, uuid.UUID(chain[0]["approver_id"])


async def _without_sender(session: AsyncSession, actor: Actor, piece: Piece, chain: list[dict]) -> list[dict]:
    """Nobody is asked to approve a piece they sent for review themselves: the steps at the FRONT of the chain whose person is the sender are skipped, and the next step goes first. Works with any chain.

    Only while someone else is left to approve (if the sender is the only person in the chain the steps stay and the existing rule applies: a Head approval seat takes over, else an admin
    has to send it). The author's own sign-off ("author" role: the Post chain's Writer check, a new-flow channel's Author review) is skipped too when the sender is the author: sending it IS that check, so the piece goes straight to the next person. A step further along that is the sender's keeps its old rule (the Head
    seat takes it, row 3), so a check is never lost from the middle of a chain. Each skipped step is written on the piece's history."""
    sender, skipped, own_check = str(actor.user_id), 0, False
    while skipped < len(chain) and chain[skipped]["approver_id"] == sender:
        if chain[skipped].get("role") != "author" and own_check:
            break  # after the sender's own check, a later step of theirs keeps its old rule (the Head seat takes it)
        own_check = own_check or chain[skipped].get("role") == "author"
        skipped += 1
    kept = chain[skipped:]
    if not skipped or not any(c["approver_id"] != sender for c in kept):
        return chain
    for c in chain[:skipped]:
        said = "You sent it, so your own check is done." if c.get("role") == "author" else f"Skipped: {c['label']}. You sent this piece for review yourself, so you are not asked to approve it as well."
        session.add(Event(piece_id=piece.id, kind="comment", by_id=actor.user_id, body=comments.encode(said, closed=True), created_at=utc_now_naive()))
    return kept


async def _head_seat(session: AsyncSession, own_steps: list[dict], author_id: uuid.UUID | None) -> UserRecord | None:
    """The Head seat: whoever is behind a step called "Head approval", this kind's first, then any kind's. Never the author, never someone deactivated."""
    seen = [s for s in own_steps] + [s for steps in (await stored(session)).values() for s in steps]
    for s in seen:
        if str(s.get("label") or "").strip().lower() == "head approval" and s.get("approver_id") and uuid.UUID(s["approver_id"]) != author_id:
            who = await session.scalar(select(UserRecord).where(UserRecord.id == uuid.UUID(s["approver_id"]), UserRecord.is_active.is_(True)))
            if who is not None:
                return who
    return None


def _missing(role: str, piece: Piece) -> str:
    if role == "byline":
        return "This kind of piece goes to the person it is written for: pick them (Who is it for) before sending it for review."
    if role == "account_owner":
        return "This kind of piece goes to the account owner: pick the customer account (one that has an owner) before sending it for review." if piece.account_id is None else "That account has no owner yet, so the approval step for its owner has no one to go to. Ask for an owner to be set."
    return f"This kind of piece needs {roles.WORDS.get(role, 'an approver who is still on the team')}, and nobody active is named for that step. Ask an admin to set it in Approval settings."


async def _last_stage(session: AsyncSession, kind: str) -> int:
    return max([int(s.get("stage") or 1) for s in (await stored(session)).get(kind) or []] or [1])


def on_author_step(piece: Piece) -> bool:
    """The current step is the author's own sign-off, so the author may approve it."""
    return bool(piece.chain) and piece.chain[piece.chain_step].get("role") == "author"


def step_text(piece: Piece) -> str | None:
    if not piece.chain:
        return None
    return f"Step {piece.chain_step + 1} of {len(piece.chain)}: {piece.chain[piece.chain_step]['label']}"


async def approve(session: AsyncSession, actor: Actor, piece: Piece) -> bool:
    """Approve the current step. True when that was the last one (the piece is approved); False when it moved on to the next approver and is still in review, or when a first stage is done and the piece is back with its author for the second."""
    await links.need_clear_to_approve(session, piece)  # fail early: the customer's sign-off and every fact are checked before each step, and again at the last
    chain = piece.chain or []
    if chain and piece.chain_step == len(chain) - 1 and piece.stage < await _last_stage(session, piece.kind):
        session.add(Event(piece_id=piece.id, kind="stage_approved", by_id=actor.user_id, body=f"Stage {piece.stage}: {chain[piece.chain_step]['label']}", created_at=utc_now_naive()))
        piece.stage, piece.chain, piece.chain_step = piece.stage + 1, None, 0  # the first stage is done: back to the author for the final file, then Send for review again
        piece.status, piece.owner_id = "draft", piece.author_id
        return False
    if chain and piece.chain_step < len(chain) - 1:
        done = chain[piece.chain_step]["label"]
        piece.chain_step += 1
        piece.approver_id = piece.owner_id = uuid.UUID(chain[piece.chain_step]["approver_id"])
        session.add(Event(piece_id=piece.id, kind="step_approved", by_id=actor.user_id, body=done, created_at=utc_now_naive()))
        return False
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
            rows.append(ChainState(label=c["label"], role=c.get("role"), approver=PersonRef(id=who.id, name=who.name) if who else None, state="done" if done else ("current" if i == p.chain_step else "waiting")))
        out[p.id] = rows
    return out
