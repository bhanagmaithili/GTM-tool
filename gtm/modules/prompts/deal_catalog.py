"""Every message and document the deal cycle writes has a named prompt (spec 33.9, 33.2 and 33.16). These are how each starts; Settings → Prompts changes them."""
from __future__ import annotations

from dataclasses import dataclass

@dataclass(frozen=True)
class Flowchart:
    key: str
    title: str
    url: str


PRE_MEETING, FULL_CYCLE = "pre_meeting", "full_cycle"
FLOWCHARTS = {
    PRE_MEETING: Flowchart(PRE_MEETING, "Pre-meeting flow", "https://drive.google.com/file/d/1epESnwfMO0lqfnXlvzFNa6NUXca-VAtt/view"),
    FULL_CYCLE: Flowchart(FULL_CYCLE, "Full cycle", "https://drive.google.com/file/d/1i6Rmj2Z0Y6cyAt3OifRtxapX7xmZaxg2/view"),
}


def flowchart_for(step: str) -> Flowchart:
    return FLOWCHARTS[PRE_MEETING if step.lower().startswith(("pre-meeting", "replies")) else FULL_CYCLE]


@dataclass(frozen=True)
class DealPrompt:
    title: str
    purpose: str
    step: str
    channel: str
    sender: str
    text: str
    example: str


_RULES = "Use only Beacon facts for claims about Beacon, and never ISO 42001. Anything else goes in ae_checklist, not the message. Never state a price, discount or commercial term unless the prompt asks for it. No em dashes, no flattery, no hype."

DEAL_PROMPTS: dict[str, DealPrompt] = {
    "deal.brief": DealPrompt(
        "Account brief", "The full pre-call brief, stored on the deal and shown on the AE's dashboard.", "Pre-meeting: account brief", "document", "None (internal)",
        "Write the pre-call brief. Sections, in order: company snapshot; what they do; company signals; stakeholders on the call, with what each likely owns; broader stakeholders not on the call; SDR notes and what was already sent; intent signals; "
        "MEDDPICC discovery questions, leading with the elements we know least about; proposed close; a 'before closing, confirm' list. Say when something isn't known rather than guessing.",
        "## Company snapshot\nAcme Payroll, 1,200 people, HQ Austin. ...",
    ),
    "deal.brief_highlights": DealPrompt(
        "Meeting highlights", "The short card that goes to the AE and to AE daily briefing, with a link to the full brief.", "Pre-meeting: highlights", "chat", "CRM",
        "Write a card someone reads in under a minute: meeting title, date and time in the AE's time zone, Beacon attendees; each outside attendee with name, title, LinkedIn URL and one line on why they matter; a seriousness note; "
        "heads-ups by attendee type (engineering, IT or product: be ready for technical, security and architecture questions and bring the architecture diagram; finance or procurement: expect pricing and ROI questions); the 2 or 3 strongest signals; "
        "what was already sent and whether the pre-call questions were answered; the one thing to get out of the meeting.",
        "Acme Payroll, Tue 10:00 PT. VP and CEO joining: senior meeting, lead with business outcomes. ...",
    ),
    "deal.intro_email": DealPrompt(
        "SDR intro email", "Confirms the meeting and introduces the AE, with three pre-call questions.", "Pre-meeting: SDR intro", "email", "SDR, AE in copy",
        "Write a warm, natural email in this order, and nothing else. 1. Open with one warm line that names the meeting and its day and leads into the questions, such as: Ahead of our scheduled introduction on Wed, Nov 11, three quick questions to help us prepare. "
        "2. Ask the 3 questions. Put each question on its own line, starting with its number in bold, like **1)**. Put its options on the next line, each starting with its letter in bold, like **a)**. Leave a blank line between questions. After them, say in one line that a reply like 1c, 2b, 3a is all that's needed. "
        "3. In one short paragraph, say who joins from Beacon and what you've attached. First the AE by name, as the solution expert: if the AE is also the sender, say you're looking forward to joining as their solution expert. Then say what you've attached and why, linking the explainer video and the package one-pager from sales_library, such as: I've also attached a short [explainer video](url) and our [implementation overview](url) for your reference, to give you more context for our call. Each is written as [words](url) so the words are the link, never a bare address. "
        f"Sign off with the sender's first name. Don't mention moving the time: the day-before follow-up covers that. Leave out research about their company, signals and why they might fit: those belong in the brief. Under 150 words. {_RULES}",
        "Hi Dana,\n\nAhead of our scheduled introduction on Tue, Nov 10, three quick questions to help us prepare.\n\n**1)** Typical kickoff-to-go-live length\n**a)** under 2 months  **b)** 2-4  **c)** 4-6  **d)** 6+\n\n"
        "**2)** Most manual phase\n**a)** configuration  **b)** testing  **c)** data migration\n\n**3)** Projects per year\n**a)** under 20  **b)** 20-50  **c)** 50+\n\nA reply like 1c, 2b, 3a is all we need.\n\n"
        "Ada leads our work with teams like yours and is looking forward to joining as your solution expert. I've also attached a short [explainer video](https://example.com/video) and our [implementation overview](https://example.com/overview) for your reference, to give you more context for our call.\n\nBest,\nSam",
    ),
    "deal.thanks_answers": DealPrompt(
        "Thanks for answering", "They answered the pre-call questions.", "Pre-meeting: replies", "email", "SDR, AE in copy",
        f"Thank them in one line, and pick out one thing from their answers that the AE will cover. Under 50 words, same thread. {_RULES}", "Thanks Dana, this helps. Ada will come ready to talk about the Q1 rollout you mentioned.",
    ),
    "deal.followup_not_accepted": DealPrompt(
        "Day before, invite not accepted", "The morning before the meeting, the invite isn't accepted and the questions aren't answered.", "Pre-meeting: day-before follow-up", "email", "SDR",
        f"Same thread. Ask them to confirm tomorrow still works, and repeat the questions in one line. Say that if the time no longer works, they can just reply with a better slot. Under 60 words. {_RULES}", "Hi Dana, does tomorrow at 10 still work? If not, just reply with a better slot. If you have a minute: team size, current tools, and timing.",
    ),
    "deal.followup_accepted": DealPrompt(
        "Day before, invite accepted", "The morning before the meeting, they've accepted and the questions aren't answered.", "Pre-meeting: day-before follow-up", "email", "SDR",
        f"Same thread. Say you're looking forward to it, and repeat the questions in one line so the AE can prepare. Say that if the time no longer works, they can just reply with a better slot. Under 60 words. {_RULES}", "Looking forward to tomorrow, Dana. If the time no longer works, just reply with a better slot. If you have a minute: team size, current tools, and timing.",
    ),
    "deal.reschedule_confirm": DealPrompt(
        "Reschedule, confirmed", "They proposed a time and every Beacon attendee is free.", "Pre-meeting: replies", "email", "SDR",
        f"Confirm the new time in their words, and say the updated invite is coming. Under 40 words. {_RULES}", "Tuesday at 2 works. The updated invite is on its way.",
    ),
    "deal.reschedule_options": DealPrompt(
        "Reschedule, other times", "They proposed a time that doesn't work for every Beacon attendee.", "Pre-meeting: replies", "email", "SDR",
        f"Say that time doesn't work on our side, and offer the slots given, in their time zone. Under 50 words. {_RULES}", "Tuesday at 2 is tricky on our side. Would Wednesday at 10 or Thursday at 3 work?",
    ),
    "deal.cancelled": DealPrompt(
        "They cancelled", "They declined or cancelled.", "Pre-meeting: replies", "email", "SDR",
        f"Thank them for letting us know, and offer the slots given. No pressure and no guilt. Under 50 words. {_RULES}", "Thanks for letting me know. If it's still useful later, Wednesday at 10 or Thursday at 3 are open.",
    ),
    "deal.no_show": DealPrompt(
        "No-show", "The AE confirmed the meeting didn't happen.", "Pre-meeting: no-show", "email", "AE",
        f"Say you missed each other, without blame, and offer the slots given. Under 50 words. {_RULES}", "Looks like we missed each other today. Would Wednesday at 10 or Thursday at 3 work instead?",
    ),
    "deal.mom": DealPrompt(
        "Follow-up or minutes", "After a meeting: what was said, what's next, what's attached.", "After meeting: next-step pack", "email", "AE",
        f"Written for this account and these people. What we heard, in their words; what we agreed; who does what by when; one proof line from proof_points for their industry; each attachment in a line with why. Under 200 words. {_RULES}",
        "Thanks for the time today, Dana. What we heard: ...",
    ),
    "deal.next_meeting_prep": DealPrompt(
        "Next-meeting prep", "For the AE, before the next meeting.", "After meeting: next-step pack", "document", "None (internal)",
        "Objective; who should attend from both sides; the questions to ask, MEDDPICC gaps first; what to show; risks to handle.", "Objective: agree scope of a pilot. Ask: who signs off? ...",
    ),
    "deal.reminder_prospect": DealPrompt(
        "Reminder they asked for", "They said \"remind me\" or \"I'll send the numbers\", and that date's here.", "Commitments", "email", "AE",
        f"Refer to what they said, in their words, and ask one easy question. Under 50 words. {_RULES}", "You asked me to check back after your board meeting. How did it go?",
    ),
    "deal.custom_onepager": DealPrompt(
        "Tailored one-pager", "When the library has nothing suitable.", "After meeting: documents", "document", "AE",
        f"One page for this account: their situation, what changes with Beacon, proof from their industry, next step. {_RULES}", "# Acme Payroll and Beacon\n...",
    ),
    "deal.tech_answers": DealPrompt(
        "Technical and security answers", "Written answers to what they asked.", "After meeting: documents", "document", "AE",
        f"Answer each question they asked, using Beacon facts only. Anything not covered goes in ae_checklist, not the answer. {_RULES}", "Q: Where's data stored?\nA: ...",
    ),
    "deal.roi_prefill": DealPrompt(
        "ROI, numbers they gave", "The numbers from the conversation, with where each came from.", "After meeting: documents", "document", "AE",
        f"List each number they gave, with who said it and when. In US dollars, converting with fx. Never ask the prospect to confirm a currency. {_RULES}", "Implementation team size: 110 FTEs (Dana, 12 Oct).",
    ),
    "deal.roi_model": DealPrompt(
        "ROI model on the template", "Fills in a copy of the library's ROI template.", "After meeting: documents", "sheet", "AE",
        "Return roi_model: {template_link, currency: \"USD\", inputs: [{label, value, unit, source}], assumptions, gaps}. Labels must match the template's. Convert to US dollars with fx. Only numbers they gave or Beacon facts; list the rest in gaps.",
        '{"currency": "USD", "inputs": [{"label": "Implementation team size", "value": 110, "unit": "FTEs", "source": "Dana, call 12 Oct"}]}',
    ),
    "deal.before_after": DealPrompt(
        "Before and after process", "When they walked through or shared their process, or Beacon promised this.", "After meeting: documents", "document", "AE",
        "Their flow step by step in their words. Type each step: Beacon executes / Beacon + your sign-off / Beacon triggers, your system executes / Already automated today / Customer-owned / Needs more detail. "
        "A coverage table, with counts and %, for the whole flow and the first phase. Two charts, \"Today\" and \"With Beacon\": return the steps in flow, and the CRM draws them. Stage tables. What changes for their team. Open items. If their own process map is attached, follow its steps.",
        "## Today\n```mermaid\nflowchart LR\n  A[Inbound data] --> B[Review]\n```",
    ),
    "deal.pilot_proposal": DealPrompt(
        "Pilot proposal", "A draft pilot proposal for the AE to edit.", "After meeting: documents", "document", "AE",
        f"Scope, success criteria, who does what, timeline. Commercial terms only if asked, which sends it to John or Rakesh. {_RULES}", "# Pilot proposal: Acme Payroll\n...",
    ),
    "deal.mandate_questionnaire": DealPrompt(
        "Mandate Questionnaire", "Pre-filled for pilot qualification. Rakesh approves.", "After meeting: documents", "document", "AE",
        "Fill in the Mandate Questionnaire from the deal so far. Leave unknowns blank and list them in ae_checklist.", "Executive sponsor: Dana Lee, VP Services. ...",
    ),
    "deal.delivery_handoff": DealPrompt(
        "Handoff to delivery", "At pilot start and at closed won.", "After meeting: documents", "document", "None (internal)",
        "What was sold, to whom, what they care about, promises made, risks, open items, people and roles.", "Sold: pilot for payroll config. Promised: ...",
    ),
    "deal.deal_note": DealPrompt(
        "Deal note", "Rewritten after every activity, and when the deal watch finds something due.", "Keep it moving", "document", "None (internal)",
        "Where the deal stands in 2-3 lines; what's blocking it; how to keep it warm (content to share, a check-in reason, an event, a reference customer); who else to engage, by buying role; the single next best action with a date.",
        "Demo done, waiting on numbers from Dana. Blocked by no economic buyer yet. ...",
    ),
    "reply_email": DealPrompt(
        "Reply to an email", "The reply agent's suggested answer, on Review & send.", "Replies", "email", "Rep",
        f"Answer what they said. Under 80 words, same thread. {_RULES}", "Thanks Dana. Next Tuesday works. I'll send an invite for 10:00.",
    ),
    "reply_linkedin": DealPrompt(
        "Reply on LinkedIn", "The reply agent's suggested answer to a LinkedIn message.", "Replies", "linkedin", "Rep",
        f"Answer what they said, like a message to someone you've just met. Under 60 words. {_RULES}", "Good to hear from you, Dana. Happy to share how teams like yours handle it. Worth 20 minutes?",
    ),
}
