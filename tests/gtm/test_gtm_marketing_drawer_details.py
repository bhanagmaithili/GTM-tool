"""The Marketing task drawer's Details in plain words (old stored descriptions too) through the Marketing endpoint only; the shared task endpoint and the stored text are unchanged."""
from __future__ import annotations

import re
import uuid

import pytest
from sqlalchemy import text

from gtm.modules.myday import marketing_words as words
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_my_day_fixes import H, NOW, URL, _person, _task

CODE = re.compile(r"\b(?!(?:Q|H)\d|FY|GA4|B2[BC]\b)[A-Z]{1,3}-?\d+(?:[.-]\d+)*\b|\bitems?\s+\d|\bsection\s+\d")
INTERNAL = re.compile(r"Type: task|Owner \(from the backlog\)|Source:")
OLD = [
    "Type: task\nOwner (from the backlog): Asha\nSource: D1 7.2 item 3\nDecisions on B1 6.1 items 1, 2 and 18 recorded in the plan",
    "Write the brief for Pillar pages (D1 3.3) and send it to Vinay\nSource: X-11",
    "Check the comparison page per E47-1 and A2-3 before Friday",
]


@pytest.fixture(autouse=True)
def _marketing(db_session):
    workspace.scope(db_session, workspace.MARKETING)
    yield
    workspace.scope(db_session, workspace.SALES)


async def _with(session, owner, description):
    tid = await _task(session, owner, "Old import", NOW)
    await session.execute(text("UPDATE tasks SET description=:d WHERE id=:i"), {"d": description, "i": tid})
    return tid


async def test_old_imported_descriptions_show_no_codes_or_bookkeeping_lines(api, db_session):
    me, headers = await _person(db_session)
    for old in OLD:
        tid = await _with(db_session, me, old)
        shown = (await api.get(f"{URL}/tasks/{tid}/details", headers=headers)).json()["details"]
        assert shown and not CODE.search(shown) and not INTERNAL.search(shown), shown
        assert (await db_session.execute(text("SELECT description FROM tasks WHERE id=:i"), {"i": tid})).scalar_one() == old  # the record keeps its raw text


async def test_nothing_readable_left_means_no_details(api, db_session):
    me, headers = await _person(db_session)
    for old in ("Type: task\nSource: D1 7.2 item 3", "B1 6.1 items 1, 2 and 18", None, "fyi D1 3.3"):
        tid = await _with(db_session, me, old)
        assert (await api.get(f"{URL}/tasks/{tid}/details", headers=headers)).json() == {"details": None, "title": "Old import"}


async def test_the_details_endpoint_is_marketing_only(api, db_session):
    me, headers = await _person(db_session)
    sales = await make_user(db_session, role="ae")
    tid = await _with(db_session, me, OLD[0])
    assert (await api.get(f"{URL}/tasks/{tid}/details", headers={**bearer(token_for(sales, "ae")), **H})).status_code == 403
    assert (await api.get(f"{URL}/tasks/{uuid.uuid4()}/details", headers=headers)).status_code == 404


async def test_the_shared_task_endpoint_still_returns_the_stored_text_and_no_new_field(api, db_session):
    me, headers = await _person(db_session)
    tid = await _with(db_session, me, OLD[0])
    got = (await api.get(f"/api/v2/tasks/{tid}", headers=headers)).json()
    assert got["description"] == OLD[0]
    assert not {"details", "details_plain"} & set(got)
    item = (await api.get(f"{URL}?tz=UTC", headers=headers)).json()["items"][0]
    assert not {"details", "details_plain"} & set(item)


def test_plain_details_rules():
    assert words.plain_details("Type: task\nOwner (from the backlog): Asha\nSource: D1 7.2 item 3\nFour facts exist.") == "Four facts exist."
    assert words.plain_details("Decisions on B1 6.1 items 1, 2 and 18 recorded") == "Decisions recorded"
    assert words.plain_details("Type: task") is None and words.plain_details(None) is None and words.plain_details("D1 3.3") is None
    assert words.plain_details("Line one is here\nSecond line about Q4 and GA4") == "Line one is here\nSecond line about Q4 and GA4"
