"""Deal picklists: defaults the workspace can relabel, recolour, reorder and re-flag.

Values match the legacy app, which still validates some of them on write
(close reasons, stages). Stage behaviour lives in the ``stage_rules`` list,
keyed by stage id, so a workspace can change which stages need a close
reason, a use case or which MEDDPICC evidence, without a deploy.
"""
from __future__ import annotations

from gtm.modules.marketing.channels import MarketingChannels
from gtm.modules.deals import partner_stages
from gtm.platform.picklists import PicklistOption as O
from gtm.platform.picklists import FieldMeta, FlagGroup, register

ENTITY = "deal"

MEDDPICC_FIELDS = (
    "metrics", "economic_buyer", "decision_criteria", "decision_process",
    "paper_process", "identify_pain", "champion", "competition",
)  # fmt: skip
# Asked for by stage rules and kept like the eight, but not MEDDPICC: the score and the forecast don't count them.
EXTRA_FIELDS = ("compelling_event", "budget")
GATED_FIELDS = MEDDPICC_FIELDS + EXTRA_FIELDS
LEVEL_NAMES = ("Not asked", "Identified", "Validated", "Confirmed")

PRIORITIES = register(ENTITY, "priority", [
    O(value="P0", label="P0", color="red", hint="Top priority"),
    O(value="P1", label="P1", color="orange"),
    O(value="P2", label="P2", color="green"),
], FieldMeta(title="Deal priorities", description="The priority tag on deal cards.", fixed=True))  # fmt: skip

HEALTH = register(ENTITY, "health", [
    O(value="green", label="Green", color="green"),
    O(value="yellow", label="Yellow", color="amber"),
    O(value="red", label="Red", color="red"),
], FieldMeta(title="Deal health", description="The health colours a deal can carry.", fixed=True))  # fmt: skip

GEOGRAPHIES = register(ENTITY, "geography", [
    O(value="India", label="India"),
    O(value="America", label="America"),
    O(value="Rest of the World", label="Rest of the World"),
], FieldMeta(title="Geographies", description="A deal's region. Sales Analytics groups everything outside the Americas under Rest of the World.", values_from_label=True))  # fmt: skip

SOURCES = register(ENTITY, "source", [
    O(value="inbound", label="Inbound"),
    O(value="outbound", label="Outbound"),
    O(value="referral", label="Referral"),
    O(value="partner", label="Partner"),
    O(value="event", label="Event"),
    O(value="cold_call", label="Cold Call"),
    O(value="linkedin", label="LinkedIn"),
], FieldMeta(title="Deal sources", description="Where a deal came from. The CRM sets it when the deal is created; reps pick only Referral and Partner. Sales Analytics shows win rate by source."))  # fmt: skip

# The channel list Marketing Inbound leads and marketing deals share, kept where the legacy app keeps it (see
# gtm/modules/marketing/channels.py). Each channel can have its own options, stored as "<key>:<option>";
# "events" and "other" take a detail instead, stored as "events:<name>" / "other:<text>".
MARKETING_SOURCES = register(ENTITY, "marketing_source", [
    O(value="google_ads", label="Google Ads", items=[]),
    O(value="meta_ads", label="Meta Ads", items=[]),
    O(value="reddit_ads", label="Reddit Ads", items=[]),
    O(value="chatgpt_ads", label="ChatGPT Ads", items=[]),
    O(value="twitter_ads", label="Twitter Ads", items=[]),
    O(value="bing_ads", label="Bing Ads", items=[]),
    O(value="quora_ads", label="Quora Ads", items=[]),
    O(value="g2_ads", label="G2 Ads", items=[]),
    O(value="linkedin_ads", label="LinkedIn Ads", items=[]),
    O(value="community", label="Community", items=[]),
    O(value="other", label="Other", flags={"needs_detail": True}),
    O(value="events", label="Events", flags={"needs_event": True}),
], FieldMeta(
    title="Marketing channels",
    description="Where a marketing lead or marketing deal came from. A channel's options (a campaign, an ad set) are a second "
    "dropdown, and picking one is required once a channel has them. Events asks which event, and Other for a description.",
    # As in main: whoever adds a marketing lead can add the campaign it came from.
    items="Options", locked=("other", "events"), anyone_edits=True,
), store=MarketingChannels())  # fmt: skip

CLOSE_REASONS = register(ENTITY, "close_reason", [
    O(value="budget", label="Budget"),
    O(value="timing", label="Timing"),
    O(value="built_in_house", label="Built in-house"),
    O(value="lost_to_competitor", label="Lost to competitor"),
    O(value="no_response", label="No response"),
    O(value="not_a_fit", label="Not a fit"),
    O(value="no_priority", label="No priority"),
    O(value="pricing", label="Pricing"),
    O(value="champion_left", label="Champion left"),
    O(value="poc_failed", label="POC unsuccessful"),
    O(value="terms_not_agreed", label="Terms not agreed"),
    O(value="no_show", label="No Show"),
    O(value="other", label="Other"),
], FieldMeta(title="Close reasons", description="Why a deal was won or lost. Closing a deal checks these values, so they can be renamed and reordered but not added to yet.", fixed=True))  # fmt: skip

USE_CASES = register(ENTITY, "use_case", [
    O(value="Implementation Automation", label="Implementation Automation"),
    O(value="Support and Hypercare Automation", label="Support and Hypercare Automation"),
    O(value="Workflow Automation", label="Workflow Automation"),
    O(value="Product Agent Studio", label="Product Agent Studio"),
    O(value="Cross System Orchestration", label="Cross System Orchestration"),
    O(value="Presales", label="Presales"),
], FieldMeta(title="Use cases", description="What the customer would use Beacon for.", values_from_label=True))  # fmt: skip

MEETING_WITH = register(ENTITY, "meeting_booked_with", [
    O(value="Director", label="Director"),
    O(value="S. Director", label="S. Director"),
    O(value="AVP", label="AVP"),
    O(value="VP", label="VP"),
    O(value="SVP", label="SVP"),
    O(value="Head/Chief", label="Head / Chief"),
], FieldMeta(title="Meeting booked with", description="Who a demo was booked with: the most senior person on the buyer's side.", values_from_label=True))  # fmt: skip

MEETING_FROM = register(ENTITY, "meeting_booked_from", [
    O(value="Email", label="Email"),
    O(value="Call", label="Call"),
    O(value="LinkedIn", label="LinkedIn"),
], FieldMeta(title="Meeting booked from", description="The channel that booked the demo.", values_from_label=True))  # fmt: skip

MEDDPICC_LEVELS = register(ENTITY, "meddpicc_level", [
    O(value="0", label="Not Started", color="gray"),
    O(value="1", label="Identified", color="amber"),
    O(value="2", label="Validated", color="blue"),
    O(value="3", label="Confirmed", color="green"),
], FieldMeta(title="MEDDPICC levels", description="How far each MEDDPICC dimension is proven.", fixed=True))  # fmt: skip

MEDDPICC_DIMENSIONS = register(ENTITY, "meddpicc_dimension", [
    O(value="metrics", label="Metrics", hint="The quantifiable business outcomes Beacon can deliver."),
    O(value="economic_buyer", label="Economic Buyer", hint="The person with discretionary budget who decides when the deal closes."),
    O(value="decision_criteria", label="Decision Criteria", hint="The technical, economic and vendor factors they will judge us against."),
    O(value="decision_process", label="Decision Process", hint="The process, timeline and people for the final decision."),
    O(value="paper_process", label="Paper Process", hint="Legal, procurement and security steps to a signed contract."),
    O(value="identify_pain", label="Identified Pain", hint="The acute business problem driving urgency for change."),
    O(value="champion", label="Champion", hint="The internal advocate who sells on our behalf and shares intelligence."),
    O(value="competition", label="Competition", hint="The alternatives: rival vendors, building in-house, or doing nothing."),
    O(value="compelling_event", label="Compelling Event", hint="The dated event that makes them act now, and what happens if they miss it."),
    O(value="budget", label="Budget", hint="Money set aside for this, how much, and whose budget it is."),
], FieldMeta(title="MEDDPICC dimensions", description="The eight dimensions and the question each one answers, then Compelling Event and Budget: stage rules can ask for those two, but the score and the forecast don't count them.", fixed=True))  # fmt: skip

# What each level means for each item: AEs see it when they choose a level, and Beacon AI reads the deal's notes against
# it before it says they back a level. Values are "<item>:<level>". The Head of Sales' wording (MEDDPICC levels and stage
# rules, 2 Nov 2026); Compelling Event and Budget are drafts the Head of Sales hasn't reviewed yet.
_DEFINED = {
    "metrics": ("We know which numbers matter to them (time to go-live, hours per project, backlog). No specific numbers provided.",
                'The sponsor has given their current figures and a target, e.g. "go-lives take 90 days, we want 45".',
                "The economic buyer or project sponsor has agreed the business case (our ROI model or success numbers) in writing."),
    "economic_buyer": ("We know who should hold the budget, by name or title, from the champion or the org chart.",
                       "Someone on their side has confirmed that person owns the budget and signs off, and we know what they care about.",
                       "We've met the economic buyer, and they've said they support going ahead, on a call or in writing. The economic buyer has confirmed the budget is available."),
    "decision_criteria": ("We have a rough idea of what they'll judge us on (integrations, security, time to value) from early conversations.",
                          "The buyer has listed their criteria explicitly, and we know where we stand on each.",
                          "The criteria are written down and agreed (e.g. POC success criteria), and the buyer has said we meet them."),
    "decision_process": ("We roughly know how they buy: who's involved and a rough timeline.",
                         "The buyer has walked us through each step, who's involved at each one, and the dates. These steps must be detailed in the CRM.",
                         "The buyer has agreed a joint plan with dates up to signature, and is keeping to it."),
    "paper_process": ("We know legal, procurement and security will be involved.",
                      "We know the actual steps (security review, MSA, procurement, vendor setup), who owns each, and how long each takes. We understand the PO process and who runs it, and whether they need Beacon set up in their systems (SAP, Ariba, etc.).",
                      "The paperwork is under way against a date: the MSA is with legal, the security review has started, and a signature date is agreed. The length of each step is known, and the customer has agreed a target date for closing."),
    "identify_pain": ("We think they have a problem we solve, from research or a first conversation.",
                      "The buyer has described the pain in their own words, with its cost or impact, and more than one person feels it.",
                      "The buyer has agreed it's a priority to fix now, and the economic buyer has said it's worth paying to fix. The pain of doing nothing has been reviewed and socialized."),
    "champion": ("Someone on their side is friendly and engaged with us, and helps move procedural items forward quickly.",
                 "That person has influence, has acted for us (introduced people, shared inside information, set up meetings), and gains if we win.",
                 "The champion is actively selling for us inside: they've brought us to the economic buyer and are pushing the decision through."),
    "competition": ("We know the likely alternatives: another vendor, building it themselves, or doing nothing.",
                    "The buyer has told us what else they're considering and where we stand against each.",
                    "We know why they'd pick us over each alternative and the buyer agrees, or the alternatives are out. If it's the status quo, we know whether it's fear of doing anything (incumbent bias) or fear of making a mistake (indecision)."),
    "compelling_event": ("We know of a date or event that could make them act: a go-live, a renewal, a board target, a new leader's first 90 days.",
                         "The buyer has told us the event, its date, and what happens if they miss it.",
                         "The economic buyer or project sponsor has agreed the event sets the timeline, on a call or in writing, and our plan works back from it."),
    "budget": ("We know roughly what this costs them today, or where the money would come from.",
               "Someone on their side has said budget is available for this, with an amount or range and whose budget it is.",
               "The economic buyer has confirmed the budget is approved for this purchase, and it covers our price."),
}  # fmt: skip
MEDDPICC_DEFINITIONS = register(ENTITY, "meddpicc_definition", [
    O(value=f"{dimension.value}:{level}", label=f"{dimension.label}: {LEVEL_NAMES[level]}", hint=_DEFINED[dimension.value][level - 1])
    for dimension in MEDDPICC_DIMENSIONS for level in (1, 2, 3)
], FieldMeta(title="MEDDPICC level definitions", description="What each level means for each item. AEs see it when they choose a level, and Beacon AI reads a deal's notes against it before it says they back a level.", fixed=True))  # fmt: skip


# The flag for each level a stage can ask of an item: gate_<item> is Identified, as it was before stages asked for a level.
LEVEL_SUFFIX = {1: "", 2: "_validated", 3: "_confirmed"}


def gate_flag(field: str, level: int) -> str:
    return f"gate_{field}{LEVEL_SUFFIX[level]}"


def _gate(**levels: int) -> dict[str, bool]:
    return {gate_flag(field, level): True for field, level in levels.items()}


# Behaviour per stage id. Flags: needs_note (a rep moving a deal here leaves a stage note), shows_close_date, requires_close_reason,
# asks_close_reason, requires_use_case, gate_<item>[_validated|_confirmed] (the level the AE's MEDDPICC must reach, backed
# by the notes, to move a deal here; stages add up),
# requires_value (a deal without a value is asked for one on the move),
# requires_first_year_acv (the move records what the first year is worth: the
# sales plan measures AEs on it, and only admins and the Head of Sales change
# it once a deal is won), starts_converted_prospects (where "Convert to deal"
# on a prospect begins), and for win rates: counts_as_lost (always a loss) and
# lost_after_qualified (a loss once the deal had been qualified; before that, a
# disqualification).
_LEVEL_GROUPS = tuple(
    FlagGroup(f"MEDDPICC: {dimension.label}", {gate_flag(dimension.value, level): LEVEL_NAMES[level] for level in (1, 2, 3)}, single=True, none="Not asked",
              help="The level the AE's MEDDPICC must reach, with notes that back it, before a deal moves here. Stages add up: a deal also needs what earlier stages ask.")
    for dimension in MEDDPICC_DIMENSIONS
)  # fmt: skip
STAGE_RULES = register(ENTITY, "stage_rules", [
    O(value="discovery_done", label="Discovery Done", flags=_gate(identify_pain=1)),  # whatever moving a deal to Demo done asks, Discovery done asks too
    O(value="demo_done", label="Demo Done", flags=_gate(identify_pain=1)),
    O(value="qualified_lead", label="Qualified Lead",
      flags={"shows_close_date": True, "requires_value": True, "requires_use_case": True, "starts_converted_prospects": True, **_gate(identify_pain=2, competition=1)}),
    O(value="poc_agreed", label="POC Agreed", flags={"shows_close_date": True, "requires_value": True, **_gate(metrics=2, champion=1, economic_buyer=1, compelling_event=3, budget=2)}),
    O(value="poc_wip", label="POC WIP", flags={"shows_close_date": True, "requires_value": True, **_gate(champion=2, economic_buyer=2, decision_criteria=2)}),
    O(value="poc_done", label="POC Done", flags={"shows_close_date": True, "requires_value": True, **_gate(decision_process=2, decision_criteria=2, budget=3)}),
    O(value="commercial_negotiation", label="Commercial Negotiation",
      flags={"shows_close_date": True, "requires_value": True, **_gate(economic_buyer=3, champion=3, paper_process=1)}),
    O(value="msa_review", label="Workshop/MSA", flags={"shows_close_date": True, "requires_value": True, **_gate(paper_process=2, decision_process=3)}),
    O(value="closed_won", label="Closed Won", flags={"shows_close_date": True, "asks_close_reason": True, "requires_first_year_acv": True, "needs_note": True}),
    O(value="closed_lost", label="Closed Lost", flags={"shows_close_date": True, "requires_close_reason": True, "counts_as_lost": True, "needs_note": True}),
    O(value="churned", label="Churned", flags={"shows_close_date": True, "needs_note": True}),
    O(value="not_a_fit", label="Not a Fit", flags={"requires_close_reason": True, "lost_after_qualified": True, "needs_note": True}),
    O(value="cold", label="Cold", flags={"requires_close_reason": True, "lost_after_qualified": True, "needs_note": True}),
    O(value="on_hold", label="On Hold", flags={"asks_close_reason": True, "needs_note": True}),
    O(value="nurture", label="Nurture", flags={"lost_after_qualified": True, "needs_note": True}),
    O(value="reprospect", label="Reprospect", flags={"needs_note": True}),
    *(O(value=str(rule["value"]), label=str(rule["label"]), flags=dict(rule["flags"])) for rule in partner_stages.STAGE_RULES),  # type: ignore[call-overload]
], FieldMeta(title="Stage rules", description="What a deal needs at each stage.", section="pipeline", groups=(FlagGroup("Stage note", {"needs_note": "Needs a note"}, help="A rep moving a deal here says what happened, why, and whether to keep watching it for intent. Moves by agents and imports are exempt."), FlagGroup("Close date", {"shows_close_date": "Shows the close date"}), FlagGroup("Close reason", {"requires_close_reason": "Required", "asks_close_reason": "Asked for"}, single=True, none="Not asked"), FlagGroup("Use case", {"requires_use_case": "A use case is required"}), FlagGroup("Value", {"requires_value": "A value is required"}, help="A deal without a value is asked for one when it moves here, so the pipeline and the forecast have a number."), FlagGroup("First-year ACV", {"requires_first_year_acv": "The first-year ACV is required"}, help="What the deal counts toward its AE's quota on the sales plan. The move asks for it, starting from the deal's value."), FlagGroup("Counts as", {"counts_as_lost": "Lost", "lost_after_qualified": "Lost once qualified"}, single=True, none="Neither", help="Decides win rate: a lost deal counts against it. “Lost once qualified” counts as lost only if the deal had been qualified; earlier it's a disqualification, which doesn't."), FlagGroup("Converted prospects", {"starts_converted_prospects": "Converting a prospect starts the deal here"}, one_option=True), *_LEVEL_GROUPS)))  # fmt: skip

# Email starters on the deal page. The label names the template; the hint is
# its text: the first line is the subject. {account} and {ae} are filled in.
EMAIL_TEMPLATES = register(ENTITY, "email_template", [
    O(value="follow_up", label="Follow-up",
      hint="Following up on {account}\n\nHi,\n\nFollowing up on our conversation around {account}. The next best step from our side is:\n\n\nDoes this still work for you?\n\nBest,\n{ae}"),
    O(value="recap", label="Recap",
      hint="Recap and next steps: {account}\n\nHi,\n\nQuick recap from our discussion:\n\n- Current priority:\n- Beacon fit:\n- Agreed next step:\n\nPlease confirm if I captured this correctly.\n\nBest,\n{ae}"),
    O(value="pricing", label="Pricing",
      hint="Pricing next steps for {account}\n\nHi,\n\nSharing the pricing and next-step context for {account}.\n\nRecommended next step:\n\nOpen questions:\n\nBest,\n{ae}"),
], FieldMeta(title="Email starters", description="Templates in the deal's email composer. The first line is the subject; {account} and {ae} are filled in.", template="Email"))  # fmt: skip

# "Create with Zippy" on a deal: the label is the menu item, the hint the
# request handed to Zippy. {account}, {stage}, {ae} and {value} are filled in.
ZIPPY_DOCUMENTS = register(ENTITY, "zippy_document", [
    O(value="proposal", label="Business proposal",
      hint="Create a business proposal for {account}. Deal stage: {stage}. AE: {ae}. Deal value: {value}."),
    O(value="nda", label="NDA (India jurisdiction)", hint="Draft an NDA for {account}, India jurisdiction. AE: {ae}."),
    O(value="roi", label="ROI analysis", hint="Generate an ROI analysis for {account}. AE: {ae}."),
    O(value="poc_kickoff", label="PoC kickoff", hint="Create a PoC Kickoff document for {account}. AE: {ae}."),
    O(value="poc_demo", label="PoC demo deck", hint="Create a PoC Demo PPT for {account}. AE: {ae}."),
    O(value="mom", label="Minutes of meeting", hint="Create a MOM for {account}. AE: {ae}."),
], FieldMeta(title="Create with Zippy: deal documents", description="Documents Zippy drafts from a deal. {account}, {stage}, {ae} and {value} are filled in.", template="What Zippy is asked"))  # fmt: skip
