"""The ROI estimate, worked out by the CRM when a calculator lead arrives (17 Nov 2026). A native website form cannot carry browser-computed values, so it sends only the four inputs.

Every number that can change is in ``CONSTANTS`` below, and nowhere else. A result the sender supplies is never used: the estimate is always ours. Pure functions, nothing is stored or sent."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

CONSTANTS = {
    "hours_per_consultant_year": 1800,  # working hours per consultant per year
    "reduction": 0.40,  # the share of that time (and cost, and go-live weeks) the platform saves
    "platform_cost_usd": 150_000,  # the yearly platform fee the payback is measured against
    "min_payback_months": 1,
}

# the four inputs: key, the label the form sends, and the label spellings accepted (lower case, letters and digits only)
INPUTS = {
    "implementations": ("Implementations per year", ("implementationsperyear",)),
    "weeks": ("Avg implementation length (weeks)", ("avgimplementationlengthweeks", "averageimplementationlengthweeks")),
    "team": ("PS / implementation team size", ("psimplementationteamsize", "psteamsize", "implementationteamsize")),
    "cost": ("Avg loaded cost per consultant (USD/yr)", ("avgloadedcostperconsultantusdyr", "averageloadedcostperconsultantusdyr")),
}
RESULT_LABELS = ("Estimated hours saved per year", "Estimated annual saving (USD)", "Faster go-live (weeks)", "Payback (months)")
ESTIMATE = " (estimate)"
_NUMBER = re.compile(r"^\s*[$€£]?\s*(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(?:usd)?\s*$", re.IGNORECASE)


def squash(label: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(label).lower())


_BY_ALIAS = {alias: key for key, (_label, aliases) in INPUTS.items() for alias in aliases}
RESULT_SQUASHED = frozenset(squash(label) for label in RESULT_LABELS) | frozenset(squash(label + ESTIMATE) for label in RESULT_LABELS)


def input_key(label: object) -> str | None:
    return _BY_ALIAS.get(squash(label))


def parse_number(value: object) -> float | None:
    """'$1,200,000', '12,000', '7', 40 -> a positive finite number; anything else (blank, junk, zero, negative, NaN) -> None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        match = _NUMBER.match(str(value or ""))
        if not match:
            return None
        number = float(match.group(1).replace(",", ""))
    return number if math.isfinite(number) and number > 0 else None


@dataclass
class Estimate:
    rows: list[tuple[str, str]]  # (label, value) of every result that could be worked out
    missing: list[str]  # the input labels that were absent or not a usable number


def estimate(inputs: dict[str, object]) -> Estimate:
    """The four results from the inputs as sent (any key of INPUTS may be missing or messy)."""
    c = CONSTANTS
    got = {key: parse_number(inputs.get(key)) for key in INPUTS}
    rows: list[tuple[str, str]] = []
    team, cost, weeks = got["team"], got["cost"], got["weeks"]
    saving = team * cost * c["reduction"] if team and cost else None
    if team:
        rows.append((RESULT_LABELS[0], f"{team * c['hours_per_consultant_year'] * c['reduction']:,.0f}"))
    if saving:
        rows.append((RESULT_LABELS[1], f"{saving:,.0f}"))
    if weeks:
        rows.append((RESULT_LABELS[2], f"{weeks * c['reduction']:,.1f}"))
    if saving:
        rows.append((RESULT_LABELS[3], f"{max(c['min_payback_months'], c['platform_cost_usd'] / saving * 12):,.1f}"))
    needed = [INPUTS[key][0] for key in ("team", "cost", "weeks") if got[key] is None]
    return Estimate(rows=[(label, value + ESTIMATE) for label, value in rows], missing=needed)
