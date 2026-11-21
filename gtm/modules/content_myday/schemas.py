"""GET /content-myday/items: one line per piece or slot in its current step, for the viewer."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel

Screen = Literal["piece", "piece_new", "plan", "research"]  # the screen the line's button opens: the piece in Review and send, the new piece page, Plan or Research


class StepLine(BaseModel):
    key: str  # "piece:<id>" or "slot:<id>": one line per thing, never a second copy
    kind: Literal["piece", "slot"]
    title: str
    channel: str  # the channel's name in the plan
    channel_id: uuid.UUID
    step: str  # the current step's name, as the channel's steps call it
    due_on: date | None = None
    state: str = "on_track"  # late | due_soon | waiting | on_track (the Sequences page's words)
    sentence: str | None = None  # the resolver's one line, when it has one
    screen: Screen
    is_test: bool = False  # a TEST-titled piece of a new-flow channel: shown, with a Test tag (old-flow test pieces stay hidden)
    target_id: str  # the piece or slot id the screen opens


class StepLines(BaseModel):
    lines: list[StepLine]
