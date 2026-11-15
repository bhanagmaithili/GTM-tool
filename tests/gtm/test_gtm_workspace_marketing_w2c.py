"""Marketing workspace W2c: FAQ, library, target and the Zippy turn note by workspace (D3, D4).

Marketing never borrows Sales' FAQs, Data room or target; it says it has none yet.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from types import SimpleNamespace

import pytest

from gtm.modules.assistant import insights, plan_reads, prompt
from gtm.modules.assistant.toolkit import ToolContext
from gtm.modules.faq import service as faq
from gtm.platform import workspace
from gtm.platform.auth import Actor


@pytest.fixture(autouse=True)
def _back_to_sales():
    yield
    workspace._current.set(workspace.SALES)


def _ctx(ws: str, can=lambda _c: True) -> ToolContext:
    session = SimpleNamespace(info={})
    workspace.scope(session, ws)
    actor = Actor(user_id=uuid.uuid4(), email="m@beacon.test", name="M", role="marketing")
    return ToolContext(session=session, actor=actor, tz="UTC", thread_id=uuid.uuid4())  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_marketing_gets_no_faqs_and_the_query_never_runs():
    class Boom:
        info: dict = {}

        async def execute(self, *_a, **_k):
            raise AssertionError("Marketing must not read Sales' FAQs")

    assert await faq.for_generation(Boom(), workspace.MARKETING, "what does it cost") == []  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_the_library_search_is_empty_with_a_note_outside_sales():
    for ws in (workspace.PARTNER, workspace.MARKETING):
        found = await insights.search_library(_ctx(ws), insights.LibraryParams(query="deck"))
        assert found["items"] == [] and workspace.LABELS[ws] in found["note"]


@pytest.mark.asyncio
async def test_marketing_has_no_target_to_read():
    found = await plan_reads.get_attainment(_ctx(workspace.MARKETING), plan_reads.AttainmentParams())
    assert "no target of its own" in found["error"]


def test_the_turn_note_names_marketing_only_there():
    args = dict(name="M", role="marketing", now=datetime(2026, 11, 15, 9, 0), tz="UTC", page=None, playbook=None)
    for ws in workspace.WORKSPACES:
        workspace._current.set(ws)
        text = prompt.note(**args)
        assert (prompt.MARKETING_NOTE in text) == (ws == workspace.MARKETING)
        assert (prompt.PARTNER_NOTE in text) == (ws == workspace.PARTNER)
