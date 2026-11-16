"""The audits the CRM knows how to run: Studio agents (ids from the Marketing agent; none yet for the 17 Nov slots below, so they cannot run until an admin pastes one) and two CRM reports. "Load audits" adds the missing ones by key; it never overwrites an edit.

The motion each belongs to is a starting point an admin can change. Studio agent ids are not secrets (the key and secret are Settings → Integrations).
"""
from __future__ import annotations

KNOWN = (
    {"key": "site", "name": "Site audit", "agent_id": "6afa70727a5225503b498520", "motion": "be-found", "kind": "studio", "slot": "marketing.audit.site", "schedule": "weekly", "day": 0},
    {"key": "capture", "name": "Capture audit", "agent_id": "6afa70b3fbfb1fdcab68c73c", "motion": "be-found", "kind": "studio", "slot": "marketing.audit.capture", "schedule": "before_event"},
    {"key": "recotap_signals", "name": "Recotap signal import", "agent_id": "6afa7135d5c71589e889656b", "motion": "abm", "kind": "studio", "slot": "marketing.abm.recotap_signals", "schedule": "daily"},
    {"key": "list_reconcile", "name": "ABM list reconcile", "agent_id": "6afa71627a5225503b4998f5", "motion": "abm", "kind": "studio", "slot": "marketing.abm.list_reconcile", "schedule": "weekly", "day": 0},
    {"key": "newsletter", "name": "Newsletter health", "agent_id": "6afa718e69a8d64bdb4bb4e2", "motion": "be-there", "kind": "studio"},
    {"key": "social", "name": "Social audit", "agent_id": "6ae9ae4455d39c87fad61575", "mode": "AUDIT", "motion": "be-there", "kind": "studio"},
    {"key": "links", "name": "Link tag audit", "agent_id": "6ae9ae0e89eff3b0256cbd9b", "mode": "LINK TAG", "motion": "be-there", "kind": "studio"},
    # Added 17 Nov (X-7). Off until an admin switches each on; no Studio agent id yet.
    {"key": "ai_answers", "name": "AI answers (AEO) monitor", "motion": "be-found", "kind": "studio", "slot": "marketing.audit.ai_answers", "schedule": "weekly", "day": 0, "off": True},
    {"key": "tier1_list", "name": "Tier 1 list audit", "motion": "abm", "kind": "studio", "slot": "marketing.audit.tier1_list", "schedule": "weekly", "day": 0, "off": True},
    {"key": "community_scout", "name": "Community scout", "motion": "be-there", "kind": "studio", "slot": "marketing.community_scout", "schedule": "daily", "off": True},
    {"key": "claims", "name": "Claims audit", "motion": "advocacy", "kind": "studio", "slot": "marketing.audit.claims", "schedule": "monthly", "off": True},
    {"key": "reference_pool", "name": "Reference pool audit", "motion": "advocacy", "kind": "studio", "slot": "marketing.audit.reference_pool", "schedule": "monthly", "off": True},
    {"key": "expansion_triggers", "name": "Expansion triggers audit", "motion": "advocacy", "kind": "studio", "slot": "marketing.audit.expansion_triggers", "schedule": "weekly", "day": 0, "off": True},
    {"key": "tier1_propose", "name": "Propose Tier 1 changes", "motion": "abm", "kind": "studio", "mode": "PROPOSE", "slot": "marketing.abm.tier1_propose", "off": True},  # C25-1: run by a person from the hunt list, never on a schedule
    {"key": "abm_coverage", "name": "ABM coverage report", "motion": "abm", "kind": "crm_report"},
    {"key": "advocacy_ask_outcome", "name": "Advocacy ask outcome report", "motion": "advocacy", "kind": "crm_report", "blocked_reason": "Needs the ask log, which does not exist yet"},
)
