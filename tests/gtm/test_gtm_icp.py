"""The rebuilt ICP scorer must give the legacy scorer's numbers for every kind of account."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services.icp_scorer import score_company
from gtm.modules.accounts.icp import Firmographics, score

ANALYST_STRONG = {
    "category": "HRIS and payroll",
    "core_focus": "System of record for workflow approvals and global rollout",
    "fit_type": "both",
    "revenue_funding": "$40M ARR",
    "classification": "target",
    "confidence": "high",
    "icp_fit_score": 9,
}

CASES = {
    "firmographics only": dict(employee_count=450, funding_stage="Series C", industry="SaaS"),
    "small, unfunded, no profile": dict(employee_count=12, industry="Retail"),
    "strong analyst, high confidence": dict(employee_count=800, profile={"analyst": ANALYST_STRONG}),
    "high confidence, not a target": dict(profile={"analyst": {**ANALYST_STRONG, "classification": "watch"}}),
    "medium confidence": dict(profile={"analyst": {**ANALYST_STRONG, "confidence": "medium", "icp_fit_score": 6}}),
    "low confidence, no fit score": dict(
        profile={"analyst": {"category": "Field service", "confidence": "low"}, "uploaded_signals": {"positive": [1, 2, 3]}},
    ),
    "analyst money from the ARR estimate": dict(arr_estimate=2_500_000.0, profile={"analyst": {"category": "Tax"}}),
    "fit score out of range is ignored": dict(profile={"analyst": {**ANALYST_STRONG, "icp_fit_score": 42}}),
    "empty analyst block": dict(employee_count=300, profile={"analyst": {}}),
}


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_scores_match_the_legacy_scorer(case):
    tech = ["Salesforce", "Workday"] if case.get("employee_count", 0) >= 300 else []
    facts = dict(
        employee_count=case.get("employee_count"),
        funding_stage=case.get("funding_stage"),
        industry=case.get("industry"),
        vertical=None,
        has_dap=False,
        arr_estimate=case.get("arr_estimate"),
    )
    legacy = SimpleNamespace(**facts, tech_stack=tech, enrichment_sources={"import": case.get("profile")})

    rebuilt = score(Firmographics(**facts, technologies=tuple(tech)), case.get("profile"))

    assert rebuilt == score_company(legacy)
