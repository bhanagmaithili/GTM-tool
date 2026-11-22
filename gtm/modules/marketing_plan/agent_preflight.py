"""The read-only preflight shown in the Agent mode section: per stage, the agent that will run it and whether it is Real or Stub, produced by the SAME code as the binding (agent_binding.preflight / stage_name).
In Test it shows what Live would run (the channel's agents from agent_defaults); in Live, what runs now. Writes nothing, calls no Studio."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import agent_defaults, channel_template


ROLE_OF = {"research": "research", "draft": "draft", "recheck": "checker", "package": "package"}


async def rows(session: AsyncSession, channel_name: str, template: channel_template.ChannelTemplate) -> list[channel_template.AgentPreflightRow]:
    from gtm.modules.content_sequences import agent_binding  # noqa: PLC0415 - content_sequences imports this package

    plan = await agent_defaults.plan_for(session, channel_name)
    if template.agent_mode != "live":
        template = template.model_copy(update={"steps": agent_defaults.go_live(list(template.steps), plan) if plan else agent_defaults.go_test(list(template.steps))})
    out = []
    for r in agent_binding.preflight(template):
        if r["kind"] == "none" and plan is not None and getattr(plan, ROLE_OF[r["stage"]], "x") is None:
            r = {**r, "kind": "by_hand"}  # the plan names no agent for this stage on purpose (a community answer, a video: posted by hand): neutral, not "refused"
        out.append(channel_template.AgentPreflightRow(**r))
    return out
