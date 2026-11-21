"""What each connection is, in code: its kind, what the CRM can do with it today and which channels use it. Status is never stored here; it is read from the existing records."""

from __future__ import annotations

from dataclasses import dataclass

CAPABILITIES = (("read", "Read data"), ("draft", "Create a draft"), ("schedule", "Schedule"), ("post", "Post"), ("live", "Detect that it is live"))

SOURCE, DESTINATION, ADS = "source", "destination", "ads"
GOOGLE_SEARCH, GOOGLE_ANALYTICS = "search_console", "ga4"  # two rows over the one Google sync record


@dataclass(frozen=True)
class Entry:
    key: str
    name: str
    kind: str
    can: tuple[str, ...]  # the capabilities available today
    channels: tuple[str, ...] = ()  # lower-case words in a plan channel's name
    account_field: str | None = None  # the ONE saved non-secret value shown as the account
    tool: str | None = None  # the tool_sync key; None for the Google rows


_PAGES = ("blog", "comparison", "pillar")

ENTRIES: tuple[Entry, ...] = (
    Entry(GOOGLE_SEARCH, "Search Console", SOURCE, ("read",), _PAGES),
    Entry(GOOGLE_ANALYTICS, "Google Analytics (GA4)", SOURCE, ("read",), _PAGES),
    Entry("beacontrack", "BeaconTrack (AI answers)", SOURCE, ("read",), ("ai answers", "aeo"), "project_url", "beacontrack"),
    Entry("g2", "G2 (reviews)", SOURCE, ("read",), ("g2", "review"), "product_id", "g2"),
    Entry("reddit_api", "Reddit (community reading)", SOURCE, ("read",), ("reddit", "communit"), None, "reddit_api"),
    Entry("zoom", "Zoom (webinars)", SOURCE, ("read",), ("webinar",), "account_id", "zoom"),
    Entry("framer", "Framer (website)", DESTINATION, ("draft", "live"), _PAGES, "project_url", "framer"),
    Entry("brevo", "Brevo (email)", DESTINATION, ("read", "draft"), ("newsletter", "email"), None, "brevo"),
    Entry("linkedin_page", "LinkedIn (company page)", DESTINATION, ("read",), ("linkedin", "founder", "employee"), "page_id", "linkedin_page"),
    Entry("youtube", "YouTube (channel)", DESTINATION, ("read",), ("youtube", "video"), "channel_id", "youtube"),
    Entry("video", "Video tool", DESTINATION, (), ("video",), None, "video"),
    Entry("linkedin_ads", "LinkedIn (ads)", ADS, ("read",), ("linkedin ads", "paid", "ads"), "ad_account_id", "linkedin_ads"),
    Entry("linkedin_leads", "LinkedIn (lead forms)", ADS, ("read",), ("linkedin ads", "lead"), "ad_account_id", "linkedin_leads"),
    Entry("reddit_ads", "Reddit (ads)", ADS, ("read",), ("reddit ads", "paid", "ads"), "ad_account_id", "reddit_ads"),
    Entry("google_ads", "Google Ads", ADS, ("read",), ("google ads", "paid", "ads"), "customer_id", "google_ads"),
)
