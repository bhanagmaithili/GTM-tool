"""The read-only preflight shown in the Agent mode section: per stage, the agent that will run it and whether it is Real or Stub, produced by the SAME code as the binding (agent_binding.preflight / stage_name).
In Test it shows what Live would run (the channel's agents from agent_defaults); in Live, what runs now. Writes nothing, calls no Studio."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import agent_defaults, channel_template


async def rows(session: AsyncSession, channel_name: str, template: channel_template.ChannelTemplate) -> list[channel_template.AgentPreflightRow]:
    from gtm.modules.content_sequences import agent_binding  # noqa: PLC0415 - content_sequences imports this package

    if template.agent_mode != "live":
        plan = await agent_defaults.plan_for(session, channel_name)
        template = template.model_copy(update={"steps": agent_defaults.go_live(list(template.steps), plan) if plan else agent_defaults.go_test(list(template.steps))})
    return [channel_template.AgentPreflightRow(**r) for r in agent_binding.preflight(template)]
