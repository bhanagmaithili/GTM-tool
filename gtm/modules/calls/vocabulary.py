"""What a rep logs after a call or a touch, and the call screen's prompts.

Every list is a workspace picklist, so sales leadership can change wording,
order, hints and behaviour without a release. Dispositions and LinkedIn
outcomes stay with the prospect (they are prospect fields); these are the
call's own outcome, the quick-note chips, the email and WhatsApp outcomes,
and the call guide's talking points and objection handles.
"""
from __future__ import annotations

from gtm.platform.picklists import PicklistOption as O
from gtm.platform.picklists import FieldMeta, FlagGroup, register

ENTITY = "call"

# The classic order; "default" marks the outcome a new call starts on.
OUTCOMES = register(ENTITY, "outcome", [
    O(value="connected", label="Connected", color="green", hint="You spoke with them"),
    O(value="voicemail", label="Left a voicemail", color="purple", hint="You left a message. Put what you said in the notes."),
    O(value="callback", label="Callback", color="amber", hint="They asked you to call back"),
    O(value="attempted", label="No answer", color="gray", hint="Nobody picked up", flags={"default": True}),
], FieldMeta(title="Call outcomes", description="What a rep picks after a call. Call stats count connected calls from these, so they can be renamed and reordered but not added to.", fixed=True, groups=(FlagGroup("Starts selected", {"default": "New calls start on this outcome"}, one_option=True),)))  # fmt: skip

NOTE_CHIPS = register(ENTITY, "note_chip", [
    O(value="send_follow_up_email", label="Send follow-up email"),
    O(value="booked_meeting", label="Booked meeting"),
    O(value="call_back_later", label="Asked to call back later"),
    O(value="not_right_person", label="Not the right person"),
    O(value="voicemail_left", label="Voicemail left, no callback yet"),
], FieldMeta(title="Quick notes after a call", description="One-tap notes a rep can add to a call log."))  # fmt: skip

# A deal's next step after a call, suggested from its disposition (value = the disposition).
NEXT_STEPS = register(ENTITY, "next_step", [
    O(value="demo_scheduled_booked", label="Prep and send the demo agenda"),
    O(value="meeting_confirmed", label="Confirm attendees and prep for the meeting"),
    O(value="interested_follow_up_required", label="Send a recap and the materials they asked for"),
    O(value="call_back_later_rescheduled", label="Call back at the agreed time"),
    O(value="gatekeeper_connected_to_admin", label="Get routed to the economic buyer"),
    O(value="connected_not_interested", label="Capture objections; decide between nurture and closed lost"),
    O(value="redirected_other_icp", label="Reach out to the redirected contact"),
    O(value="no_answer_busy_signal", label="Try another time or channel"),
    O(value="invalid_number_wrong_number", label="Find a valid phone number"),
    O(value="contact_poor_fit", label="Find a better-fit contact on the account"),
    O(value="do_not_contact_dnc", label="Respect DNC: stop outreach on this contact"),
], FieldMeta(title="Next steps after a call", description="The deal's next step suggested from each call disposition, one per disposition.", fixed=True))  # fmt: skip

# Talking points when the prospect has none of their own. Flags pick the
# personas a point is for ("default" covers everyone else); {account} becomes
# the account's name.
TALKING_POINTS = register(ENTITY, "talking_point", [
    O(value="buyer_why_now", label="Why now for {account}? What's driving this quarter's priorities?", flags={"economic_buyer": True}),
    O(value="buyer_size", label="Sizing the problem: how many teams, and how much manual effort today?", flags={"economic_buyer": True}),
    O(value="buyer_outcome", label="What would a successful outcome look like 90 days in?", flags={"economic_buyer": True}),
    O(value="champion_who", label="Who else on your side needs to see this to move forward?", flags={"champion": True}),
    O(value="champion_peers", label="How are peer teams at similar companies handling this?", flags={"champion": True}),
    O(value="champion_advocate", label="What would it take to get you to advocate internally?", flags={"champion": True}),
    O(value="tech_stack", label="What does your current stack and integration look like?", flags={"technical_evaluator": True}),
    O(value="tech_constraint", label="What's your non-negotiable architecture or security constraint?", flags={"technical_evaluator": True}),
    O(value="tech_poc", label="Do you have a POC process, and what success criteria matter?", flags={"technical_evaluator": True}),
    O(value="any_trigger", label="What triggered looking at this now?", flags={"default": True}),
    O(value="any_decision", label="Who else is involved in the decision?", flags={"default": True}),
    O(value="any_win", label="What would make this a clear win for the team?", flags={"default": True}),
], FieldMeta(title="Talking points", description="Prompts on the call screen when a prospect has none of their own. {account} becomes the account's name.", groups=(FlagGroup("Shown for", {"economic_buyer": "Economic buyers", "champion": "Champions", "technical_evaluator": "Tech evaluators", "default": "Everyone else"}),)))  # fmt: skip

# Objection handles: the label is what they say, the hint is how to answer.
# "all" shows a handle for every persona.
OBJECTIONS = register(ENTITY, "objection", [
    O(value="bad_timing", label="We're not looking right now / bad timing", flags={"all": True},
      hint="Totally fair; a lot of our customers said the same 3 months before they started. Worth 15 minutes to map the ROI so you "
           "have a reference point when priorities shift?"),
    O(value="competitor", label="We already use another tool", flags={"all": True},
      hint="Great, that usually means the basics are covered. Where we see most wins is the gap the current tool leaves. Worth a "
           "20-minute compare?"),
    O(value="send_info", label="Send me information", flags={"economic_buyer": True},
      hint="Happy to, but a 15-minute call tells me what matters to you so I don't send a generic deck. What's the best time this week?"),
    O(value="built_in_house", label="We built this in-house", flags={"technical_evaluator": True},
      hint="Makes sense; the question is usually maintenance cost against focus. Most teams kept the custom layer and replaced the "
           "commodity pieces. Want to see how?"),
], FieldMeta(title="Objection handling", description="What a prospect says, and how to answer it, on the call screen.", template="How to answer", groups=(FlagGroup("Shown for", {"all": "Everyone", "economic_buyer": "Economic buyers", "champion": "Champions", "technical_evaluator": "Tech evaluators"}),)))  # fmt: skip

TOUCH = "touch"

EMAIL_OUTCOMES = register(TOUCH, "email_outcome", [
    O(value="sent", label="Sent", color="amber", hint="You sent an email"),
    O(value="replied", label="Replied", color="green", hint="They replied"),
    O(value="no_response", label="No response", color="gray", hint="No response yet"),
    O(value="meeting_booked", label="Meeting booked", color="purple", hint="A meeting is on the calendar from this thread"),
], FieldMeta(title="Email touch outcomes", description="What a rep logs after an email touch.", fixed=True))  # fmt: skip

WHATSAPP_OUTCOMES = register(TOUCH, "whatsapp_outcome", [
    O(value="sent", label="Message sent", color="amber", hint="You sent a WhatsApp message"),
    O(value="replied", label="Replied", color="green", hint="They replied on WhatsApp"),
    O(value="no_response", label="No response", color="gray", hint="No reply yet"),
    O(value="meeting_booked", label="Meeting booked", color="purple", hint="A meeting is on the calendar from this chat"),
], FieldMeta(title="WhatsApp touch outcomes", description="What a rep logs after a WhatsApp touch.", fixed=True))  # fmt: skip

# Recording states the transcription worker moves through.
RECORDING_DONE = ("ready", "failed")
