"""The sections, motions and states sourcing works in. Agent logic and ICP rules live in Studio, never here."""
from __future__ import annotations

from collections.abc import Callable
from typing import Literal, get_args

Section = Literal["sales", "partner"]
Motion = Literal["M1", "M2", "M3", "M4", "M5"]

# M3 and M5 targets belong to Partnerships (spec 46.6). M5 comes back from partner research; it has no run of its own.
SECTION_OF: dict[str, str] = {"M1": "sales", "M2": "sales", "M4": "sales", "M3": "partner", "M5": "partner"}
SECTION_LABELS: dict[str, str] = {"sales": "Sales Account Sourcing", "partner": "Partnership Account Sourcing"}
MOTION_LABELS: dict[str, str] = {"M1": "M1 Enterprise", "M2": "M2 Mid-market & SMB", "M3": "M3 SI partners", "M4": "M4 Support automation", "M5": "M5 Partners"}
# The motions that run on a schedule and have settings of their own.
MOTIONS: tuple[str, ...] = ("M1", "M2", "M3", "M4")
# Every motion a result may carry.
RESULT_MOTIONS: tuple[str, ...] = get_args(Motion)
REVIEW_CAPABILITY: dict[str, str] = {"sales": "review_sales_sourcing", "partner": "review_partner_sourcing"}


def may_review(can: Callable[[str], bool], section: str) -> bool:
    """Reviewing a section's sourcing: its own capability, and for Partner sourcing also working in Partnerships (spec 46.1)."""
    return can(REVIEW_CAPABILITY[section]) and (section != "partner" or can("partner_workspace"))

# What waits for a person in Account Research, and so what a queue shows until someone asks for another status.
OPEN_STATUSES: tuple[str, ...] = ("pending_review", "rework_requested", "resubmitted")
# A queue also shows Agency accounts with real intent, which go to the backlog on Approve like any other, and have their own Ignore and Revisit (spec 31.8).
AGENCY_REVIEW = "agency_review"
RETURNS_TO = "returns_to"  # a routing note: research asked for on a row waiting for this decision comes back to it
SHOWN_STATUSES: tuple[str, ...] = (*OPEN_STATUSES, AGENCY_REVIEW)
# What the re-research button sends Studio. A request rather than something a person said, so it isn't counted as a comment.
RESEARCH_REQUEST = "refresh evidence"
# In Account Backlog with no owner yet: a freshly approved account, or one moved over from the old deal stage.
UNASSIGNED_STATUSES: tuple[str, ...] = ("approved", "backlog")
IgnoreReason = Literal["not_a_fit", "review_later", "duplicate", "other"]

# What a run started from the Partnerships workspace may use: its own partner.* jobs, and the ones both workspaces share (spec 46.7, 46.12).
PARTNER_SLOT_PREFIX = "partner."
SHARED_SLOTS: frozenset[str] = frozenset({"events.participation", "intent.event_page_finder", "prospecting.fix"})

RESEARCH_SLOT = "sourcing.research"
# M3's own workflow when one is set (spec 9.1); until then the research workflow runs it, as it takes the motion.
PARTNER_SLOT = "partner.research"

# A Studio run's states. "queued" is ours: the tick starts it within a minute.
ACTIVE_RUN_STATES: tuple[str, ...] = ("queued", "running")

# How long a run has to post its result before it's marked no_result (spec 29.2). Prospecting's is per 10 accounts. Settings can change each.
DEFAULT_MAX_RUN_MINUTES: dict[str, int] = {"deal_cycle": 30, "prospecting": 10, "sourcing.research": 180, "partner.research": 180, "intent.tracking": 180, "partner.intent": 180, "events.participation": 120}
DEFAULT_AGENT_MAX_RUN_MINUTES = 30
# After a webhook doesn't answer 200 (spec 29.1). After these, it's failed_to_start.
START_RETRY_SECONDS: tuple[int, ...] = (30, 120, 600)
# A scheduled run that misses this window (the worker was down) waits for the next working day, rather than starting mid-afternoon.
SCHEDULE_WINDOW_MINUTES = 15

# What Test run starts with (spec 9.2); each is editable before starting.
TEST_RUN_DEFAULTS: dict[str, int] = {"target_qualified": 5, "max_researched": 15, "max_rounds": 4}

# Months unless it says otherwise; editable in Settings (spec 9.3).
WINDOW_KEYS: tuple[str, ...] = ("not_a_fit", "review_later", "churned", "cold", "closed_lost", "on_hold", "backlog_floor")
DEFAULT_WINDOWS: dict[str, int] = {"not_a_fit": 6, "review_later": 3, "churned": 12, "cold": 3, "closed_lost": 6, "on_hold": 3, "backlog_floor": 200}
DEFAULT_MOTION: dict[str, object] = {
    "target_qualified": 20, "max_researched": 60, "max_rounds": 6, "run_time": "09:00", "timezone": "America/Los_Angeles", "sources": [], "enabled": False,
    # The most Exa searches one run may make (a count of search calls, not page contents): sent to Studio as limits.exa_searches_per_run (Rakesh, 10 Nov).
    "exa_searches_per_run": 120,
}  # fmt: skip
# A CRM Test run is cheap: it never gets more than this, whatever the motion's own limit.
TEST_RUN_EXA_SEARCHES = 30

VERDICTS: tuple[str, ...] = ("Target", "Needs review", "Non-target")
CONFIDENCES: tuple[str, ...] = ("low", "medium", "high")
TIERS: tuple[str, ...] = ("A", "B", "C")
