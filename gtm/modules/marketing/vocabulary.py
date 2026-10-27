"""Steps, stages and windows the marketing views share."""
from __future__ import annotations

from datetime import timedelta

from gtm.modules.accounts.engagement import TOUCHES

# The cohort funnel over accounts marketing added; each step counts the accounts that reached it.
STEPS: tuple[tuple[str, str], ...] = (
    ("added", "MQLs added"),
    ("assigned", "Assigned"),
    ("touched", "First touch"),
    ("demo_scheduled", "Demo scheduled"),
    ("demo_done", "Demo done"),
    ("closed_won", "Won"),
)
MILESTONE_STEPS = ("demo_scheduled", "demo_done", "closed_won")

# The deal stages marketing's pipeline counts, the way Sales Analytics' Overall Performance does:
# a deal counts the first time it reaches a stage inside the range.
PIPELINE_STAGES: tuple[tuple[str, str], ...] = (
    ("demo_scheduled", "Demo scheduled"),
    ("demo_done", "Demo done"),
    ("qualified_lead", "Qualified"),
    ("poc_agreed", "POC agreed"),
    ("poc_wip", "POC WIP"),
    ("poc_done", "POC done"),
    ("commercial_negotiation", "Commercial negotiation"),
    ("workshop_msa", "Workshop / MSA"),
    ("closed_won", "Closed won"),
)

# How long a rep has to touch a lead after it's assigned: the classic 24-hour
# "no activity yet" reminder (app/services/marketing_assignment_tracking.py).
PICKUP_WINDOW = timedelta(hours=24)

__all__ = ["MILESTONE_STEPS", "PICKUP_WINDOW", "PIPELINE_STAGES", "STEPS", "TOUCHES"]
