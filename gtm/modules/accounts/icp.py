"""ICP fit score, ported from app/services/icp_scorer.py with the same results.

Firmographics alone score accounts sourced through prospecting; accounts
imported with an analyst profile blend it in, weighted by the analyst's
confidence. Tiers: hot 75+, warm 50–74, monitor 25–49, cold below 25.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_ICP_KEYWORDS = (
    "hr", "human resource", "hcm", "people", "talent",
    "fintech", "finance", "banking", "insurance", "payment",
    "healthtech", "health", "medical", "pharma",
    "saas", "enterprise software", "software", "cloud",
    "payroll", "recruitment", "staffing",
    "technology", "information technology", "it services",
    "proptech", "legaltech", "procurement", "customer success",
)  # fmt: skip
_LATE_FUNDING = ("growth", "ipo", "public", "late stage", "private equity")
_EARLY_FUNDING = ("seed", "angel", "pre-seed")


_IN_SCOPE_CATEGORIES = (
    "erp", "hris", "payroll", "insuretech", "policy", "claims", "billing", "finance", "ap", "ar", "rcm",
    "monetization", "field service", "healthtech", "ehr", "emr", "construction", "tax", "plm", "cpq",
    "procurement", "s2p", "legal ops", "ediscovery", "customer success",
)  # fmt: skip
_COMPLEXITY = (
    "workflow", "rule", "approval", "multi", "rollout", "deployment", "configuration",
    "implementation", "partner", "sandbox", "integration", "migration", "global", "template",
)  # fmt: skip
_SYSTEM_OF_RECORD = ("system of record", "source of truth", "sor", "master data", "workflow")


@dataclass(frozen=True)
class Firmographics:
    employee_count: int | None = None
    funding_stage: str | None = None
    industry: str | None = None
    vertical: str | None = None
    has_dap: bool = False
    technologies: tuple[str, ...] = field(default_factory=tuple)
    arr_estimate: float | None = None


def _employee_points(count: int) -> int:
    if 201 <= count <= 1000:
        return 30
    if 1001 <= count <= 5000:
        return 28
    if count > 5000:
        return 24
    if 51 <= count <= 200:
        return 22
    if 11 <= count <= 50:
        return 10
    return 0


def _funding_points(stage: str) -> int:
    if re.search(r"series\s+([b-z])", stage) or any(s in stage for s in _LATE_FUNDING):
        return 25
    if "series a" in stage:
        return 18
    if any(s in stage for s in _EARLY_FUNDING):
        return 10
    return 4 if stage else 0


def _text(value: Any) -> str:
    return str(value or "").strip().lower()


def _firmographic(facts: Firmographics) -> int:
    industry = _text(facts.industry)
    vertical = _text(facts.vertical)
    combined = f"{industry} {vertical}"
    points = _employee_points(facts.employee_count or 0)
    points += _funding_points(_text(facts.funding_stage))
    points += 20 if facts.has_dap else 0
    if any(keyword in combined for keyword in _ICP_KEYWORDS):
        points += 15
    elif industry or vertical:
        points += 5
    points += 10 if facts.technologies else 0
    return min(points, 100)


def _analyst_points(analyst: dict[str, Any], import_profile: dict[str, Any], facts: Firmographics) -> int:
    """Fit from the analyst research uploaded with an import: domain, complexity, money, evidence."""
    category, core_focus = _text(analyst.get("category")), _text(analyst.get("core_focus"))
    fit_type, money = _text(analyst.get("fit_type")), _text(analyst.get("revenue_funding"))
    confidence = _text(analyst.get("confidence"))

    points = 28 if any(k in category for k in _IN_SCOPE_CATEGORIES) else 14 if category else 0
    points += 12 if any(k in core_focus for k in _SYSTEM_OF_RECORD) else 6 if core_focus else 0
    if fit_type == "both":
        points += 16
    elif fit_type in {"complex implementation", "system-of-record", "system of record"}:
        points += 12
    elif fit_type:
        points += 7
    points += min(sum(1 for k in _COMPLEXITY if k in core_focus), 4)
    if any(k in money for k in ("arr", "funding", "public", "revenue")):
        points += 16
    elif facts.arr_estimate or (facts.employee_count or 0) >= 200:
        points += 10
    elif money:
        points += 6
    points += 4 if _text(analyst.get("classification")) == "target" else 0
    signals = import_profile.get("uploaded_signals")
    positive = signals.get("positive", []) if isinstance(signals, dict) else []
    points += min(len(positive), 5) if isinstance(positive, list) else 0
    points += {"high": 10, "medium": 7, "low": 3}.get(confidence, 0)
    filled = ("category", "core_focus", "revenue_funding", "classification", "fit_type")
    points += min(sum(1 for key in filled if analyst.get(key)), 5)
    return min(points, 100)


def _analyst_fit(analyst: dict[str, Any]) -> float | None:
    try:
        parsed = float(analyst.get("icp_fit_score"))
    except (TypeError, ValueError):
        return None
    return parsed if 0 <= parsed <= 10 else None


def score(facts: Firmographics, import_profile: dict[str, Any] | None = None) -> tuple[int, str]:
    """Firmographic fit, blended with the analyst profile from an import when there is one."""
    total = _firmographic(facts)
    profile = import_profile if isinstance(import_profile, dict) else {}
    analyst = profile.get("analyst")
    if isinstance(analyst, dict) and analyst:
        uploaded = _analyst_points(analyst, profile, facts)
        fit = _analyst_fit(analyst)
        if fit is None:
            total = round(total * 0.45 + uploaded * 0.55)
        else:
            confidence = _text(analyst.get("confidence"))
            strong = confidence == "high" and fit >= 8 and _text(analyst.get("classification")) == "target"
            weights = (
                (0.65, 0.20, 0.15) if strong
                else (0.55, 0.30, 0.15) if confidence == "high"
                else (0.45, 0.35, 0.20) if confidence == "medium"
                else (0.35, 0.40, 0.25)
            )  # fmt: skip
            total = round(fit * 10 * weights[0] + uploaded * weights[1] + total * weights[2])
        total = min(total, 100)
    tier = "hot" if total >= 75 else "warm" if total >= 50 else "monitor" if total >= 25 else "cold"
    return total, tier
