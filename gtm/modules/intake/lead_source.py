"""Lead source by landing page (D39-4, 17 Nov 2026): a demo request that came from a case-study page is 'Case study readers who ask for a demo'."""
from __future__ import annotations

from urllib.parse import urlsplit

CASE_STUDY_SOURCE = "Case study readers who ask for a demo"
CASE_STUDY_PATHS = ("/case-study/", "/highradius-casestudy")


def case_study_page(url: str | None) -> bool:
    """/case-study/* or /highradius-casestudy, on any host; a bare path counts too. Never raises."""
    try:
        path = (urlsplit((url or "").strip()).path or "").lower()
    except ValueError:
        return False
    return path.startswith(CASE_STUDY_PATHS[0]) or path.rstrip("/") == "/case-study" or path.startswith(CASE_STUDY_PATHS[1])


def source_for(lead_type: str | None, landing_page_url: str | None) -> str | None:
    return CASE_STUDY_SOURCE if lead_type == "demo_request" and case_study_page(landing_page_url) else None
