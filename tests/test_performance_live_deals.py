"""Guard: numbers on the analytics Pipeline and Funnel views count what their lists show.

Red alerts and the two deal-size buckets used to count soft-deleted and
prospect-pipeline deals, so a tile could show a deal its list (and the board)
never would; the stage drill-down compared the raw "unassigned" option to
normalized values, so it matched nothing; and the Spilled Pipeline bar counted
deals created straight into an exit stage, which the list it opens leaves out.
Source-level, like test_analytics_deal_scoping.py: there is no database in this suite.
"""
from __future__ import annotations

import ast
import pathlib
import unittest

PERFORMANCE = pathlib.Path(__file__).resolve().parents[1] / "app" / "api" / "v1" / "endpoints" / "performance.py"
LIVE = {"Deal.pipeline_type", "Deal.deleted_at"}


def _names(node: ast.AST) -> set[str]:
    return {f"{sub.value.id}.{sub.attr}" for sub in ast.walk(node) if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name)} | {
        sub.id for sub in ast.walk(node) if isinstance(sub, ast.Name)
    }


def _function(name: str) -> ast.AsyncFunctionDef:
    tree = ast.parse(PERFORMANCE.read_text())
    return next(node for node in ast.walk(tree) if isinstance(node, ast.AsyncFunctionDef) and node.name == name)


def _wheres(function: ast.AST) -> list[set[str]]:
    return [
        set().union(*(_names(arg) for arg in node.args))
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "where"
    ]


class LiveDealsTest(unittest.TestCase):
    def test_red_alerts_read_live_deals(self) -> None:
        alerts = [names for names in _wheres(_function("get_deal_health")) if "_all_alert_stages" in names]
        self.assertEqual(len(alerts), 1)
        self.assertLessEqual(LIVE, alerts[0])

    def test_deal_size_buckets_read_live_deals(self) -> None:
        blocks = [names for names in _wheres(_function("get_pipeline_buckets")) if names & {"_LATE_STAGE_STAGES", "_ALL_ACTIVE_STAGES"}]
        self.assertEqual(len(blocks), 2)
        for names in blocks:
            self.assertLessEqual(LIVE, names)

    def test_stage_drilldown_normalizes_the_geography_filter(self) -> None:
        function = _function("get_pipeline_stage_deals")
        comprehensions = [node for node in ast.walk(function) if isinstance(node, ast.SetComp) and "geography" in _names(node.generators[0].iter)]
        self.assertEqual(len(comprehensions), 1)
        self.assertIn("_normalize_geography_key", _names(comprehensions[0].elt))

    def test_spilled_bar_counts_moves_out_of_the_pipeline_like_its_list(self) -> None:
        calls = [
            node for node in ast.walk(_function("get_funnel"))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "exit_stage_counts"
        ]  # fmt: skip
        self.assertEqual(len(calls), 1)
        self.assertEqual({kw.arg: ast.unparse(kw.value) for kw in calls[0].keywords}.get("from_stages"), "DEAL_STAGES")


if __name__ == "__main__":
    unittest.main()
