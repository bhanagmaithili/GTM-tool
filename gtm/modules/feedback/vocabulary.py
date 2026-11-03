"""The board's stages, the tabs they sit on, and what a task can be."""
from __future__ import annotations

from typing import Literal

REVIEW = "review"
ROADMAP = "roadmap"
WAITING = "waiting_approval"
READY = "ready"
BUILDING = "building"
BUILT = "built"
LIVE = "live"
IGNORED = "ignored"
DUPLICATE = "duplicate"

PRIORITY = "priority"
ON_ROADMAP = "roadmap"

FeedbackStage = Literal["review", "roadmap", "waiting_approval", "ready", "building", "built", "live", "ignored", "duplicate"]
FeedbackTab = Literal["review", "roadmap", "ready", "live", "closed"]
FeedbackCategory = Literal["bug", "enhancement", "feature_request"]
FeedbackAction = Literal["fix_on_priority", "add_to_roadmap", "ask_approval", "approve", "send_back", "mark_done", "ignore", "restore"]

TABS: dict[str, tuple[str, ...]] = {
    "review": (REVIEW,),
    "roadmap": (ROADMAP,),
    "ready": (WAITING, READY, BUILDING, BUILT),
    "live": (LIVE,),
    "closed": (IGNORED, DUPLICATE),
}
# What a reviewer can still change. Once it's approved, it's sent back first, so the approval always covers what gets built.
EDITABLE = (REVIEW, ROADMAP, WAITING)
# What another task can be folded into: anything still to be built or being built.
OPEN = (REVIEW, ROADMAP, WAITING, READY, BUILDING, BUILT)
PRIORITY_HOURS = 24

BUILD_KEY = "build"
LIVE_KEY = "live"
FeedbackKeyScope = Literal["build", "live"]
BUILD_LABEL = "Build session"
LIVE_LABEL = "Deploy check"
MAX_TASKS_A_RUN = 3
