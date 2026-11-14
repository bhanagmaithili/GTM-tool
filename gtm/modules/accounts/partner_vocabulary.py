"""Partnerships' tags (spec 46.4a): on partner accounts and partner deals, filterable, and never required for a stage move.

They're a discovery phase, so anyone working in Partnerships may change the lists (Rakesh's answer f), in Settings > Fields
& options > Partnerships. Resetting a list to these defaults stays with admins.
"""
from __future__ import annotations

from gtm.platform.picklists import FieldMeta, register
from gtm.platform.picklists import PicklistOption as O
from gtm.platform.workspace import CAPABILITY

ENTITY = "partner"
PARTNER_ROLES = ("sourced", "influenced", "co_sell")
# A partner account's status (Rakesh's call via the CRM Agent, 6 Nov): the sales ones that make sense. Not a fit and Do not contact stop partner outreach and
# leave the working lists; nothing but a person on that account changes them. An empty status is Active.
ACTIVE, NOT_A_FIT, DND = "active", "not_a_fit", "dnd"
STATUSES: dict[str, str] = {ACTIVE: "Active", NOT_A_FIT: "Not a fit", DND: "Do not contact"}
STOPPED = (NOT_A_FIT, DND)
# An account that moved to Sales (A9b, 15 Nov): its partner row is closed and kept as history. It is not a status a person picks, so STATUSES leaves it out, and no
# Partnerships list, count or derivation reads a closed row (partner_only.py: ``open_row``).
MOVED_TO_SALES = "moved_to_sales"
MOVED_LABEL = "Moved to Sales"
REASON_MIN = 5


def _meta(title: str, description: str) -> FieldMeta:
    return FieldMeta(title=title, description=description, values_from_label=True, edit_capability=CAPABILITY)


PARTNER_TYPES = register(ENTITY, "partner_type", [
    O(value="Hyperscaler", label="Hyperscaler"),
    O(value="GSI", label="GSI", hint="Global SI, large"),
    O(value="BSI", label="BSI", hint="Boutique SI"),
    O(value="ISV", label="ISV"),
    O(value="Solution partner", label="Solution partner"),
], _meta("Partner type", "What kind of partner it is. A partner can be more than one."))  # fmt: skip

SOURCES = register(ENTITY, "source", [
    O(value=value, label=value) for value in (
        "Hyperscaler (AWS, Azure, GCP)", "Platform partner directory", "Platform vendor intro", "Investor intro", "Existing client",
        "Referral", "Event", "Inbound", "Outbound (Beacon sourced)", "Founder network", "Other",
    )
], _meta("Partner source", "Where the partner came from."))  # fmt: skip

PLATFORMS = register(ENTITY, "platforms", [
    O(value=value, label=value) for value in ("SAP", "Salesforce", "Workday", "ServiceNow", "Oracle/NetSuite", "Dynamics", "Other")
], _meta("Platforms and practices", "The platforms the partner implements. A partner can have more than one."))  # fmt: skip

MOTIONS = register(ENTITY, "motion", [
    O(value="M3", label="M3"), O(value="M5", label="M5"), O(value="Not decided", label="Not decided"),
], _meta("Partner motion", "Which partner motion it fits."))  # fmt: skip

TIERS = register(ENTITY, "tier", [
    O(value="A", label="A"), O(value="B", label="B"), O(value="C", label="C"),
], _meta("Partner tier", "How important the partner is."))  # fmt: skip
