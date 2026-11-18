"""A piece approved BEFORE its tool slot was switched on has no tool row and no button. 'Create the draft now' starts it once, the same way approval does, for its author or an admin, and never twice."""
from __future__ import annotations

import uuid

from gtm.modules.content import tool_publish_flow as flow
from gtm.modules.content.tool_publish_api import _create
from gtm.modules.content.tool_publish_registry import ADAPTERS
from tests.gtm.test_gtm_tool_publish_brevo import FAKE, SLOT, _approved, _marketer, _on, _row, _view  # noqa: F401
from tests.gtm.test_gtm_tool_publish_brevo import _brevo  # noqa: F401  (the autouse fake Brevo)


async def _press(api, pid, headers):
    return await api.post(f"/api/v2/content-pieces/{pid}/tool-publish/create", headers=headers)


async def test_a_piece_approved_before_the_slot_was_on_gets_a_create_button_and_one_draft(api, db_session):
    pid, mine = await _approved(api, db_session)  # approved while the slot is still off: nothing was made
    assert (await _row(db_session, pid)) is None and FAKE.drafts == []
    await _on(api, db_session)
    view = await _view(api, pid, mine)
    assert (view["on"], view["state"], [a["name"] for a in view["actions"]]) == (True, "none", ["create"])
    assert view["actions"][0]["label"] == "Create the draft now" and "Nothing is posted or sent" in view["actions"][0]["confirm"]
    assert (await _press(api, pid, mine)).status_code == 200
    assert len(FAKE.drafts) == 1 and (await _view(api, pid, mine))["state"] == "staged"
    assert (await _press(api, pid, mine)).status_code == 409  # a second press: nothing to create
    assert len(FAKE.drafts) == 1
    assert "create" not in [a["name"] for a in (await _view(api, pid, mine))["actions"]]


async def test_only_its_author_or_an_admin_sees_and_presses_it(api, db_session):
    pid, mine = await _approved(api, db_session)
    await _on(api, db_session)
    _, other = await _marketer(db_session)
    _, admin = await _marketer(db_session, "admin")
    assert [a["name"] for a in (await _view(api, pid, other))["actions"]] == []
    assert (await _press(api, pid, other)).status_code in (403, 409)
    assert [a["name"] for a in (await _view(api, pid, admin))["actions"]] == ["create"]
    assert FAKE.drafts == []


async def test_with_what_the_tool_needs_missing_it_says_so_plainly_and_makes_nothing(api, db_session):
    pid, mine = await _approved(api, db_session)
    await _on(api, db_session, list_id=None)  # the slot has no Brevo list
    assert (await _press(api, pid, mine)).status_code == 200
    view = await _view(api, pid, mine)
    assert (view["state"], FAKE.drafts) == ("failed", [])
    assert "needs to set the Brevo list" in view["note"]
    assert [a["name"] for a in view["actions"]] == ["retry"]  # the existing Try again takes it from here


async def test_the_button_is_worded_by_what_it_starts():
    assert _create(ADAPTERS["marketing.email_publish"]).label == "Create the draft now"
    ready = [a for a in ADAPTERS.values() if a.first_state == "ready"]
    assert ready and all(_create(a).label == "Make it ready to post" for a in ready)  # a tool where a person clicks later (LinkedIn)
    assert uuid and flow
