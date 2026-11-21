"""The admin "Default agents" setting on the Channel types screen (marketing admins only): which Studio slot does the research, the draft, the check and the packaging for each channel when its Agent mode is Live.
It reads and writes the one Marketing settings key ``content_agent_defaults`` (agent_defaults.py); the seed is only the starting data. Nothing is sent, posted, spent or started."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from gtm.modules.marketing_plan import agent_defaults, channel_types
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/workflows/agent-defaults", tags=["marketing workflows"])


class AgentRoles(BaseModel):
    research: str | None = Field(None, description="The slot that does the research (or find threads) step.")
    draft: str | None = Field(None, description="The slot that drafts.")
    checker: str | None = Field(None, description="The slot that checks on the review step.")
    package: str | None = Field(None, description="The slot that packages on the publish step.")


class AgentDefaultsChannel(BaseModel):
    channel: str
    type_key: str
    type_label: str
    roles: AgentRoles
    overridden: bool = Field(description="True when an admin has set this channel's agents; false while the seed is in force.")


class AgentChoice(BaseModel):
    value: str
    label: str
    selectable: bool
    reason: str | None = None


class AgentDefaultsView(BaseModel):
    channels: list[AgentDefaultsChannel]
    agents: list[AgentChoice] = Field(description="The enabled marketing.agent.* Studio slots (and the stub) a role may be set to.")
    role_labels: dict[str, str]


async def _view(session: DbSession) -> AgentDefaultsView:
    config = await agent_defaults.defaults(session)
    saved = await agent_defaults._stored(session)  # noqa: SLF001
    rows = [AgentDefaultsChannel(channel=e.name, type_key=e.type, type_label=channel_types.BY_KEY[e.type].label, roles=AgentRoles(**{r: (config.get(e.name) or {}).get(r) for r in agent_defaults.ROLES}), overridden=e.name in saved)
            for e in channel_types.REGISTRY if channel_types.BY_KEY[e.type].editable and e.type != "project"]
    return AgentDefaultsView(channels=rows, agents=[AgentChoice(**o) for o in await agent_defaults.options(session)], role_labels=agent_defaults.ROLE_LABELS)


@router.get("", response_model=AgentDefaultsView)
async def agent_defaults_read(session: DbSession, actor: MarketingAdmin) -> AgentDefaultsView:
    """Which agent each channel uses when its Agent mode is Live, and the agents that can be picked."""
    return await _view(session)


@router.put("/{channel}", response_model=AgentDefaultsView)
async def agent_defaults_save(channel: str, body: AgentRoles, session: DbSession, actor: MarketingAdmin) -> AgentDefaultsView:
    """Set one channel's agents: each must be an enabled marketing.agent.* slot, otherwise 422 with the reason and nothing is saved."""
    await agent_defaults.save_defaults(session, channel, body.model_dump())
    await session.commit()
    return await _view(session)


@router.delete("", response_model=AgentDefaultsView)
async def agent_defaults_reset(session: DbSession, actor: MarketingAdmin, channel: str | None = None) -> AgentDefaultsView:
    """Reset to the seed: one channel (?channel=), or all of them."""
    await agent_defaults.reset_defaults(session, channel)
    await session.commit()
    return await _view(session)
