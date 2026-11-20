"""What each figure on the Quota tab counts, in one sentence, kept in one place: a measure's ``help`` is shown as its hover text."""
from __future__ import annotations

DEFINITIONS: dict[str, str] = {
    "touches": "Emails you sent, calls you made and LinkedIn touches you logged in the period. WhatsApp is not captured anywhere, so it is not counted. Click to see each one.",
    "emails": "Emails you sent in the period, each once. Mail with people at an account where a deal is being worked, or that is already a customer, is not outreach and is left out. Click to see each one.",
    "linkedin": "LinkedIn connection requests and messages you sent in the period. Click to see each one, with what was written.",
    "responded": "Different people who answered you: a call that connected, an email back or a LinkedIn reply. Click to see them by way of answering, with what they wrote.",
    "dials": "Calls you made in the period, one per call (a call logged twice by the dialer counts once). Click to see each one.",
    "qualified_meetings": "First meetings held in the period that the AE marked qualified, one per account. Click to see them.",
    "qualified_first_meetings": "First meetings you held in the period and marked qualified, or whose deal reached a POC on its own. One per account. Click to see them.",
    "self_sourced": "Qualified first meetings in the period where no SDR is on the account or deal and it is not a marketing lead: you sourced them. Click to see them.",
    "marked_on_time": "Of the first meetings you decided on in the period, the share you marked qualified or not within the plan's business days. Click to see them.",
    "updated_in_time": "Of your held client meetings in the period, the share where the deal's next step or stage was updated (or notes written) within 24 hours. Click to see the meetings.",
    "roi_reviews": "Held client meetings in the period you marked as an ROI review. Not recorded until you mark one.",
    "coverage": "Qualified pipeline whose close date is next quarter, divided by next quarter's quota. The plan wants 3x (300%): the further above 1x, the safer next quarter's number. Deals with no close date, or closing later, are not in it. Click to see the deals.",
    "new_qualified": "Value of deals that first reached a qualified stage in the period. Click to see the deals.",
    "open_qualified": "Value of your open qualified deals whose close date is next quarter. Deals with no close date, a date beyond next quarter or one that has passed are shown separately and count in neither quarter.",
}
