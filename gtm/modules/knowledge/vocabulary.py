"""What kind of document a knowledge source is: a workspace picklist, so sales enablement can rename
and reorder kinds. The order is also the order the standing brief lists sources in when it runs out of
room, so the most important kinds go first."""
from __future__ import annotations

from gtm.platform.picklists import FieldMeta, register
from gtm.platform.picklists import PicklistOption as O

ENTITY = "knowledge"

KINDS = register(ENTITY, "kind", [
    O(value="sop", label="Sales process (SOP)"),
    O(value="qualification", label="Qualification & MEDDPICC"),
    O(value="comp_plan", label="Comp plan & targets"),
    O(value="training", label="Training"),
    O(value="icp", label="ICP & personas"),
    O(value="product", label="Product & pricing"),
    O(value="competitors", label="Competitors & battlecards"),
    O(value="objections", label="Objection handling"),
    O(value="case_studies", label="Case studies & proof points"),
    O(value="call_scripts", label="Call scripts"),
    O(value="email_style", label="Email style"),
    O(value="other", label="Other"),
], FieldMeta(title="Team knowledge kinds", description="What kind of document a team knowledge source is. The order sets which sources Zippy keeps in mind first when the standing brief runs out of room."))  # fmt: skip

AUDIENCES = ("everyone", "sdr", "ae", "leadership")
AUDIENCE_LABELS = {"everyone": "Everyone", "sdr": "SDRs", "ae": "AEs", "leadership": "Leadership"}
