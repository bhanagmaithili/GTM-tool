"""The audits the CRM knows how to run: Studio agents (ids from the Marketing agent; ids from the Marketing agent on 17 Nov for most of the new slots; a slot with none cannot run until an admin pastes one) and two CRM reports. "Load audits" adds the missing ones by key; it never overwrites an edit.

The motion each belongs to is a starting point an admin can change. Studio agent ids are not secrets (the key and secret are Settings → Integrations).
"""
from __future__ import annotations

KNOWN = (
    {"key": "site", "name": "Site audit", "agent_id": "6afa70727a5225503b498520", "mode": "FULL", "motion": "be-found", "kind": "studio", "slot": "marketing.audit.site", "schedule": "weekly", "day": 0},
    {"key": "capture", "name": "Capture audit", "agent_id": "6afa70b3fbfb1fdcab68c73c", "motion": "be-found", "kind": "studio", "slot": "marketing.audit.capture", "schedule": "before_event"},
    {"key": "recotap_signals", "name": "Recotap signal import", "agent_id": "6afa7135d5c71589e889656b", "motion": "abm", "kind": "studio", "slot": "marketing.abm.recotap_signals", "schedule": "daily"},
    {"key": "list_reconcile", "name": "ABM list reconcile", "agent_id": "6afa71627a5225503b4998f5", "motion": "abm", "kind": "studio", "slot": "marketing.abm.list_reconcile", "schedule": "weekly", "day": 0},
    {"key": "newsletter", "name": "Newsletter health", "agent_id": "6afa718e69a8d64bdb4bb4e2", "motion": "be-there", "kind": "studio"},
    {"key": "social", "name": "Social audit", "agent_id": "6ae9ae4455d39c87fad61575", "mode": "AUDIT", "motion": "be-there", "kind": "studio"},
    {"key": "links", "name": "Link tag audit", "agent_id": "6ae9ae0e89eff3b0256cbd9b", "mode": "LINK_TAG", "motion": "be-there", "kind": "studio"},
    # Added 17 Nov (X-7). Off until an admin switches each on; no Studio agent id yet.
    {"key": "ai_answers", "name": "AI answers (AEO) monitor", "motion": "be-found", "kind": "studio", "agent_id": "6ae9adcf5f4101052466dbf6", "slot": "marketing.audit.ai_answers", "schedule": "weekly", "day": 0, "off": True},
    {"key": "tier1_list", "name": "Tier 1 list audit", "motion": "abm", "kind": "studio", "agent_id": "6ae9ae9ae30e432f7147c080", "mode": "TIER_PLAN", "slot": "marketing.audit.tier1_list", "schedule": "weekly", "day": 0, "off": True},
    {"key": "community_scout", "name": "Community scout", "motion": "be-there", "kind": "studio", "agent_id": "6ae9ae9ee30e432f7147c10b", "slot": "marketing.community_scout", "schedule": "daily", "off": True},
    {"key": "answer_check", "name": "Community answer check", "motion": "be-there", "kind": "studio", "slot": "marketing.answer_check", "schedule": "daily", "off": True},  # W1: no Studio agent id yet; Mark answered asks for it, and a card says Not checked until it is on
    {"key": "claims", "name": "Claims audit", "motion": "advocacy", "kind": "studio", "mode": "CLAIMS", "agent_id": "6afcb4a944b20acaa04fe21b", "slot": "marketing.audit.claims", "schedule": "monthly", "off": True},
    {"key": "reference_pool", "name": "Reference pool audit", "motion": "advocacy", "kind": "crm_report", "slot": "marketing.audit.reference_pool", "schedule": "monthly", "off": True},  # R-129: exact date and count rules, computed in the CRM; no agent needed
    {"key": "expansion_triggers", "name": "Expansion triggers audit", "motion": "advocacy", "kind": "studio", "agent_id": "6ae9aec0e30e432f7147c5ee", "slot": "marketing.audit.expansion_triggers", "schedule": "weekly", "day": 0, "off": True},
    # Added 17 Nov from the Marketing agent's list of 22 (Studio agent ids not given yet for these; the Marketing agent names the agent and mode).
    {"key": "search_gaps", "name": "Search gap check", "motion": "be-found", "kind": "studio", "mode": "REFRESH", "slot": "marketing.audit.search_gaps", "schedule": "weekly", "day": 1, "off": True},  # Intent and Keyword Agent; Tuesday, after the CF-3 sync
    {"key": "live_page", "name": "Live page check", "motion": "be-found", "kind": "studio", "mode": "LIVE_CHECK", "slot": "marketing.audit.live_page", "schedule": "after_posted", "off": True},  # Publisher Agent; on every Posted piece (the publish flow calls trigger), owner the piece's channel owner
    {"key": "ads", "name": "Ads audit", "motion": "abm", "kind": "studio", "mode": "WEEKLY_REVIEW", "slot": "marketing.audit.ads", "schedule": "weekly", "day": 0, "off": True},  # Ads Agent
    {"key": "event_fit_score", "name": "Event account fit check", "motion": "events", "kind": "studio", "slot": "events.fit_score", "schedule": "after_import", "off": True},  # the Events agent calls trigger after each import and each new Proposed event
    {"key": "event_review", "name": "Post-event review", "motion": "events", "kind": "studio", "slot": "events.review", "schedule": "after_event", "off": True},  # the Events agent calls trigger when an event is Done plus 5 days
    {"key": "event_readiness", "name": "Event readiness report", "motion": "events", "kind": "crm_report", "slot": "events.readiness", "blocked_reason": "Report not built yet (E46-4, Events agent)"},
    # X-10 (17 Nov): claims on site pages is its own audit (the Site Audit agent), so each audit's findings close on their own run only; website sanity is the Marketing agent's Studio side.
    {"key": "claims_site", "name": "Claims audit, site pages", "motion": "advocacy", "kind": "studio", "mode": "CLAIMS_ONLY", "agent_id": "6afcb4a944b20acaa04fe21b", "slot": "marketing.audit.claims_site", "schedule": "monthly", "off": True},
    {"key": "website_sanity", "name": "Website sanity check", "motion": "be-found", "kind": "studio", "slot": "marketing.audit.website_sanity", "schedule": "weekly", "day": 0, "off": True},  # also after every Framer deploy (the publish flow calls trigger('after_deploy'))
    {"key": "assurance_schedule", "name": "Audits that did not run on schedule", "motion": "be-found", "kind": "crm_report", "slot": "marketing.audit.assurance_schedule", "schedule": "daily", "off": True},
    {"key": "tier1_propose", "name": "Propose Tier 1 changes", "motion": "abm", "kind": "studio", "mode": "PROPOSE", "slot": "marketing.abm.tier1_propose", "off": True},  # C25-1: run by a person from the hunt list, never on a schedule
    # Added 17 Nov (W2, A10-3). Off with the other slots; no Studio agent id yet, so it cannot run until an admin pastes one. Its slot/schedule/off keys are read by the X-7 slot seeding (origin/m3-x7-audit-slots).
    {"key": "listing_check", "name": "Directory listing live check", "motion": "be-there", "kind": "studio", "slot": "marketing.listing_check", "schedule": "weekly", "day": 0, "off": True},
    {"key": "abm_coverage", "name": "ABM coverage report", "motion": "abm", "kind": "crm_report"},
    {"key": "advocacy_ask_outcome", "name": "Advocacy ask outcome report", "motion": "advocacy", "kind": "crm_report", "blocked_reason": "Needs the ask log, which does not exist yet"},
)
