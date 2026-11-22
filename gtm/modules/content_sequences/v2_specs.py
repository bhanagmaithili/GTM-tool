"""The Studio v2 workflows' input contract, as data (extract of the Marketing agent's handoff, 22 Nov: /data/handover/MKT-V2-INPUT-CONTRACT-22NOV.md). One Spec per workflow: its format word, the dotted paths that must be non-empty
before a call (the name of a missing one is what the run says: "Not sent to Studio: missing brief.angle"), and the top-level keys it may carry (nothing else is sent: a key the workflow does not list never leaves the CRM).
``crm_run_id`` is added by the sender on every call, so it is not built here. A ``legacy`` workflow (longform, checker, framer-packager) is unchanged in the contract: it keeps the CRM's existing payload."""
from __future__ import annotations

from dataclasses import dataclass

MAX_CHARS = 60_000  # Studio's input check refuses more ("input: too large (n characters, max 60000)")
# Each workflow's own input limit (Marketing agent's answers, 22 Nov: the double count of the body is fixed): 60 000 for the drafters, research and longform, 40 000 for the community answer and the LinkedIn / internal-chat packagers, 80 000 for the checkers, Brevo and Framer.
# A payload may measure its workflow's limit less MARGIN (room for crm_run_id and drift): ``budget_of``. ``BUDGET`` stays importable as the default for the 60 000 workflows.
DEFAULT_LIMIT = 40_000  # a workflow not listed is held to the lowest limit
LIMIT_OF = {"social-drafter": 60_000, "email-drafter": 60_000, "script-drafter": 60_000, "research": 60_000, "longform": 60_000, "community-answer": 40_000, "linkedin-packager": 40_000, "internal-chat-packager": 40_000,
            "brevo-packager": 80_000, "checker": 80_000, "checker-short-formats": 80_000, "framer-packager": 80_000}
MARGIN = 6_000
BUDGET = 54_000
BRIEF = ("brief.topic", "brief.reader", "brief.angle", "brief.call_to_action", "brief.proof_points")
SIGNED = ("approver.id", "approver.name", "approved_at", "utm_rules.motion")


@dataclass(frozen=True)
class Spec:
    name: str  # the Studio agent: the slot marketing.agent.<name>
    fmt: str | None
    required: tuple[str, ...]
    keys: tuple[str, ...] = ()  # the top-level keys it may carry
    legacy: bool = False
    cta_link: bool = False  # a packager: call-to-action words with no destination address are refused before the call
    limit: int = DEFAULT_LIMIT  # this workflow's own input limit in characters (the Marketing agent's contract); LIMIT_OF below gives every workflow's



# The contract of every v2 workflow, as data. A workflow only RUNS Live once its module registers a builder (v2_registry.register; v2_esk.py, v2_<name>.py): a spec with no builder refuses with the named reason. longform, checker and framer-packager keep the CRM's existing payload.
_DRAFT_KEYS = ("crm_run_id", "channel", "channel_type", "step", "format", "brief", "voice", "limits", "approved_facts", "client_permissions", "voice_style")
SPECS: dict[str, Spec] = {s.name: s for s in (
    Spec("email-drafter", "email", ("format", "channel", "approved_facts", *BRIEF), _DRAFT_KEYS),
    Spec("script-drafter", "script", ("format", "channel", "approved_facts", *BRIEF), _DRAFT_KEYS),
    Spec("community-answer", "community", ("format", "channel", "approved_facts", "thread.title", "thread.body"), ("crm_run_id", "channel", "channel_type", "step", "format", "thread", "allow_links", "limits", "approved_facts", "client_permissions")),
    Spec("research", "research", ("format", "channel", "brief.topic", "brief.reader"), ("crm_run_id", "channel", "channel_type", "step", "format", "brief", "source_library", "seed_urls", "limits")),
    Spec("linkedin-packager", "social", ("format", "channel", "piece.title", "piece.body_md", "profile.id", "profile.name", "profile.type", *SIGNED), ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "profile", "approver", "approved_at", "cta", "utm_rules", "attachments"), cta_link=True),
    Spec("brevo-packager", "email", ("format", "channel", "piece.title", "piece.body_md", "email.subject", "email.preheader", "sender.name", "sender.email", *SIGNED), ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "email", "sender", "list_ids", "approver", "approved_at", "cta", "utm_rules"), cta_link=True),
    Spec("checker", None, ("channel",), legacy=True),
)}


def budget_of(spec: Spec) -> int:
    """What an input for this workflow may measure: its own limit (``LIMIT_OF``, else the spec's) less MARGIN."""
    return LIMIT_OF.get(spec.name, spec.limit) - MARGIN
