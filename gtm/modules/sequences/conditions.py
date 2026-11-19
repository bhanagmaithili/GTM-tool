"""A step's own "only if" (has a phone, has LinkedIn, connected or not), and where it is honoured on a LinkedIn step (E47-4)."""

from __future__ import annotations

from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import SequenceRecord, StepRecord
from gtm.modules.sequences.vocabulary import LINKEDIN_CONNECTED


def condition_holds(step: StepRecord, contact: ProspectRecord) -> bool:
    match step.condition:
        case "has_phone":
            return bool((contact.phone or "").strip()) and (contact.phone_status or "unknown") != "invalid"  # a number a rep marked wrong is no number (R3.3)
        case "has_linkedin":
            return bool((contact.linkedin_url or "").strip())
        case "linkedin_connected":
            return (contact.linkedin_status or "").lower() in LINKEDIN_CONNECTED
        case "no_linkedin_connection":
            return (contact.linkedin_status or "").lower() not in LINKEDIN_CONNECTED
    return True


def own_condition_false(step: StepRecord, sequence: SequenceRecord | None, contact: ProspectRecord | None) -> bool:
    """E47-4: a LinkedIn step's own "only if" that is false skips it, in Marketing sequences only (Sales and Partnerships keep deciding LinkedIn steps by what is known of the connection)."""
    return step.kind == "linkedin" and sequence is not None and sequence.workspace == "marketing" and contact is not None and not condition_holds(step, contact)
