"""The approval chain of an AI answers piece on the new flow: the CHANNEL'S OWN steps, not the generic kind chain. A slot's piece (a run with no sequence) on an ``ai_answers`` channel goes Author review (the author signs it off), then Approval (the channel
template's approver: the step's own, else the first approver of the template, else the channel's). Without this the piece took the Post chain, Writer check then Head approval, and the person on the channel's Approval step never had a step to act on.
Pure reads; ``chains.start`` calls ``chain_for`` and copies the answer onto the piece. None = not an AI answers slot piece, or the template has no approval person: the generic chain applies as before."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece


async def chain_for(session: AsyncSession, piece: Piece) -> list[dict[str, Any]] | None:
    from gtm.modules.content import piece_extras  # noqa: PLC0415 - lazy: the content package imports this one
    from gtm.modules.content_plan import flag  # noqa: PLC0415
    from gtm.modules.marketing_plan import channel_template, channel_types  # noqa: PLC0415

    run = await piece_extras.run_of(session, piece.id)
    if run is None or run.sequence_id is not None or not run.channel_key:
        return None
    row = await flag.channel_of(session, run.channel_key)
    entry = channel_types.entry_of(row.name) if row is not None else None
    template = channel_template.template_of(row.setup) if row is not None else None
    if row is None or template is None or entry is None or entry.type != "ai_answers":
        return None
    author = piece.author_id or piece.owner_id or template.owner_id or row.owner_user_id
    approvers = list(template.approver_ids)
    chain: list[dict[str, Any]] = []
    for step in template.steps:
        if not step.enabled or step.kind not in ("review", "approve"):
            continue
        if step.kind == "review":
            who: uuid.UUID | None = step.person_id or author
            if who is not None:
                chain.append({"label": step.label or "Author review", "approver_id": str(who), "role": "author"})
        else:
            who = step.approver_id or (approvers[0] if approvers else None) or row.approver_user_id
            if who is None:
                return None  # nobody to approve: the generic chain (and its plain refusal) applies
            chain.append({"label": step.label or "Approval", "approver_id": str(who), "role": None})
    return chain if chain and chain[-1]["role"] is None else None
