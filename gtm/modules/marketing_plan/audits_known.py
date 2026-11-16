"""The audits the CRM knows how to run today: seven Studio agents (ids from the Marketing agent) and two CRM reports. "Load audits" adds the missing ones by key; it never overwrites an edit.

The motion each belongs to is a starting point an admin can change. Studio agent ids are not secrets (the key and secret are Settings → Integrations).
"""
from __future__ import annotations

KNOWN = (
    {"key": "site", "name": "Site audit", "agent_id": "6afa70727a5225503b498520", "motion": "be-found", "kind": "studio"},
    {"key": "capture", "name": "Capture audit", "agent_id": "6afa70b3fbfb1fdcab68c73c", "motion": "be-found", "kind": "studio"},
    {"key": "recotap_signals", "name": "Recotap signal import", "agent_id": "6afa7135d5c71589e889656b", "motion": "abm", "kind": "studio"},
    {"key": "list_reconcile", "name": "ABM list reconcile", "agent_id": "6afa71627a5225503b4998f5", "motion": "abm", "kind": "studio"},
    {"key": "newsletter", "name": "Newsletter health", "agent_id": "6afa718e69a8d64bdb4bb4e2", "motion": "be-there", "kind": "studio"},
    {"key": "social", "name": "Social audit", "agent_id": "6ae9ae4455d39c87fad61575", "mode": "AUDIT", "motion": "be-there", "kind": "studio"},
    {"key": "links", "name": "Link tag audit", "agent_id": "6ae9ae0e89eff3b0256cbd9b", "mode": "LINK TAG", "motion": "be-there", "kind": "studio"},
    {"key": "abm_coverage", "name": "ABM coverage report", "motion": "abm", "kind": "crm_report"},
    {"key": "advocacy_ask_outcome", "name": "Advocacy ask outcome report", "motion": "advocacy", "kind": "crm_report", "blocked_reason": "Needs the ask log, which does not exist yet"},
)
