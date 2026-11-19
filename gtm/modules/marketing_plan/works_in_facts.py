"""Whether the place a channel's owner works in exists in the CRM, worked out from facts a test checks (the 'owner works in' column on every channel table).

Each place (a key of vocabulary.WORKS_IN) lists what it is made of: a backend module, an API route and a frontend file. The status is read from the modules at run time:
every module importable -> 'exists', some -> 'partly', none -> 'needs build'. The test (test_gtm_marketing_control_works_in.py) asserts every place has facts, that each
route is mounted and each frontend file is there, so a release that removes a page breaks a test, and a place that gains a page needs its entry added here (the test names it).
"""
from __future__ import annotations

from dataclasses import dataclass
from importlib.util import find_spec


@dataclass(frozen=True)
class Fact:
    what: str  # in plain words: what a person can do there
    module: str  # backend module that does it
    route: str  # an API path that must be mounted (tested)
    frontend: str  # a file in the app the person uses (tested, repo-relative)


FACTS: dict[str, tuple[Fact, ...]] = {
    "content_sequence": (Fact("Sequences tab: templates, steps and the chain for a content item", "gtm.modules.content_sequences", "/api/v2/content-sequences", "frontend/src/features/marketing/sequences/SequencesPage.tsx"),),
    "review_send": (Fact("Review and send: the content item's review, approval and publish steps", "gtm.modules.content", "/api/v2/content-pieces", "frontend/src/features/marketing/review/PieceDetail.tsx"),),
    "my_day": (Fact("My day: the ranked list of what is yours today, with Marketing's own list", "gtm.modules.myday", "/api/v2/my-day", "frontend/src/features/marketing/MarketingMyDayPage.tsx"),),
    "email_sequences": (Fact("CRM email sequences and the outreach that sends them", "gtm.modules.sequences", "/api/v2/sequences", "frontend/src/features/sequences"),
                        Fact("Outreach tick that sends the due steps", "gtm.modules.outreach", "/api/v2/outreach", "frontend/src/features/outreach")),
    "events_checklist": (Fact("Events checklist: generated per event, owner and due date, overdue alert, tasks on My day when switched on", "gtm.modules.events.checklist", "/api/v2/events/{event_id}/checklist", "frontend/src/features/events/ChecklistPanel.tsx"),),
    "inbound": (Fact("Marketing inbound: website and feed leads, source and routing", "gtm.modules.intake", "/api/v2/intake", "frontend/src/features/intake"),),
    "outside": (Fact("Google sync (GA4, Search Console) writes the weekly numbers", "gtm.modules.google_sync", "/api/v2/marketing/control/google-sync", "frontend/src/features/controlpanel/MetricsImport.tsx"),
                Fact("Tool connections (G2, ads, LinkedIn, BeaconTrack, Brevo and others) pull numbers in", "gtm.modules.tool_sync", "/api/v2/marketing/tools", "frontend/src/features/marketing/toolpublish")),
    "signals": (Fact("Intent signals Marketing triages", "gtm.modules.intent", "/api/v2/intent", "frontend/src/features/intent"),),
}


def _present(module: str) -> bool:
    try:
        return find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def status_of(key: str) -> str | None:
    facts = FACTS.get(key)
    if not facts:
        return None
    here = [_present(f.module) for f in facts]
    return "exists" if all(here) else "partly" if any(here) else "needs_build"


def statuses() -> dict[str, str]:
    return {k: status_of(k) or "needs_build" for k in FACTS}
