"""The Studio v2 workflows' input contract, as data (extract of the Marketing agent's handoff, 22 Nov: /data/handover/MKT-V2-INPUT-CONTRACT-22NOV.md). One Spec per workflow: its format word, the dotted paths that must be non-empty
before a call (the name of a missing one is what the run says: "Not sent to Studio: missing brief.angle"), and the top-level keys it may carry (nothing else is sent: a key the workflow does not list never leaves the CRM).
``crm_run_id`` is added by the sender on every call, so it is not built here. A ``legacy`` workflow (longform, checker, framer-packager) is unchanged in the contract: it keeps the CRM's existing payload."""
from __future__ import annotations

from dataclasses import dataclass

MAX_CHARS = 60_000  # Studio's input check refuses more ("input: too large (n characters, max 60000)")
BUDGET = 54_000  # what a payload may measure: room for crm_run_id, the sender's own keys and a little drift
BRIEF = ("brief.topic", "brief.reader", "brief.angle", "brief.call_to_action", "brief.proof_points")
SIGNED = ("approver.id", "approver.name", "approved_at", "utm_rules.motion")


@dataclass(frozen=True)
class Spec:
    name: str  # the Studio agent: the slot marketing.agent.<name>
    fmt: str | None
    required: tuple[str, ...]
    keys: tuple[str, ...] = ()  # the top-level keys it may carry
    legacy: bool = False


_DRAFT_KEYS = ("crm_run_id", "channel", "channel_type", "step", "format", "brief", "voice", "limits", "approved_facts", "client_permissions", "voice_style")
SPECS: dict[str, Spec] = {s.name: s for s in (
    Spec("social-drafter", "social", ("format", "channel", "approved_facts", *BRIEF), _DRAFT_KEYS),
    Spec("email-drafter", "email", ("format", "channel", "approved_facts", *BRIEF), _DRAFT_KEYS),
    Spec("script-drafter", "script", ("format", "channel", "approved_facts", *BRIEF), _DRAFT_KEYS),
    Spec("community-answer", "community", ("format", "channel", "approved_facts", "thread.title", "thread.body"), ("crm_run_id", "channel", "channel_type", "step", "format", "thread", "allow_links", "limits", "approved_facts", "client_permissions")),
    Spec("research", "research", ("format", "channel", "brief.topic", "brief.reader"), ("crm_run_id", "channel", "channel_type", "step", "format", "brief", "source_library", "seed_urls", "limits")),
    Spec("checker-short-formats", None, ("format", "channel", "piece.body_md", "approved_facts"), ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "brief", "approved_facts")),
    Spec("linkedin-packager", "social", ("format", "channel", "piece.title", "piece.body_md", "profile.id", "profile.name", "profile.type", *SIGNED), ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "profile", "approver", "approved_at", "cta", "utm_rules", "attachments")),
    Spec("internal-chat-packager", "social", ("format", "channel", "piece.title", "piece.body_md", "space.name", *SIGNED), ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "space", "approver", "approved_at", "cta", "utm_rules")),
    Spec("brevo-packager", "email", ("format", "channel", "piece.title", "piece.body_md", "email.subject", "email.preheader", "sender.name", "sender.email", *SIGNED), ("crm_run_id", "channel", "channel_type", "step", "format", "piece", "email", "sender", "list_ids", "approver", "approved_at", "cta", "utm_rules")),
    Spec("longform", None, ("format", "channel", "approved_facts"), legacy=True),
    Spec("checker", None, ("channel",), legacy=True),
    Spec("framer-packager", None, ("channel",), legacy=True),
)}
