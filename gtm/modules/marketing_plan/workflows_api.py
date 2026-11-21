"""Workflows (Phase 1, T1): the channel registry and setup. Marketing admins only (the CEO by role, others by name): every route depends on MarketingAdmin, so anyone else gets a 403.
Nothing here posts, sends or schedules, and nothing starts a Studio run."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.marketing_plan import workflows, workflows_agents
from gtm.modules.marketing_plan.channel_template import AgentModeBody, ChannelTemplate, ChannelTemplateView, TemplateApprovalBody
from gtm.modules.marketing_plan.access import MarketingAdmin, MarketingCeo, require_ceo
from gtm.modules.marketing_plan.workflows_schemas import WorkflowChannelDetail, WorkflowChannelList, WorkflowNewFlowBody, WorkflowSetupBody, WorkflowTypeInfo
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/workflows", tags=["marketing workflows"])


@router.get("/channels", response_model=WorkflowChannelList)
async def workflow_channels(session: DbSession, actor: MarketingAdmin) -> WorkflowChannelList:
    """All 52 channels with their category, type, status and owner, worked out from the plan and the channel list. Read only."""
    return await workflows.list_channels(session)


@router.get("/channel-types", response_model=list[WorkflowTypeInfo])
async def workflow_channel_types(session: DbSession, actor: MarketingAdmin) -> list[WorkflowTypeInfo]:
    """The 13 channel types: the unit of work, the sections of the setup page and the default steps."""
    return workflows.types()


@router.get("/channels/{channel_id}", response_model=WorkflowChannelDetail)
async def workflow_channel(channel_id: uuid.UUID, session: DbSession, actor: MarketingAdmin) -> WorkflowChannelDetail:
    """One channel's setup: the sections of its type with their fields and saved values, the steps and what is still missing."""
    return await workflows.detail(session, channel_id)


@router.put("/channels/{channel_id}/setup", response_model=WorkflowChannelDetail)
async def workflow_save_setup(channel_id: uuid.UUID, body: WorkflowSetupBody, session: DbSession, actor: MarketingAdmin) -> WorkflowChannelDetail:
    """Save what was sent of the channel's setup (piece, AI-answers and community-answer channels). Other kinds are refused until their module is built. Sends and posts nothing."""
    await workflows.save_setup(session, actor.user_id, channel_id, body)
    await session.commit()
    return await workflows.detail(session, channel_id)


@router.put("/channels/{channel_id}/new-flow", response_model=WorkflowChannelDetail)
async def workflow_new_flow(channel_id: uuid.UUID, body: WorkflowNewFlowBody, session: DbSession, actor: MarketingCeo) -> WorkflowChannelDetail:
    """CEO only (a named marketing admin gets a 403): switch the channel's new flag on or off (off by default). Only the flag is stored: nothing reads it yet, so no screen or schedule changes."""
    await workflows.set_new_flow(session, actor.user_id, channel_id, body.on)
    await session.commit()
    return await workflows.detail(session, channel_id)


@router.get("/channels/{channel_id}/template", response_model=ChannelTemplateView)
async def workflow_template(channel_id: uuid.UUID, session: DbSession, actor: MarketingAdmin) -> ChannelTemplateView:
    """The channel's sequence template: what is saved (or the type's defaults), the defaults and the choices for each list. Read only."""
    return await workflows.template_detail(session, channel_id)


@router.put("/channels/{channel_id}/template", response_model=ChannelTemplateView)
async def workflow_save_template(channel_id: uuid.UUID, body: ChannelTemplate, session: DbSession, actor: MarketingAdmin) -> ChannelTemplateView:
    """Save the channel's sequence template (owner, approvers, persona, motion, piece kind, rhythm, theme wording and the workflow steps) in its setup JSON. Piece-based types only. Starts nothing; the new flow reads it."""
    await workflows.save_template(session, actor.user_id, channel_id, body)
    await session.commit()
    return await workflows.template_detail(session, channel_id)


@router.put("/channels/{channel_id}/template/approval", response_model=ChannelTemplateView)
async def workflow_approve_template(channel_id: uuid.UUID, body: TemplateApprovalBody, session: DbSession, actor: MarketingAdmin) -> ChannelTemplateView:
    """Approve (or withdraw the approval of) this channel's saved setup. Raghav and the CEO. It records who and when; nothing is started."""
    await workflows.approve_template(session, actor.user_id, channel_id, body.approved)
    await session.commit()
    return await workflows.template_detail(session, channel_id)


@router.put("/channels/{channel_id}/template/agent-mode", response_model=ChannelTemplateView)
async def workflow_agent_mode(channel_id: uuid.UUID, body: AgentModeBody, session: DbSession, actor: MarketingAdmin) -> ChannelTemplateView:
    """The switch: test (the stub inside the CRM, a marketing admin) or live (the CEO only) (the agents for this kind of channel). Live is refused with the reason unless every agent has a ready Studio slot and the daily spend cap is above 0. Never automatic."""
    if body.mode == "live":
        require_ceo(actor, "Only the CEO plugs in live agents.")  # test stays a marketing admin's; live is the CEO's own gate, like switching a channel on
    await workflows_agents.set_agent_mode(session, actor.user_id, channel_id, body.mode)
    await session.commit()
    return await workflows.template_detail(session, channel_id)
