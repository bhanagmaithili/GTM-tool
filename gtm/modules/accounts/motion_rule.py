"""The motion an account's own numbers imply (Rakesh, 19 Nov 2026), shared by the backfill tool and the accept paths.

M1: 500 or more employees and the money bar met (revenue or funding of $50M or more). Under 500 employees, or revenue known and under the bar: M2.
Never M4 (that is only from research). Nothing is looked up: a missing figure is a reason, not a guess.
"""
from __future__ import annotations

MONEY_BAR_USD = 50_000_000  # sourcing/derive.py MONEY_BAR_USD
M1_EMPLOYEES = 500


def from_numbers(employees: int | None, revenue_usd: float | None, funding_usd: float | None) -> tuple[str | None, str]:
    """(motion, why not): the motion when the figures settle it, else None and the reason in plain words."""
    bar_met = (revenue_usd is not None and revenue_usd >= MONEY_BAR_USD) or (funding_usd is not None and funding_usd >= MONEY_BAR_USD)
    if employees is None:
        return None, "No employee count, so M1 or M2 can't be told (the rule needs it)."
    if employees < M1_EMPLOYEES:
        return "M2", ""
    if bar_met:
        return "M1", ""
    if revenue_usd is not None:
        return "M2", ""
    return None, "500 or more employees but no revenue or funding figure found: a revenue lookup would settle it (a spend, needs Rakesh's word)."
