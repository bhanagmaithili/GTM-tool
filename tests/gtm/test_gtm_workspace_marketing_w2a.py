"""Marketing workspace W2a: places that treated "not Partnerships" as Sales now say nothing or refuse for Marketing.

Each of these would, before, hand Marketing's work to a Sales agent, make a Sales deal, or crash on the third workspace value.
"""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from gtm.modules.dealcycle import meetings
from gtm.modules.notifications.schemas import RuleFilters
from gtm.modules.outreach import replies, settings as outreach_settings
from gtm.modules.prospect_runs import re_enrich
from gtm.platform import workspace
from gtm.platform.errors import Unprocessable
from gtm.platform.auth import Actor
from tests.gtm.factories import make_user


class _Session:
    """Just enough session to look up one enrollment."""

    def __init__(self, enrollment_workspace: str | None) -> None:
        self.info: dict = {}
        self._workspace = enrollment_workspace

    async def get(self, model, key):
        if self._workspace is None:
            return None
        return SimpleNamespace(workspace=self._workspace)


@pytest.mark.asyncio
async def test_a_marketing_replies_never_go_to_the_sales_reply_agent():
    assert "marketing" not in replies.REPLY_SLOTS
    assert await replies.reply_slot(_Session("marketing"), object()) is None  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_the_default_campaign_template_refuses_marketing_instead_of_crashing_or_borrowing_sales(db_session):
    user_id = await make_user(db_session, role="marketing_head")
    actor = Actor(user_id=user_id, email="m@example.com", name="M", role="marketing_head")
    workspace.scope(db_session, workspace.MARKETING)
    try:
        with pytest.raises(Unprocessable):
            await outreach_settings.default_sequence(db_session, actor)
    finally:
        workspace.scope(db_session, workspace.SALES)


def test_the_notification_rule_filter_accepts_every_workspace():
    for name in workspace.WORKSPACES:
        assert RuleFilters(workspace=name).workspace == name


@pytest.mark.asyncio
async def test_a_meeting_seen_from_marketing_never_makes_or_picks_a_deal():
    session = SimpleNamespace(info={})
    workspace.scope(session, workspace.MARKETING)
    try:
        row = SimpleNamespace(deal_id=None, company_id=None, title="Intro")
        assert await meetings._deal_for(session, row, [], datetime(2026, 11, 15)) is None  # type: ignore[arg-type]
    finally:
        workspace.scope(session, workspace.SALES)


@pytest.mark.asyncio
async def test_a_marketing_campaign_is_never_enriched_by_the_sales_workflow(db_session):
    assert await re_enrich._slot(db_session, workspace.MARKETING) is None
