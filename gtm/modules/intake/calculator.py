"""The ROI calculator's inputs and result on its lead (A9-2, 17 Nov 2026). Marketing side only: a partnership lead shows nothing here.

The form web-roi-form posts the calculator's inputs and result as extra fields; the website intake keeps every field it doesn't know in the lead's raw."""
from __future__ import annotations

from typing import Any

from gtm.modules.intake import roi_model
from gtm.modules.intake.schemas import CalculatorRow, LeadIn

FORM_KEY = "web-roi-form"
_NOT_CALCULATOR = frozenset(LeadIn.model_fields) | {"lead_type", "form_key", "website_capture", "linkedin_url"}
MAX_ROWS = 30


def rows_for(raw: dict[str, Any] | None, side: str | None) -> list[CalculatorRow] | None:
    """What the person sent (inputs, in the order sent) and then the estimate the CRM works out from the four inputs; None for any other lead.
    A result field the sender supplies is dropped: the estimate is always ours. Results are marked (estimate); inputs that are missing or not numbers are named."""
    if not raw or raw.get("form_key") != FORM_KEY or side == "partnership":
        return None
    sent = [(str(key), value) for key, value in raw.items() if key not in _NOT_CALCULATOR and str(value).strip() and roi_model.squash(key) not in roi_model.RESULT_SQUASHED]
    found = [CalculatorRow(label=key[:80], value=str(value)[:300]) for key, value in sent]
    inputs = {k: value for key, value in sent if (k := roi_model.input_key(key))}
    work = roi_model.estimate(inputs)
    found += [CalculatorRow(label=label, value=value) for label, value in work.rows]
    if work.missing and (inputs or found):
        found.append(CalculatorRow(label="Not worked out", value="needs a number for: " + ", ".join(work.missing)))
    return found[:MAX_ROWS] or None
