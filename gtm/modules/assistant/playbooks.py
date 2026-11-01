"""Starters: the jobs Zippy does most often, one click away, written for the page and the person's role.

Each one is what the person "says" plus the instructions that make the answer
consistent, and how hard Zippy should think: most run at low effort (cheap and
quick); the few that read a whole meeting and draft several changes get more.
"""
from __future__ import annotations

from dataclasses import dataclass

from gtm.platform.identity import ADMIN_ROLES


@dataclass(frozen=True)
class Playbook:
    key: str
    label: str
    ask: str  # what appears as the person's message
    instructions: str
    where: str  # "deal", "account", "prospect", "meeting", "call" or "home"
    roles: tuple[str, ...] = ()  # empty: everyone
    deep: bool = False  # more effort: reads more and drafts several changes


ADMINS = tuple(sorted(ADMIN_ROLES))  # admin-level: the Head of Sales and the CEO included
SALES = ("ae", "sdr", "agency", *ADMINS)
LEADS = ADMINS
REPS = ("ae", "sdr", *ADMINS)

# A phone call checked against the team's own bar, as the comp plan and the BDR Training Manual set it. Kept tight: the
# answer and its cards share one output budget with the model's thinking.
DEBRIEF = ("Read the call with get_call (with its transcript), then the prospect, and the deal if there is one. Use search_knowledge "
           "once, for the team's qualification bar, and again only if an objection came up that the team has an answer for. Write at "
           "most 15 lines: what happened, in two lines; the qualification check, one line each, met, missing or unclear with a few quoted "
           "words (someone at VP level or above on the call, the economic buyer known, real pain, a plan to act within 6-8 months, ROI "
           "visible from their numbers, and the motion the account fits: M1, M2 or M4); then two coaching notes for the rep, one line "
           "each, tied to the training manual or the SOP. Propose at most four cards: the prospect's disposition and next follow-up, the "
           "deal's next step with any MEDDPICC evidence (only when there's a deal), one task for what was promised, and a short "
           "follow-up email.")

PLAYBOOKS = [
    # Home: the person's own work.
    Playbook("plan_day", "Plan my day", "What should I focus on today?",
             "Use my_day. Give the five things that matter most today in order, each with why and a link; then anything overdue worth "
             "dropping. Offer tasks for anything missing, as cards.", "home"),
    Playbook("plan_standing", "Where do I stand?", "Where do I stand on my plan this month, and what do I need to hit the next line?",
             "Use get_plan. Lead with the number that matters (an SDR's points against quota, an AE's first-year ACV against the quarter) and "
             "the next line to reach. Say what it takes in plain counts (e.g. two M1 meetings or three M2s), using the plan's points per motion. "
             "Flag first meetings waiting on an AE's call, and which activity target is furthest behind the gate. Never mention pay or money "
             "a rep earns; the CRM counts attainment only.", "home", REPS),
    Playbook("call_first", "Who should I call first?", "Who should I call first right now?",
             "Use list_prospects (my follow-ups due today or overdue, then ones never called with a phone). Prefer people whose time zone "
             "is in business hours now. Give up to eight, each with one line on why and what to open with.", "home", ("sdr", "agency", *ADMINS)),
    Playbook("deals_attention", "Deals that need me", "Which of my deals need attention this week?",
             "Use list_deals with needs_attention and over_stage_limit for me. Rank by value and risk; for each give the one thing to do next. "
             "Offer next-step updates or tasks as cards only where the next move is clear.", "home", ("ae", *ADMINS)),
    Playbook("pipeline_week", "What changed this week", "What changed in the pipeline this week, and what needs my attention?",
             "Use pipeline_report movement (7 days) and risks. Lead with the numbers that moved (new, advanced, won, lost, pushed), then "
             "the five riskiest deals with the reason and the owner. No cards.", "home", LEADS),
    Playbook("attainment", "Quota and coverage", "Where is the team against quota this quarter, and is our pipeline coverage enough?",
             "Use get_attainment for this quarter. Lead with team attainment and coverage, then each AE in one line (attainment, coverage, the "
             "deal that would move them most). Name who's behind and the one thing to do about each. No cards.", "home", LEADS),
    Playbook("forecast", "Forecast this quarter", "Where do we stand on this quarter's forecast?",
             "Use pipeline_report forecast for this quarter. Give won so far, commit, best case and pipeline with counts, the AEs' split, "
             "and the deals that swing it.", "home", LEADS),
    Playbook("inbound", "How inbound is doing", "How is inbound doing this month, and which leads are waiting on us?",
             "Use marketing_report for 30 days. Give leads added, pickup time against the window, the funnel to won and the best channels; "
             "then leads still waiting for a first touch.", "home", ("marketing", "marketing_head", *ADMINS)),
    # Deal page.
    Playbook("deal_brief", "Brief me", "Brief me on this deal.",
             "Use get_deal and start from what the agents wrote, saying where they haven't yet. Five lines at most: where it stands and since "
             "when, the last real touch, the next step and its date, the biggest MEDDPICC gap, the main risk, any open commitment that's overdue "
             "and any open alert. Then the single most useful next action: the note's, unless something newer changes it.", "deal"),
    Playbook("deal_next", "What's missing?", "What's missing to move this deal to the next stage?",
             "Use get_deal and the stage rules your tools enforce. List what the next stage needs that isn't there yet (evidence, close "
             "date, next step, stakeholders) and how to get each. Offer tasks as cards.", "deal"),
    Playbook("deal_follow_up", "Draft a follow-up", "Draft a follow-up email for this deal.",
             "Use get_deal and its latest meeting or email thread. Write a short follow-up to the right stakeholders that recaps what was "
             "agreed and asks for the next step, as a propose_email card. If search_library (for_customer, the deal's stage) has a piece that "
             "helps the next step, link one.", "deal"),
    Playbook("deal_from_meeting", "Update from the last meeting", "Update this deal from the last meeting.",
             "Use get_deal, then get_meeting on its most recent held meeting. Propose, as cards: the meeting's outcome and next steps, the "
             "deal's next step with a date, MEDDPICC evidence the meeting gave (quote it briefly), tasks for commitments not already open on "
             "the deal, and a follow-up email. Say what you couldn't find.", "deal", deep=True),
    # Meeting page.
    Playbook("meeting_prep", "Prep me", "Prep me for this meeting.",
             "Use get_meeting, then the account or deal, and search_knowledge for how the team runs this meeting (the SOP, the persona, the "
             "motion's qualification bar). Give: who's coming and their roles, what they care about, where the deal stands, what happened "
             "last time, the qualification gaps to close (economic buyer, pain, a plan within 6-8 months, ROI), three questions to ask, and "
             "how to run it for its level. Link the Data room's deck or battlecard for it if search_library has one. Keep it to one screen.",
             "meeting"),
    Playbook("meeting_debrief", "Log it and update the deal", "Log this meeting and update the deal.",
             "Use get_meeting (with what tl;dv captured) and its deal. Propose, as cards: the outcome, notes and next steps; the deal's next "
             "step and MEDDPICC evidence; tasks for commitments not already open on the deal; a follow-up email. Say what you couldn't find.",
             "meeting", deep=True),
    # Prospect page.
    Playbook("prospect_call", "Prep a call", "Prep me for a call with this prospect.",
             "Use get_prospect and their account, and search_knowledge for this persona's talking points, the must-ask qualifying "
             "questions and the proof point for their vertical. Give a two-line opener tied to their role and company, the qualifying "
             "questions to ask (the team's must-asks first), the two objections most likely here with the team's answers, and the proof "
             "point to use. Mention their local time.", "prospect", SALES),
    Playbook("prospect_last_call", "Debrief my last call", "Debrief my last call with this prospect.",
             f"Use get_call with this prospect's id for their latest recorded call. {DEBRIEF}", "prospect", SALES),
    Playbook("prospect_email", "Write a first email", "Write a first email to this prospect.",
             "Use get_prospect and their account. Write it the way this team writes a new email, as a propose_email card.", "prospect", SALES),
    Playbook("prospect_linkedin", "Write a LinkedIn note", "Write a LinkedIn connection note for this prospect.",
             "Use get_prospect and their account. Write it the way this team writes a connection note, and give the text in your answer (no card).", "prospect", SALES),
    # Account page.
    Playbook("account_brief", "Brief me", "Brief me on this account.",
             "Use get_account. Give fit and intent, who we know and where they sit, open deals, the last touches, and the best next move.", "account"),
    Playbook("account_people", "Who to target", "Who should we be talking to at this account?",
             "Use get_account. Compare the people we have with Beacon's buyer personas, name the gaps by role, and suggest who to work "
             "first and through which lane.", "account"),
    # A recorded call, from the call history.
    Playbook("call_debrief", "Debrief this call", "Debrief this call.", DEBRIEF, "call", SALES),
]

BY_KEY = {playbook.key: playbook for playbook in PLAYBOOKS}


def for_page(where: str, role: str) -> list[Playbook]:
    return [p for p in PLAYBOOKS if p.where == where and (not p.roles or role in p.roles)]
