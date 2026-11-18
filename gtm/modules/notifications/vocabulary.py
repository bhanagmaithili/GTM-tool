"""What can set a notification off, and what each one's templates can say (spec 10.3 and 10.4)."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

HIGH_INTENT = "intent.high_trigger"
RESEARCH_READY = "research.ready"
RUN_PROBLEM = "run.problem"
RUN_ISSUES = "run.issues"
BACKLOG_FLOOR = "backlog.below_floor"
PRE_EVENT = "event.pre_alert"
CALIBRATION = "salesnav.calibration"
# An event approval request was asked, or got a note, a document, a comment or a change (gtm/modules/events/approval_email.py). Gated by the event setting approval_email_enabled (off).
EVENT_APPROVAL = "events.approval"
DEMOS = "demos.digest"
CONTACTS_THIN = "contacts.thin"
CONTACTS_REVIEW = "contacts.to_review"
INBOX_PAUSED = "outreach.inbox_paused"
CAPACITY_SHORT = "outreach.capacity_short"
# An admin ended an inbox pause: its owner hears who did (Rakesh, 12 Nov).
INBOX_RESUMED = "outreach.inbox_resumed"
MARKET_INTEL = "linkedin.market_intel"
MIGRATION_SUMMARY = "migration.summary"
MIGRATION_STOPPED = "migration.stopped"
TRAINING_OUTSTANDING = "training.outstanding"
DEAL_HIGHLIGHTS = "deal.highlights"
DEAL_NUDGE = "deal.nudge"
DEAL_ESCALATION = "deal.escalation"
DEAL_DAY_REVIEW = "deal.day_review"
DEAL_ALERTS = "deal.alerts"
LIBRARY_LINKS = "library.links"
CAMPAIGN_MISSING = "campaign.missing_data"
FEEDBACK_RECEIVED = "feedback.received"
FEEDBACK_NEEDS_YOU = "feedback.needs_you"
FEEDBACK_LIVE = "feedback.live"
FEEDBACK_ROADMAP = "feedback.roadmap"
# A page or article reached the website staging area and waits for a team member to deploy it (gtm/modules/content/publish_follow.py). No rule exists until an admin makes one in Notifications, so nothing posts by itself.
CONTENT_STAGED = "content.staged"
# Marketing alerts (17 Nov). The rules are seeded OFF with no space: an admin switches one on and picks where it posts.
AUDIT_FINDINGS = "audit.findings"
CONTENT_BACKLOG_LOW = "content.backlog_low"
# Chat posts the CRM writes itself in lead handling (gtm/modules/intake). Each has a starting rule so its space can be chosen in Settings; they post straight away, not through the send queue.
LEAD_MARKETING_RECEIVED = "lead.marketing_received"
LEAD_PARTNER_RECEIVED = "lead.partner_received"
LEAD_WEBSITE_NEW = "lead.website_new"
LEAD_PARTNER_LATE = "lead.partner_late"
DEMOS_RULE = "demos_tomorrow"
DEMOS_SPACE = "demos_tomorrow"

# Delivered, or on its way. Anything else didn't reach anyone, so it doesn't stop the next one.
COUNTS_FOR_DEDUPE = ("pending", "sending", "waiting", "sent", "in_digest")
MAX_ATTEMPTS = 3
NO_OWNER_TEXT = "needs an owner on priority"


@dataclass(frozen=True)
class EventInfo:
    label: str
    description: str
    tokens: tuple[str, ...]
    # daily or weekly when the event comes from a schedule, not from something happening.
    scheduled: str | None = None
    sample: dict[str, Any] = field(default_factory=dict)
    # The CRM writes the message itself (a rule here only says whether it posts and to which space), so it has no template to edit.
    built_in: bool = False
    # Can come from a Partnerships or Marketing deal or lead as well as Sales': the rule's space can be chosen per side.
    sides: bool = False


_INTENT_TOKENS = ("company", "trigger", "kind", "stage", "owner", "owner_note", "days_in_stage", "score", "trend", "why_now", "past_context", "contacts", "next_step", "evidence", "url", "person", "new_company", "person_title")
EVENTS: dict[str, EventInfo] = {
    HIGH_INTENT: EventInfo(
        "A high-intent trigger", "Intent tracking found something worth acting on.", _INTENT_TOKENS,
        sample={
            "company": "Acme Example", "trigger": "New VP of Implementation", "kind": "buying_signal", "stage": "Demo Done", "days_in_stage": "12", "score": "9", "trend": "rising", "why_now": "Started this week and is hiring six consultants.",
            "past_context": "Went cold on timing last year.", "contacts": "Dana Lee, VP Implementation · dana@acme.example", "next_step": "Email the new VP this week.", "evidence": "https://example.org/post", "url": "", "person": "Dana Lee", "new_company": "Newco Example", "person_title": "VP Implementation",
        },
    ),
    RESEARCH_READY: EventInfo("Research is ready", "A morning's runs have finished, or a rework batch has come back.", ("section", "counts", "total", "why", "url"), sample={"section": "Sales Account Sourcing", "counts": "M1 Enterprise: 18 waiting\nM2 Mid-market & SMB: 7 waiting", "total": "25", "why": "The morning's research has finished.", "url": ""}),
    RUN_PROBLEM: EventInfo("A research run failed or came up short", "A run ended in failure, or found fewer than the rule's number.", ("motion", "problem", "qualified", "target", "error", "url"), sample={"motion": "M1", "problem": "failed", "qualified": "4", "target": "20", "error": "AI step timed out", "url": ""}),
    RUN_ISSUES: EventInfo("A research run had issues", "A run finished, and reported problems along the way.", ("motion", "run_id", "issues", "execution_url", "url"), sample={"motion": "M1", "run_id": "0000000000", "issues": "Round 2, research, output_cut_off, SRC-7: AI output cut off", "execution_url": "", "url": ""}),
    BACKLOG_FLOOR: EventInfo("The backlog is below its floor", "Checked weekly: unassigned sales backlog against the floor in Agents & Workflows.", ("unassigned", "floor", "url"), scheduled="weekly", sample={"unassigned": "120", "floor": "200", "url": ""}),
    PRE_EVENT: EventInfo("An event is coming up", "14 and 3 days before an event Beacon is going to.", ("event", "days", "date", "location", "count", "companies", "url"), sample={"event": "Example Summit", "days": "14", "date": "2026-11-14", "location": "Las Vegas", "count": "1", "companies": "Acme Example: Sponsor, Active, owner Dana", "url": ""}),
    EVENT_APPROVAL: EventInfo(
        "An event approval request", "Someone asked for an approval, or added a note, a document, a comment or a change. It goes to the approvers the request names; the link opens the request page, and nothing is decided from the email.",
        ("headline", "what_happened", "event", "date", "for_amount", "amount", "purpose", "vendor", "latest", "still_needed", "asked_by", "ref", "url"),
        sample={"headline": "Approval needed:", "what_happened": "Ada Marketing asked for approval of this request.", "event": "Example Summit", "date": "1 Dec 2026", "for_amount": ", 33,500 USD", "amount": "33,500 USD", "purpose": "Sponsorship package", "vendor": "Example Organiser", "latest": "Quote attached.", "still_needed": "Raghav, Rakesh", "asked_by": "Ada Marketing", "ref": "[Approval #0a1b2c3d]", "url": ""},
    ),
    CALIBRATION: EventInfo("A Watchtower calibration arrived", "An AE's extension sent its calibration, so someone can turn their saves on.", ("person", "url"), sample={"person": "Pravalika", "url": ""}),
    CONTACTS_THIN: EventInfo("An account came up thin", "Prospecting finished, and the account doesn't have 3 ready contacts with a buyer and a champion.", ("company", "ready", "pending", "missing", "notes", "url"), sample={"company": "Acme Example", "ready": "2", "pending": "1", "missing": "a champion, 1 more ready contact", "notes": "Small services team.", "url": ""}),
    CONTACTS_REVIEW: EventInfo("Contacts are waiting for review", "Checked daily: adjacent contacts on backlog accounts, waiting for someone to approve or reject them.", ("section", "total", "accounts", "url"), scheduled="daily", sample={"section": "Sales Account Sourcing", "total": "3", "accounts": "Acme Example: 2\nGlobex: 1", "url": ""}),
    INBOX_PAUSED: EventInfo("An outreach inbox paused", "An inbox's bounces passed the line, or Gmail returned a limit or abuse error.", ("inbox", "reason", "rep", "url"), sample={"inbox": "ada@trybeacon.example", "reason": "3 bounces in 40 sends this week.", "rep": "Ada Rep", "url": ""}),
    INBOX_RESUMED: EventInfo("An outreach inbox resumed", "An admin resumed a paused inbox. Its owner is told who did.", ("inbox", "by", "rep", "url"), sample={"inbox": "ada@trybeacon.example", "by": "Annie", "rep": "Ada Rep", "url": "https://gtm.beacon.li/settings/inboxes"}),
    MARKET_INTEL: EventInfo("The weekly market intel digest", "Mondays: what competitors posted and who they engaged with on LinkedIn, their events and communities, and the accounts that use a competitor.", ("week", "digest", "url"), sample={"week": "2 Nov", "digest": "Competitors this week\n- Rocketlane: 12 comments on 9 posts", "url": "https://example.com"}),
    CAPACITY_SHORT: EventInfo("A rep's campaigns are waiting for room", "Checked daily: people waiting to start a campaign because their rep's outreach inboxes are full.", ("waiting", "active", "capacity", "url"), scheduled="daily", sample={"waiting": "6", "active": "1", "capacity": "15", "url": ""}),
    TRAINING_OUTSTANDING: EventInfo("Training still to do", "Mondays: who hasn't completed their required simulations.", ("people", "url"), scheduled="daily", sample={"people": "Ada: rep-review-send, rep-replies", "url": ""}),
    DEAL_HIGHLIGHTS: EventInfo("Meeting highlights", "A meeting was booked, or it's the evening before: the short card for the AE and the briefing space.", ("highlights", "meeting", "url"), sample={"highlights": "Acme Payroll, Tue 10:00 PT. VP and CEO joining: lead with business outcomes.", "meeting": "Acme Payroll and Beacon", "url": "https://example.com"}),
    DEAL_NUDGE: EventInfo("A deal cycle reminder", "Something on a deal is waiting for the AE or SDR: a draft, notes, a decision.", ("title", "body", "url"), sample={"title": "No transcript found for Acme Payroll and Beacon", "body": "Paste the transcript, or say what happened.", "url": "https://example.com"}),
    DEAL_ESCALATION: EventInfo("A deal cycle escalation", "Day 7 goes to John, and day 10 to Rakesh.", ("deal", "body", "url"), sample={"deal": "Acme Payroll", "body": "A draft has waited 7 business days.", "url": "https://example.com"}),
    DEAL_DAY_REVIEW: EventInfo("Day review", "Each morning: deals that aren't Engaged, escalations, overdue commitments, pending decisions and old drafts.", ("count", "body", "url"), scheduled="daily", sample={"count": "3", "body": "Acme Payroll: gone quiet.", "url": "https://example.com"}),
    DEAL_ALERTS: EventInfo("Deal alerts", "Each morning in the AE briefing space: clients waiting on us, stalled deals (Tuesday and Friday), new events told once, and on Mondays the Reprospect and MQL clean-up. Switch the rule off to stop it; with Dry run on it only writes what it would post to the send log.", ("post", "url"), scheduled="daily", sample={"post": "Deals needing you, Tue Nov 10: 1 waiting on you, 2 stalled, 1 new events\n\nCLIENT WAITING ON YOU (1)\n- @Sam Rep Acme: They asked: send the security review. Reply to them. https://example.com", "url": "https://example.com"}),
    LIBRARY_LINKS: EventInfo("Sales Library links to fix", "Each morning, when a library link is broken or restricted.", ("count", "links", "url"), scheduled="daily", sample={"count": "1", "links": "ROI Survey (M1)", "url": "https://example.com"}),
    CAMPAIGN_MISSING: EventInfo("A campaign's people are missing data", "People were added to a campaign and some have no phone, LinkedIn address or email. It goes to each admin, once a day per campaign, and never when nothing is missing.", ("campaign", "counts", "phone", "linkedin", "email", "url"), sample={"campaign": "Q4 Outbound", "counts": "4 missing a phone, 2 missing LinkedIn", "phone": "4", "linkedin": "2", "email": "0", "url": "https://example.com"}),
    FEEDBACK_RECEIVED: EventInfo("Feedback from the team", "Someone used Give feedback. Whoever this rule names also gets the bell and the Feedback page.", ("person", "page", "words", "url"), sample={"person": "Ada Rep", "page": "/deals", "words": "The stage filter forgets what I picked.", "url": "https://example.com"}),
    FEEDBACK_NEEDS_YOU: EventInfo("Feedback needs an approver", "Feedback is waiting for approval, or work on it has stopped to ask something. It goes to the approvers named in Settings → Feedback.", ("title", "why", "words", "solution", "url"), sample={"title": "The stage filter forgets", "why": "Sarthak marked this Fix on priority, and it needs your approval.", "words": "The stage filter forgets what I picked.", "solution": "Keep the filter in the address.", "url": "https://example.com"}),
    FEEDBACK_LIVE: EventInfo("Feedback went live", "A deploy carrying the work was checked. It goes to everyone who raised it.", ("title", "words", "what_changed", "where", "url"), sample={"title": "The stage filter forgets", "words": "The stage filter forgets what I picked.", "what_changed": "The filter now stays when you come back from a deal.", "where": "Pipeline", "url": "https://example.com"}),
    FEEDBACK_ROADMAP: EventInfo("The feedback roadmap", "Weekly: what's on the roadmap for an approver to pick from. It goes to the approvers named in Settings → Feedback.", ("count", "titles", "url"), scheduled="weekly", sample={"count": "2", "titles": "- The stage filter forgets\n- Export to CSV", "url": "https://example.com"}),
    MIGRATION_STOPPED: EventInfo("A migration job stopped", "A credit guard or repeated failures stopped a job, and it needs restarting.", ("job", "reason", "url"), sample={"job": "M7", "reason": "3 batches failed in a row.", "url": ""}),
    MIGRATION_SUMMARY: EventInfo("The migration's progress", "Saturday and Sunday, each job's counts and the credits used.", ("jobs", "credits", "url"), scheduled="daily", sample={"jobs": "M3 Contact dedupe: running, 12 merged", "credits": "None yet", "url": ""}),
    CONTENT_STAGED: EventInfo(
        "A page is on the website staging area", "An approved page or article was put on the website staging area. A team member looks at it and deploys it in Framer. It goes to Marketing's own space only.",
        ("title", "kind", "staging_url", "who", "url"), sample={"title": "What is implementation automation?", "kind": "Page", "staging_url": "https://staging.example.com/pillar/what-is-it", "who": "Harika", "url": "https://example.com/marketing/review"},
    ),
    AUDIT_FINDINGS: EventInfo("An audit posted findings", "A scheduled audit or scout finished and found things for someone to look at.", ("audit", "count", "findings", "owner", "url"), sample={"audit": "AI answers monitor", "count": "3", "findings": "- Beacon missing from 2 answers about implementation automation", "owner": "Vinay", "url": ""}),
    CONTENT_BACKLOG_LOW: EventInfo("The content backlog is running low", "Checked weekly: approved content ready to publish is about to run out.", ("left", "days", "floor", "url"), scheduled="weekly", sample={"left": "3", "days": "6", "floor": "5", "url": ""}),
    DEMOS: EventInfo("Tomorrow's demos", "The list of tomorrow's account meetings. Its content comes from the meetings, not a template.", (), scheduled="daily", built_in=True),
    LEAD_MARKETING_RECEIVED: EventInfo("A marketing lead was received", "A Sales-side lead was assigned to an SDR: the CRM posts 'Marketing lead received', tagging them. It also needs Chat post on in Settings → Lead automation. Its words are written by the CRM.", (), built_in=True),
    LEAD_PARTNER_RECEIVED: EventInfo("A partnership lead was received", "A Partnerships lead was assigned: the CRM posts 'Partnership lead received', tagging the person. It also needs Chat post on in Settings → Lead automation. Its words are written by the CRM.", (), built_in=True),
    LEAD_WEBSITE_NEW: EventInfo("A new website lead arrived", "A website form lead is waiting for qualification: the CRM posts 'New website lead'. The Sales space takes Sales leads, the Partnerships space takes Partnerships leads. It also needs the arrival alert on in Settings → Lead automation. Its words are written by the CRM.", (), built_in=True, sides=True),
    LEAD_PARTNER_LATE: EventInfo("A partnership lead waited 24 hours", "Nobody acted on a Partnerships lead in 24 hours: the CRM posts one message per lead, tagging the people the space names. It also needs the partner alert on in Settings → Lead automation. Its words are written by the CRM.", (), built_in=True),
}
for _key in (HIGH_INTENT, DEAL_HIGHLIGHTS, DEAL_NUDGE, DEAL_ESCALATION):
    EVENTS[_key] = replace(EVENTS[_key], sides=True)
