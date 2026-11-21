"""The Agent mode switch (see agent_defaults.py): Test puts every agent step on the stub, Live fills the agents for the channel from the CRM's setting. Kept apart from workflows.py (one-way imports: this module reads workflows,
workflows never reads this one). Nothing here calls Studio, sends, posts or spends."""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import agent_defaults, channel_template
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.marketing_plan.workflows import _store_template, _type_of
from gtm.platform.errors import NotFound, Unprocessable


async def set_agent_mode(session: AsyncSession, actor_id: uuid.UUID, channel_id: uuid.UUID, mode: str) -> None:
    """The admin switch: Test puts every agent step on the stub; Live fills the agents for this kind of channel, refused with a plain reason (nothing changes) unless every agent it needs has a ready Studio slot and the
    daily spend cap is above 0. A change that alters the steps re-opens approval. Never automatic; starts nothing."""
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    entry, ctype = _type_of(channel)
    if ctype is None or not ctype.editable or ctype.key in channel_template.NO_AGENT_TYPES:
        raise Unprocessable("This kind of channel has no agent steps, so there is no agent mode to switch.")
    template = channel_template.template_of(channel.setup)
    if template is None:
        raise Unprocessable("Save the people and steps first: the agent mode applies to the saved steps.")
    if mode == "live":
        plan = await agent_defaults.plan_for(session, entry.name if entry else None)
        why = await agent_defaults.live_refusal(session, plan, template.motion)
        if why:
            raise Unprocessable(why)
        steps = agent_defaults.go_live(list(template.steps), plan)
    else:
        steps = agent_defaults.go_test(list(template.steps))
    await _store_template(session, actor_id, channel, template.model_copy(update={"steps": steps, "agent_mode": mode}))
