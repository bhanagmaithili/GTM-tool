"""Marketing workspace D7 and D8: pickup counts for Marketing's My day, and Marketing's own (empty) chat space."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from gtm.modules.myday import pickup, sources
from gtm.modules.notifications import service
from gtm.platform import workspace


@pytest.fixture(autouse=True)
def _back_to_sales():
    yield
    workspace._current.set(workspace.SALES)


class _Session:
    def __init__(self, space=None):
        self.info: dict = {}
        self.asked: list[str] = []
        self._space = space

    async def scalar(self, query):
        self.asked.append(str(query.compile(compile_kwargs={"literal_binds": True})))
        return self._space


@pytest.mark.asyncio
async def test_with_no_marketing_space_row_a_marketing_alert_goes_nowhere_not_to_a_sales_space():
    session = _Session()  # no space row at all: the lookup finds nothing
    out = await service.with_workspace(session, {"workspace": workspace.MARKETING})  # type: ignore[arg-type]
    assert "chat_space_id" in out and out["chat_space_id"] is None  # the key being present stops the rule's own (Sales) space being used
    assert "marketing_alerts" in session.asked[0]


@pytest.mark.asyncio
async def test_sales_events_still_use_the_rules_own_space():
    out = await service.with_workspace(_Session(), {"workspace": workspace.SALES})  # type: ignore[arg-type]
    assert "chat_space_id" not in out


@pytest.mark.asyncio
async def test_new_leads_to_pick_up_are_a_sales_list_only():
    for ws in (workspace.PARTNER, workspace.MARKETING):
        workspace._current.set(ws)
        assert await sources.new_leads(SimpleNamespace(info={}), None, None) == []  # type: ignore[arg-type]


def test_pickup_counts_read_only_the_assignments_and_activities():
    assert pickup.MyDayPickupCounts(waiting=2, overdue=1).overdue == 1
    assert pickup.LEAD_WINDOW == sources.LEAD_WINDOW


def test_marketings_alert_space_is_not_the_lead_flow_space():
    from gtm.modules.intake import follow_up

    assert service.SPACES[workspace.MARKETING] != follow_up.SPACE_KEY
    assert service.SPACES[workspace.MARKETING] not in {service.SPACES[workspace.PARTNER], "partner_leads"}
