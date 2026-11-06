"""Zippy follows the workspace it's asked in; Sales' answers stay as they were (Partnerships batch 5, A3)."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from gtm.modules.assistant import toolkit
from gtm.modules.assistant.chat import TOOLS
from gtm.modules.assistant.prompt import PARTNER_NOTE, note
from gtm.modules.assistant.toolkit import ToolContext
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row, make_account, make_user


def _ctx(session, user, role="ae") -> ToolContext:
    return ToolContext(session=session, actor=Actor(user_id=user, email="r@beacon.test", name="Rakesh", role=role), tz="UTC", thread_id=uuid.uuid4())


async def _use(ctx: ToolContext, tool: str, **tool_input):
    result, is_error, _ = await toolkit.run(TOOLS, tool, tool_input, ctx)
    assert not is_error, result
    return json.loads(result)


async def _meeting(session, title: str, ws: str, company):
    return await insert_row(
        session, "meetings", title=title, scheduled_at=utc_now_naive() + timedelta(days=1), status="scheduled", meeting_type="discovery", manually_linked=False, is_internal=False,
        created_at=utc_now_naive(), updated_at=utc_now_naive(), external_source="google_calendar", company_id=company, workspace=ws, attendees=[{"email": "x@zellis.com", "name": "X"}],
    )


async def test_attainment_in_partnerships_is_the_team_target_and_sales_keeps_its_own(db_session):
    me = await make_user(db_session, role="ceo", name="Rakesh", email="rakesh@beacon.li")
    sales = await _use(_ctx(db_session, me, "ceo"), "get_attainment")
    assert "quarter" in sales and "team" in sales and "target_usd" not in sales
    workspace.scope(db_session, workspace.PARTNER)
    partner = await _use(_ctx(db_session, me, "ceo"), "get_attainment")
    assert partner["workspace"] == "Partnerships" and partner["target_usd"] == 1_180_000 and partner["target_deals"] == 32


async def test_the_library_says_partnerships_has_none_and_sales_still_searches_it(db_session):
    me = await make_user(db_session, role="ceo", name="Rakesh", email="rakesh@beacon.li")
    assert "note" not in await _use(_ctx(db_session, me), "search_library", query="deck")
    workspace.scope(db_session, workspace.PARTNER)
    partner = await _use(_ctx(db_session, me), "search_library", query="deck")
    assert not partner.get("items") and "no library of its own" in partner["note"]


async def test_finding_meetings_stays_in_the_workspace_asked(db_session):
    me = await make_user(db_session, email="rep@beacon.test")
    zellis = await make_account(db_session, name="Zellis", domain="zellis.com")
    await _meeting(db_session, "Zellis intro (sales)", "sales", zellis)
    await _meeting(db_session, "Zellis partner intro", "partner", zellis)

    def titles(found) -> set[str]:
        return {m["title"] for m in found.get("meetings", [])}

    assert titles(await _use(_ctx(db_session, me), "find_meetings", company="Zellis", when="next")) == {"Zellis intro (sales)"}
    workspace.scope(db_session, workspace.PARTNER)
    found = titles(await _use(_ctx(db_session, me), "find_meetings", company="Zellis", when="next"))
    assert "Zellis partner intro" in found and "Zellis intro (sales)" not in found


def test_the_turn_note_names_partnerships_only_in_that_workspace():
    from datetime import datetime

    args = dict(name="Rakesh", role="ceo", now=datetime(2026, 11, 9, 9, 0), tz="UTC", page=None, playbook=None)
    token = workspace._current.set(workspace.SALES)
    try:
        assert PARTNER_NOTE not in note(**args)
        workspace._current.set(workspace.PARTNER)
        assert PARTNER_NOTE in note(**args)
    finally:
        workspace._current.reset(token)
