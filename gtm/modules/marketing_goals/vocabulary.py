"""The lists on the Add a goal and Change a target forms (spec section 6), in code so the API and the page offer exactly the same options."""
from __future__ import annotations

LEVELS = ("motion", "category", "channel")
# The spec's seven categories (the channel registry computes each channel's category from the same list).
CATEGORIES = ("Content", "Organic and AEO", "Customer programs", "Partners and PR", "Demand gen", "ABM", "Events")
METRICS: dict[str, str] = {
    "organic_sessions": "Organic sessions",
    "search_impressions": "Search impressions",
    "ai_answer_citations": "AI-answer citations (% of prompts)",
    "demo_page_visits": "Demo-page visits from content",
    "engagement_rate": "Engagement rate",
    "newsletter_subscribers": "Newsletter subscribers",
    "email_click_rate": "Email click rate",
    "event_registrations": "Event registrations",
    "tier1_accounts_engaged": "Tier 1 accounts engaged",
    "case_studies_live": "Case studies live",
    "listings_live": "Listings live",
    "reviews_collected": "Reviews collected",
    "open_audit_findings": "Open audit findings",
    "qualified_leads": "Qualified leads from the channel",
    "cost_per_lead": "Cost per lead",
    "meetings": "Meetings from the channel",
}
MEASURED = ("week", "month", "quarter", "date")
MEASURED_LABEL = {"week": "Each week", "month": "Each month", "quarter": "Each quarter", "date": "By a date"}
EFFECTIVE = ("period_start", "today", "date")  # Start of the current period | Today | A date I choose
EFFECTIVE_LABEL = {"period_start": "Start of the current period", "today": "Today", "date": "A date I choose"}
RED_BELOW, ORANGE_BELOW = 50.0, 75.0
