"""The ROI calculator's inputs and result on its lead (A9-2, 17 Nov 2026). Marketing side only: a partnership lead shows nothing here.

The form web-roi-form posts the calculator's inputs and result as extra fields; the website intake keeps every field it doesn't know in the lead's raw."""
from __future__ import annotations

from typing import Any

from gtm.modules.intake.schemas import CalculatorRow, LeadIn

FORM_KEY = "web-roi-form"
_NOT_CALCULATOR = frozenset(LeadIn.model_fields) | {"lead_type", "form_key", "website_capture", "linkedin_url"}
MAX_ROWS = 30


def rows_for(raw: dict[str, Any] | None, side: str | None) -> list[CalculatorRow] | None:
    """Label and value for each calculator field, in the order sent; None for any other lead."""
    if not raw or raw.get("form_key") != FORM_KEY or side == "partnership":
        return None
    found = [CalculatorRow(label=str(key)[:80], value=str(value)[:300]) for key, value in raw.items() if key not in _NOT_CALCULATOR and str(value).strip()]
    return found[:MAX_ROWS] or None
