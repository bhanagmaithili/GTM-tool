"""The admin Limits block on the Channel types screen: the length limits of a piece, an AI answer and a community answer (Phase 1, Rakesh's decision 21 Nov: warnings first).

The value lives in the ONE existing workspace settings key ``content_contract_limits`` (the event_sweeps map, no table, no migration) that ``content_sequences.agent_contract`` already reads; this module only
reads and writes it, and checks a new pair with the reader's own ``limit_problem`` so the screen and the reader cannot disagree. A length outside the limits is a WARNING on the piece; nothing blocks.
Marketing admins only (the routes depend on MarketingAdmin). Nothing is sent, posted or spent here.
"""
from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import agent_contract as contract
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import NotFound, Unprocessable


class WorkflowLimit(BaseModel):
    type_key: str = Field(description="piece, ai_answers or community_answer.")
    label: str
    min: int = Field(description="The shortest body (in characters) that shows no warning.")
    max: int = Field(description="The longest body (in characters) that shows no warning.")
    default_min: int
    default_max: int
    overridden: bool = Field(description="True when an admin has set this pair; false when the built-in default is in force.")


class WorkflowLimitBody(BaseModel):
    min: int
    max: int


def _stored(row_value: object) -> dict[str, dict[str, int]]:
    """The stored override, kept only where the reader would accept it (so a bad entry shows as the default, as it works)."""
    if not isinstance(row_value, dict):
        return {}
    return {k: {"min": v["min"], "max": v["max"]} for k, v in row_value.items() if k in contract.DEFAULT_LIMITS and isinstance(v, dict) and contract.limit_problem(v.get("min"), v.get("max")) is None}


def _rows(stored: dict[str, dict[str, int]]) -> list[WorkflowLimit]:
    effective = contract.parse_limits(stored)
    return [WorkflowLimit(type_key=k, label=contract.TYPE_LABEL[k], min=effective[k][0], max=effective[k][1], default_min=d[0], default_max=d[1], overridden=k in stored) for k, d in contract.DEFAULT_LIMITS.items()]


async def read(session: AsyncSession) -> list[WorkflowLimit]:
    return _rows(_stored(((await load_settings(session)).event_sweeps or {}).get(contract.LIMITS_KEY)))


def _known(type_key: str) -> None:
    if type_key not in contract.DEFAULT_LIMITS:
        raise NotFound("Limits are set for a piece, AI answers and a community answer only.")


async def save(session: AsyncSession, type_key: str, body: WorkflowLimitBody) -> list[WorkflowLimit]:
    _known(type_key)
    if (why := contract.limit_problem(body.min, body.max)) is not None:
        raise Unprocessable(why)
    row = await load_settings(session)
    stored = _stored((row.event_sweeps or {}).get(contract.LIMITS_KEY))
    stored[type_key] = {"min": body.min, "max": body.max}
    row.event_sweeps = {**(row.event_sweeps or {}), contract.LIMITS_KEY: stored}
    await session.flush()
    return _rows(stored)


async def reset(session: AsyncSession, type_key: str) -> list[WorkflowLimit]:
    """Reset to default: the type's override is removed, so the built-in range is back."""
    _known(type_key)
    row = await load_settings(session)
    stored = _stored((row.event_sweeps or {}).get(contract.LIMITS_KEY))
    stored.pop(type_key, None)
    row.event_sweeps = {**(row.event_sweeps or {}), contract.LIMITS_KEY: stored}
    await session.flush()
    return _rows(stored)
