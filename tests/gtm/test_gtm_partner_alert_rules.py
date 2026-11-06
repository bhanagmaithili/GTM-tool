"""An alert rule can be limited to one workspace's events (Partnerships batch 3, B4)."""
from __future__ import annotations

from types import SimpleNamespace

from gtm.modules.notifications.schemas import RuleFilters
from gtm.modules.notifications.service import matches


def _rule(**filters):
    return SimpleNamespace(filters=RuleFilters(**filters).model_dump(exclude_none=True))


def test_a_rule_with_no_workspace_takes_both_and_a_limited_one_takes_only_its_own():
    both, sales, partner = _rule(), _rule(workspace="sales"), _rule(workspace="partner")
    sales_event, partner_event = {"workspace": "sales"}, {"workspace": "partner"}
    assert matches(both, sales_event) and matches(both, partner_event)
    assert matches(sales, sales_event) and not matches(sales, partner_event)
    assert matches(partner, partner_event) and not matches(partner, sales_event)
