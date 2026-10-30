"""The sections, motions and states sourcing works in. Agent logic and ICP rules live in Studio, never here."""
from __future__ import annotations

from typing import Literal, get_args

Section = Literal["sales", "partner"]
Motion = Literal["M1", "M2", "M3", "M4"]

SECTION_OF: dict[str, str] = {"M1": "sales", "M2": "sales", "M4": "sales", "M3": "partner"}
SECTION_LABELS: dict[str, str] = {"sales": "Sales Account Sourcing", "partner": "Partnership Account Sourcing"}
MOTION_LABELS: dict[str, str] = {"M1": "M1 Enterprise", "M2": "M2 Mid-market & SMB", "M3": "M3 SI partners", "M4": "M4 Support automation"}
MOTIONS: tuple[str, ...] = get_args(Motion)
REVIEW_CAPABILITY: dict[str, str] = {"sales": "review_sales_sourcing", "partner": "review_partner_sourcing"}

# What waits for a person in Account Research, and so what a queue shows until someone asks for another status.
OPEN_STATUSES: tuple[str, ...] = ("pending_review", "rework_requested", "resubmitted")
# In Account Backlog with no owner yet: a freshly approved account, or one moved over from the old deal stage.
UNASSIGNED_STATUSES: tuple[str, ...] = ("approved", "backlog")
IgnoreReason = Literal["not_a_fit", "review_later", "duplicate", "other"]
IGNORE_ANSWERS: dict[str, str] = {"not_a_fit": "ignore: not a fit", "review_later": "ignore: review later", "duplicate": "ignore: duplicate", "other": "ignore: other"}

RESEARCH_SLOT = "sourcing.research"
REVIEW_SLOT = "sourcing.review_loop"
# M3's own workflow when one is set (spec 9.1); until then the research workflow runs it, as it takes the motion.
PARTNER_SLOT = "partner.research"

# A Studio run's states. "queued" is ours: the tick starts it within a minute.
ACTIVE_RUN_STATES: tuple[str, ...] = ("queued", "running")

RUN_TIMEOUT_MINUTES = 120
# A scheduled run that misses this window (the worker was down) waits for the next working day, rather than starting mid-afternoon.
SCHEDULE_WINDOW_MINUTES = 15

# What Test run starts with (spec 9.2); each is editable before starting.
TEST_RUN_DEFAULTS: dict[str, int] = {"target_qualified": 5, "max_researched": 15, "max_rounds": 4}

# Months unless it says otherwise; editable in Settings (spec 9.3).
WINDOW_KEYS: tuple[str, ...] = ("not_a_fit", "review_later", "churned", "cold", "closed_lost", "on_hold", "backlog_floor")
DEFAULT_WINDOWS: dict[str, int] = {"not_a_fit": 6, "review_later": 3, "churned": 12, "cold": 3, "closed_lost": 6, "on_hold": 3, "backlog_floor": 200}
DEFAULT_MOTION: dict[str, object] = {
    "target_qualified": 20, "max_researched": 60, "max_rounds": 6, "run_time": "09:00", "timezone": "America/Los_Angeles", "sources": [], "enabled": False,
}  # fmt: skip

VERDICTS: tuple[str, ...] = ("Target", "Needs review", "Non-target")
CONFIDENCES: tuple[str, ...] = ("low", "medium", "high")
TIERS: tuple[str, ...] = ("A", "B", "C")
