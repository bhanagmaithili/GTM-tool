"""Meeting picklists: defaults the workspace can relabel, recolour, reorder and re-flag.

Values match the legacy app, which still stores them: meeting types, the status
column (outcomes) and the L1/L2/L3 call levels of the Sales SOP.
"""
from __future__ import annotations

from gtm.platform.picklists import PicklistOption as O
from gtm.platform.picklists import FieldMeta, register

ENTITY = "meeting"

TYPES = register(ENTITY, "type", [
    O(value="discovery", label="Discovery", color="blue"),
    O(value="demo", label="Demo", color="purple"),
    O(value="poc", label="POC", color="teal"),
    O(value="qbr", label="QBR", color="amber"),
    O(value="roi_review", label="ROI review", color="green"),
    O(value="event_meeting", label="Event meeting", color="orange", hint="A meeting at an event booth. It never starts a deal by itself."),
    O(value="other", label="Other", color="gray"),
], FieldMeta(title="Meeting types", description="The kind of meeting.", fixed=True))  # fmt: skip

# What happened. Stored in meetings.status; "scheduled" means nothing is logged yet.
# Flags: held (the meeting happened, so it counts as held and can move the deal on),
# closed (it is off the upcoming list even if its date is still ahead).
OUTCOMES = register(ENTITY, "outcome", [
    O(value="completed", label="Held", color="green", hint="It happened.", flags={"held": True, "closed": True}),
    O(value="no_show", label="No-show", color="red", hint="They didn't join.", flags={"closed": True}),
    O(value="rescheduled", label="Rescheduled", color="amber", hint="It moved to another time.", flags={"closed": True}),
    O(value="cancelled", label="Cancelled", color="gray", hint="It won't happen.", flags={"closed": True}),
], FieldMeta(title="Meeting outcomes", description="What happened at a meeting. Held is a meeting that happened.", fixed=True))  # fmt: skip

# The Sales SOP's prep levels (stage 04). The hint is the playbook: first line who
# it's for, then "Run it as:" and "Next:" lines the meeting page shows as guidance.
CALL_LEVELS = register(ENTITY, "call_level", [
    O(value="L1", label="L1", color="blue",
      hint="Solo Director or VP of Implementation, Delivery or PS.\n"
           "Run it as: deep discovery, a high-level demo, output glimpses only.\n"
           "Next: book a Demo Deep Dive with a larger audience."),
    O(value="L2", label="L2", color="purple",
      hint="A larger group: two or more people from their side.\n"
           "Run it as: moderate discovery and a deep platform demo, output only.\n"
           "Next: book a technical deep dive with an exec looped in."),
    O(value="L3", label="L3", color="orange",
      hint="SVP-plus executives.\n"
           "Run it as: light, embedded discovery, brand vision first, then a deep demo, output only.\n"
           "Next: book an L1-style discovery and demo, then loop in Operations."),
], FieldMeta(title="Call levels (Sales SOP)", description="The L1 to L3 prep levels. The playbook's first line says who it's for, then \"Run it as:\" and \"Next:\" lines.", fixed=True, template="Playbook"))  # fmt: skip

# "Create with Zippy" on a meeting: the hint is the request; {account}, {date},
# {type} and {attendees} are filled in.
ZIPPY_DOCUMENTS = register(ENTITY, "zippy_document", [
    O(value="mom", label="Minutes of meeting",
      hint="Draft the minutes of our {type} meeting with {account} on {date}. Attendees: {attendees}. "
           "Cover what we discussed, decisions, open questions and next steps with owners and dates."),
    O(value="poc_kickoff", label="PoC kick-off deck",
      hint="Create a PoC kick-off deck for {account} after our {type} meeting on {date}: scope, success criteria, "
           "timeline, roles on both sides and how we'll measure the outcome."),
    O(value="proposal", label="Business proposal",
      hint="Write a business proposal for {account} based on our {type} meeting on {date}: their problem, "
           "how Beacon solves it, expected outcomes, commercials to discuss and next steps."),
], FieldMeta(title="Create with Zippy: meeting documents", description="Documents Zippy drafts from a meeting. {account}, {date}, {type} and {attendees} are filled in.", template="What Zippy is asked"))  # fmt: skip
