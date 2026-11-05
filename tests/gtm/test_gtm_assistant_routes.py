"""Zippy's tools that read through a page's route, run the way a turn runs them and through to the database."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest

from gtm.modules.assistant import toolkit
from gtm.modules.assistant.chat import TOOLS
from gtm.modules.assistant.toolkit import ToolContext
from gtm.platform.auth import Actor
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for


def _ctx(session, rep) -> ToolContext:
    return ToolContext(session=session, actor=Actor(user_id=rep, email="rep@beacon.test", name="Rep", role="ae"), tz="UTC", thread_id=uuid.uuid4())


async def _use(ctx: ToolContext, tool: str, **tool_input):
    result, is_error, _ = await toolkit.run(TOOLS, tool, tool_input, ctx)
    assert not is_error, result
    return json.loads(result)


def _titles(meetings) -> list[str]:
    return [m["title"] for m in meetings]


async def _meeting(session, title, at, **columns):
    values = {
        "status": "scheduled", "meeting_type": "discovery", "manually_linked": False, "is_internal": False, "created_at": utc_now_naive(), "scheduled_at": at,
        "external_source": "google_calendar", "attendees": [{"email": "ana@prospect.example"}], **columns,
    }  # fmt: skip
    return await insert_row(session, "meetings", title=title, **values)


async def _calendar(session, rep):
    """A demo to come and an intro held on Acme, an internal planning call, a call with no account (hidden), and someone else's demo on Globex."""
    acme = await make_account(session, name="Acme")
    globex = await make_account(session, name="Globex", domain="globex.example")
    tomorrow = utc_now_naive() + timedelta(days=1)
    demo = await _meeting(session, "Acme demo", tomorrow, company_id=acme, owner_user_id=rep)
    await _meeting(session, "Acme intro", utc_now_naive() - timedelta(days=7), company_id=acme, owner_user_id=rep, status="completed")
    await _meeting(session, "Acme planning", tomorrow + timedelta(hours=1), company_id=acme, owner_user_id=rep, is_internal=True)
    await _meeting(session, "Acme catch-up", tomorrow, owner_user_id=rep)
    await _meeting(session, "Globex demo", tomorrow, company_id=globex, owner_user_id=await make_user(session), attendees=[{"email": "kim@globex.example"}])
    return demo


async def test_zippy_finds_a_meeting_by_name_coming_or_held_and_can_link_to_it(db_session):
    rep = await make_user(db_session)
    demo = await _calendar(db_session, rep)
    ctx = _ctx(db_session, rep)

    found = await _use(ctx, "find_records", query="Acme", types=["meeting"])

    # Soonest first, then what's been held. Internal calls can be found by name; what the meetings list hides can't.
    assert _titles(found["meetings"]) == ["Acme demo", "Acme planning", "Acme intro"]
    assert found["meetings"][0]["url"] == f"/meetings/{demo}" and found["meetings"][0]["account"] == "Acme"
    assert ctx.refs[f"/meetings/{demo}"] == {"type": "meeting", "id": str(demo), "label": "Acme demo"}


async def test_finding_across_every_record_type_includes_meetings(db_session):
    rep = await make_user(db_session)
    await _calendar(db_session, rep)

    found = await _use(_ctx(db_session, rep), "find_records", query="Acme")

    assert _titles(found["meetings"]) == ["Acme demo", "Acme planning", "Acme intro"] and [a["name"] for a in found["accounts"]] == ["Acme"]


@pytest.mark.parametrize(("view", "expected"), [("upcoming", ["Acme demo"]), ("past", ["Acme intro"])])
async def test_zippy_lists_the_meetings_the_page_lists(api, db_session, view, expected):
    rep = await make_user(db_session)
    await _calendar(db_session, rep)

    listed = await _use(_ctx(db_session, rep), "list_meetings", view=view, scope="team", query="Acme")

    page = (await api.get(f"/api/v2/meetings?view={view}&scope=team&q=Acme", headers=bearer(token_for(rep, "ae")))).json()
    assert _titles(listed["meetings"]) == expected == _titles(page["items"]) and listed["count"] == page["total"] == len(expected)


async def test_zippy_lists_my_meetings_unless_asked_for_the_teams(db_session):
    rep = await make_user(db_session)
    await _calendar(db_session, rep)
    ctx = _ctx(db_session, rep)

    assert _titles((await _use(ctx, "list_meetings"))["meetings"]) == ["Acme demo"]
    assert sorted(_titles((await _use(ctx, "list_meetings", scope="team"))["meetings"])) == ["Acme demo", "Globex demo"]


@pytest.mark.parametrize(("tool", "tool_input"), [
    ("my_day", {}), ("list_tasks", {}), ("marketing_report", {}), ("list_team", {}),
    *(("pipeline_report", {"report": report}) for report in ("forecast", "risks", "movement", "outcomes")),
])  # fmt: skip
async def test_the_other_tools_that_read_through_a_route_run(db_session, tool, tool_input):
    await _use(_ctx(db_session, await make_user(db_session)), tool, **tool_input)


async def test_zippy_reads_the_activity_on_any_record(db_session):
    account = await make_account(db_session, name="Acme")
    records = {"account": account, "prospect": await make_prospect(db_session, account), "deal": await make_deal(db_session, account)}
    ctx = _ctx(db_session, await make_user(db_session))

    for record_type, record in records.items():
        await _use(ctx, "get_timeline", record_type=record_type, record_id=str(record))
