"""The 13 channel types and the 52 channels' category and type (Marketing field spec 3 and 3.1, 21 Nov). Static data: category, channel type and 'motions it feeds' are worked out here by rule, never stored.

A channel's name is matched loosely (case, punctuation and a trailing '(5)' or '(5 new)' ignored) by the start of the plan's name, so the plan keeps its own wording. One primary motion stays on the channel (motion_id); 'feeds'
is that motion as the spec's four ticks (Be found, Be there, ABM, Advocacy). Nothing here is written to a record.
"""
from __future__ import annotations

from dataclasses import dataclass

from gtm.modules.marketing_plan import program_match

CATEGORIES = ("Content", "Organic and AEO", "Customer programs", "Partners and PR", "Demand gen", "ABM", "Events")
FEEDS = ("Be found", "Be there", "ABM", "Advocacy")
COMMON = ("Identity", "Result goals", "People", "Notifications")  # every type has these


@dataclass(frozen=True)
class ChannelType:
    key: str
    label: str
    unit: str
    sections: tuple[str, ...]  # in order
    steps: tuple[str, ...]  # the default steps (a template), empty for a feed
    editable: bool = False  # Phase 1 builds the full setup for the piece-based types only


def _t(key, label, unit, sections, steps, editable=False) -> ChannelType:
    return ChannelType(key, label, unit, tuple(sections), tuple(steps), editable)


_HEAD = ("Identity", "Output goal and schedule", "Result goals", "People", "Workflow steps")
TYPES: tuple[ChannelType, ...] = (
    _t("piece", "Piece", "a piece", [*_HEAD, "Content template", "Destination and publishing", "Research inputs", "Notifications"], ["Research", "Topic and brief", "Draft", "Author review", "Approval", "Publish"], True),
    _t("ai_answers", "AI answers", "a piece that closes a citation gap", [*_HEAD, "AI-answers tracking", "Content template", "Destination and publishing", "Research inputs", "Notifications"],
       ["Gap analysis", "Topic and brief", "Draft", "Author review", "Approval", "Publish", "Track results"], True),
    _t("community_answer", "Community answer", "an answer or post", [*_HEAD, "Communities", "Notifications"], ["Find threads", "Draft", "Approval", "Post by hand"], True),
    _t("listing", "Listing", "a listing", [*_HEAD, "Listing", "Notifications"], ["Prepare listing text", "Approval", "Submit to the site", "Check it is live"]),
    _t("audit", "Audit", "an audit run", ["Identity", "Result goals", "People", "Workflow steps", "Audit", "Notifications"], ["Run the audit", "Triage findings", "Fix", "Re-check"], True),  # no output goal: an audit is a recurring check, not a piece with a publish date
    _t("paid_campaign", "Paid campaign", "a campaign", [*_HEAD, "Campaign", "Notifications"], ["Brief and audience", "Create design or asset", "Approval", "Budget approval", "Launch", "Track results"]),
    _t("account_play", "Account play", "a play for a list of accounts", [*_HEAD, "Account play", "Notifications"], ["Choose accounts", "Account list review", "Create design or asset", "Approval", "Launch", "Track results"]),
    _t("event_lane", "Event lane", "a lane of events; each event is an Events-module record", [*_HEAD, "Event lane", "Notifications"], ["Proposed", "Account list review", "Approval", "Run the event", "Follow up", "Results"]),
    _t("event_stage", "Stage of an event", "a stage every event goes through", ["Identity", "Result goals", "People", "Notifications"], []),
    _t("customer_program", "Customer program", "a customer ask", [*_HEAD, "Customer program", "Notifications"], ["Ask the customer", "Customer sign-off", "Record the permission", "Use it"]),
    _t("target_list", "Target list", "a target contacted", [*_HEAD, "Target list", "Notifications"], ["Choose targets", "Draft the pitch", "Approval", "Send", "Follow up"]),
    _t("project", "Project", "a one-off build", ["Identity", "Output goal and schedule", "Result goals", "People", "Workflow steps", "Project", "Notifications"], ["Specify", "Build", "Test", "Approval", "Launch"], True),
    _t("signal_feed", "Signal feed", "a feed", ["Identity", "Result goals", "People", "Signal feed", "Notifications"], []),
)
BY_KEY = {t.key: t for t in TYPES}


@dataclass(frozen=True)
class Entry:
    match: str  # the start of the plan's channel name, loose
    name: str  # the spec's name
    category: str
    type: str
    motion: str  # the spec's primary motion
    fit: str


def _e(match, name, category, type_, motion, fit) -> Entry:
    return Entry(match, name, category, type_, motion, fit)


REGISTRY: tuple[Entry, ...] = (
    _e("blog articles", "Blog articles", "Content", "piece", "Be found", "Fits. Framer is draft-only, so a person publishes and the hourly live-page check marks it posted."),
    _e("comparison pages", "Comparison pages", "Content", "piece", "Be found", "Fits. Needs a competitor-notes input in the brief; packaging can fail on long inputs (Studio cut-off)."),
    _e("pillar pages", "Pillar pages", "Content", "piece", "Be found", "Fits. Longest pieces; the packaging cut-off is the main risk."),
    _e("youtube", "YouTube", "Content", "piece", "Be found", "Mostly fits. The piece is a script; the video file is a design or asset step and is uploaded by hand."),
    _e("roi calculator", "ROI calculator", "Content", "project", "Be found", "Not a recurring piece: a one-off build with a date, a Framer page and a form seed."),
    _e("benchmark report", "Benchmark report", "Content", "project", "Be found", "Parked. A one-off report with milestones."),
    _e("linkedin company page", "LinkedIn company page", "Content", "piece", "Be there", "Fits. Social template with attachments; by hand until the LinkedIn API is approved."),
    _e("linkedin founder and leader posts", "Founder and leader posts", "Content", "piece", "Be there", "Fits. Three profiles chosen per post; by hand until the API is approved."),
    _e("employee share kit", "Employee share kit", "Content", "piece", "Be there", "Needs a Share with employees step (missing from the step list today). Destination is an internal chat space; its ID is not named yet."),
    _e("newsletter", "Newsletter", "Content", "piece", "Be there", "Fits. Brevo is draft-only; a real send to the list needs Rakesh's word."),
    _e("reddit and communities", "Reddit and communities", "Content", "community_answer", "Be found", "Different: short answers in places we do not own. Reddit access is blocked (403) until the request is approved."),
    _e("community answers", "Community answers", "Content", "community_answer", "Be there", "Different: as Reddit and communities; no API; posted by hand with the thread link."),
    _e("prebuilt demo videos", "Prebuilt demo videos", "Content", "piece", "ABM", "Needs the Create design or asset step (video production) and a video tool choice."),
    _e("case studies", "Case studies", "Content", "piece", "Advocacy", "Customer sign-off is a rule today (a customer logo permission blocks approval), not a step. The step must read those permission records."),
    _e("ai answers", "AI answers (AEO)", "Organic and AEO", "ai_answers", "Be found", "Different start: citation gaps from tracked prompts, then a piece. Needs the tracking section; the main result is citations."),
    _e("technical seo", "Technical SEO", "Organic and AEO", "audit", "Be found", "Not content: a weekly audit with findings. Findings become suggestions, not tasks."),
    _e("review sites", "Review sites", "Organic and AEO", "listing", "Be found", "Runs today as a piece sequence (listing template). Moving it to the Listing type is a real change. No API; a person submits."),
    _e("partner directories", "Partner directories", "Organic and AEO", "listing", "Be found", "Already has its own Directories screen, which is the listing record. Do not build a second one."),
    _e("client roster", "Client roster and permissions", "Customer programs", "customer_program", "Advocacy", "Already tables with approvals (advocacy permissions), not a step list. Link to them; no second roster."),
    _e("approved numbers", "Approved numbers per customer", "Customer programs", "customer_program", "Advocacy", "Already a facts table with approvals (client facts). Link to it; do not duplicate."),
    _e("review program", "Review program", "Customer programs", "customer_program", "Advocacy", "Different: asks to customers; external sends need Rakesh's approval."),
    _e("reference program", "Reference program", "Customer programs", "customer_program", "Advocacy", "Different: reference-ready clients confirmed by the account owner."),
    _e("expansion plays", "Expansion plays", "Customer programs", "account_play", "Advocacy", "Different: a card per customer account; owner is Raghav."),
    _e("fireside chats", "Fireside and champions", "Customer programs", "event_lane", "Advocacy", "A customer event in the Events module (Fireside is a format label); no Fireside event exists yet."),
    _e("value reports", "Value reports", "Customer programs", "customer_program", "Advocacy", "Parked. A report per customer; needs the customer's numbers approved."),
    _e("powered by beacon", "Powered by Beacon", "Customer programs", "customer_program", "Advocacy", "Parked. Co-branding needs customer permission."),
    _e("analysts and pr", "Analysts and PR", "Partners and PR", "target_list", "Be there", "Runs today as a piece sequence (pitch template). Raghav picks 10 analysts and 10 press targets; outreach from each author's Gmail."),
    _e("partner co marketing", "Partner co-marketing", "Partners and PR", "project", "Be there", "Parked. Joint plans with a partner, with dates."),
    _e("podcast", "Podcast", "Partners and PR", "target_list", "Be there", "Parked. A list of shows to appear on."),
    _e("creators", "Creators", "Partners and PR", "target_list", "Be there", "Parked. A list of creators; may involve payment."),
    _e("linkedin ads", "LinkedIn ads", "Demand gen", "paid_campaign", "Be there", "Different: budget, audience, creative and spend approval. Blocked by the LinkedIn Advertising API approval and payment; launch by hand until then."),
    _e("remarketing", "Remarketing", "Demand gen", "paid_campaign", "Be there", "Different: outside the CRM today (Google Ads developer token; Recotap import failing)."),
    _e("reddit ads", "Reddit ads", "Demand gen", "paid_campaign", "Be there", "Different: blocked on Reddit Ads API access."),
    _e("persona ads", "Persona ads", "Demand gen", "paid_campaign", "ABM", "Different: feeds ABM; needs LinkedIn approval; Recotap import failing."),
    _e("hunt list", "Hunt list Tier 1 forty", "ABM", "target_list", "ABM", "Not content: one list to confirm (Avinash, John, Rakesh) and load; the list is empty today."),
    _e("one to one outreach", "One-to-one outreach", "ABM", "account_play", "ABM", "Different: owner and approver are the account owner, per account."),
    _e("account pages", "Account pages", "ABM", "account_play", "ABM", "A page per account in Framer; needs the Tier 1 list loaded first."),
    _e("tool aware play", "Tool-aware play", "ABM", "project", "ABM", "Blocked: a position per tool (Rocketlane position due 21 Nov, Raghav)."),
    _e("event invites", "Event invites to Tier 1", "ABM", "account_play", "ABM", "An invite batch tied to an event; 'who registered' is not read yet."),
    _e("account signals", "Account signals to sales", "ABM", "signal_feed", "ABM", "Not a workflow: an automatic feed from Recotap; the import is failing."),
    _e("pe operating partners", "PE operating partners", "ABM", "target_list", "ABM", "A list of named partners (John names 5); row buttons only once a partner exists."),
    _e("si partner abm", "SI partner ABM", "ABM", "account_play", "ABM", "Parked."),
    _e("roundtable dinners", "Roundtables", "ABM", "event_lane", "ABM", "Parked. An event with a guest list."),
    _e("gifting", "Gifting", "ABM", "account_play", "ABM", "Parked. Needs budget and delivery details per account."),
    _e("events", "Events", "Events", "event_lane", "Be there", "A lane of many events; each stays an Events-module record. Channel steps show status only."),
    _e("tradeshows", "Tradeshows", "Events", "event_lane", "Be there", "At risk. Checklist, artwork and booth brief; budget; account-list review by sales or Rakesh."),
    _e("pre event outreach", "Pre-event outreach", "Events", "account_play", "Be there", "Outreach tied to an event, but it has no event link or approval record yet and is not live."),
    _e("booth capture", "Booth capture", "Events", "event_stage", "Be there", "A stage of every event (a view), not its own workflow. A QR code and lead capture at the booth."),
    _e("post event follow up", "Post-event follow-up", "Events", "event_stage", "Be there", "A stage of every event (a view or an account play), not its own workflow. Switched off until Rakesh's word."),
    _e("webinars", "Webinars", "Events", "event_lane", "Be there", "Planned. Needs a webinar tool and Zoom approval."),
    _e("roundtables and dinners", "Roundtables and dinners", "Events", "event_lane", "Be there", "Parked."),
    _e("upcoming events shortlist", "Upcoming events shortlist", "Events", "target_list", "Be there", "Different: a list of events to evaluate with fit checks, not a workflow."),
)
assert len(REGISTRY) == 52 and all(e.category in CATEGORIES and e.type in BY_KEY and e.motion in FEEDS for e in REGISTRY)  # noqa: S101


def entry_of(channel_name: str | None) -> Entry | None:
    """The registry row a plan channel name belongs to: the longest registry match that the loose name starts with (so 'Roundtables and dinners' is not 'Roundtable dinners and briefings')."""
    key = program_match.channel_key(channel_name, loose=True)
    found = [e for e in REGISTRY if key.startswith(e.match)]
    return max(found, key=lambda e: len(e.match)) if found else None
