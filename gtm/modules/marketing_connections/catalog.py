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
    registry: tuple[str, ...] = ()  # the registry names (channel_types.REGISTRY) of the channels that use it by what they are
    destination: tuple[str, ...] = ()  # a channel's setup Destination (Destination and publishing) that names it
    source: tuple[str, ...] = ()  # a channel's setup Research source (Research inputs) that names it
    where: tuple[str, ...] = ()  # a Communities "Where" that names it
    account_field: str | None = None  # the ONE saved non-secret value shown as the account
    tool: str | None = None  # the tool_sync key; None for the Google rows


_PAGES = ("Blog articles", "Comparison pages", "Pillar pages")

ENTRIES: tuple[Entry, ...] = (
    Entry(GOOGLE_SEARCH, "Search Console", SOURCE, ("read",), ("Technical SEO",), source=("Search Console queries",)),
    Entry(GOOGLE_ANALYTICS, "Google Analytics (GA4)", SOURCE, ("read",), source=("GA4 pages",)),
    Entry("beacontrack", "BeaconTrack (AI answers)", SOURCE, ("read",), ("AI answers (AEO)",), source=("AI-answers data",), account_field="project_url", tool="beacontrack"),
    Entry("crustdata", "Crustdata (company and people data)", SOURCE, ("read",), tool="crustdata"),  # enrichment data for accounts and prospects, not a marketing channel: it only needs a kind here
    Entry("prospeo", "Prospeo (email and phone finder)", SOURCE, ("read",), tool="prospeo"),  # enrichment data for prospects, not a marketing channel: it only needs a kind here
    Entry("serpapi", "SerpApi (Google Trends)", SOURCE, ("read",), tool="serpapi"),  # topic research for the blog Plan, not a marketing channel: it only needs a kind here
    Entry("g2", "G2 (reviews)", SOURCE, ("read",), ("Review sites",), source=("G2 reviews",), account_field="product_id", tool="g2"),
    Entry("reddit_api", "Reddit (community reading)", SOURCE, ("read",), ("Reddit and communities",), destination=("Reddit",), where=("Reddit",), tool="reddit_api"),
    Entry("zoom", "Zoom (webinars)", SOURCE, ("read",), ("Webinars",), account_field="account_id", tool="zoom"),
    Entry("framer", "Framer (website)", DESTINATION, ("draft", "live"), (*_PAGES, "Account pages"), destination=("Framer",), account_field="project_url", tool="framer"),
    Entry("brevo", "Brevo (email)", DESTINATION, ("read", "draft"), ("Newsletter",), destination=("Brevo",), tool="brevo"),
    Entry("linkedin_page", "LinkedIn (company page)", DESTINATION, ("read",), ("LinkedIn company page", "Founder and leader posts"), destination=("LinkedIn profile", "LinkedIn company page"), account_field="page_id", tool="linkedin_page"),
    Entry("youtube", "YouTube (channel)", DESTINATION, ("read",), ("YouTube",), destination=("YouTube",), account_field="channel_id", tool="youtube"),
    Entry("video", "Video tool", DESTINATION, (), ("Prebuilt demo videos",), tool="video"),
    Entry("linkedin_ads", "LinkedIn (ads)", ADS, ("read",), ("LinkedIn ads", "Persona ads"), account_field="ad_account_id", tool="linkedin_ads"),
    Entry("linkedin_leads", "LinkedIn (lead forms)", ADS, ("read",), ("LinkedIn ads",), account_field="ad_account_id", tool="linkedin_leads"),
    Entry("reddit_ads", "Reddit (ads)", ADS, ("read",), ("Reddit ads",), account_field="ad_account_id", tool="reddit_ads"),
    Entry("google_ads", "Google Ads", ADS, ("read",), ("Remarketing",), account_field="customer_id", tool="google_ads"),
)
