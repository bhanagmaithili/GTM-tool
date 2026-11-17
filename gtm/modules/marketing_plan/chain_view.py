"""The approval chain of each channel's content kinds, for the Approver column (A2-2, B12-5, B13-5): exactly what Approval settings stores, in order, with who holds each role.

Read-only. A role step shows its holder's name when one is named and active, else it is marked nobody (the same rule as the Needs a person queue). Account owner and author resolve
per piece, so they show as words only. Generic: no kind is special-cased (post, video, permission_change all work).
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.roles import HOLDER_ROLES, WORDS
from gtm.modules.marketing_plan import shared, standard
from gtm.modules.marketing_plan.schemas import PlanChain, PlanChainStep, PlanChannelRow


def _label(kind: str) -> str:
    return kind.replace("_", " ").capitalize()


async def attach(session: AsyncSession, rows: list[PlanChannelRow]) -> None:
    if not rows:
        return
    chain_of, held = await shared.chain_state(session)
    program = {m.key: (m.program_value or m.key) for m in await shared.motions(session)}
    kinds = await standard.channel_kinds(session)
    key_of = await shared.keyer(session)
    for r in rows:
        out = []
        for kind in sorted(kinds.get(key_of(program.get(r.motion_key, r.motion_key), r.name), set())):
            steps = []
            for s in chain_of.get(kind, []):
                role_label = WORDS.get(s.role) if s.role else None
                if s.approver is not None:
                    who, nobody = s.approver.name, False
                elif s.role in HOLDER_ROLES:
                    who, nobody = (held[s.role].name, False) if s.role in held else (None, True)
                else:  # account owner and author are found per piece
                    who, nobody = None, False
                    role_label = ("the piece's author: the byline person" if s.role == "author" else role_label)
                steps.append(PlanChainStep(label=s.label, who=who, role_label=role_label, nobody=nobody, optional=s.optional, stage=int(getattr(s, "stage", 1) or 1)))
            if steps:
                out.append(PlanChain(kind=kind, kind_label=_label(kind), steps=steps))
        r.approval_chains = out
