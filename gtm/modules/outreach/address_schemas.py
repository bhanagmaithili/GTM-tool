"""What Find their LinkedIn answers with, and what the rep answers back."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class AddressFinding(BaseModel):
    state: Literal["found", "none", "limit", "unavailable", "has_address"] = Field(
        description="found: a profile to check (url). none: nothing sure turned up. limit: today's finds are used up. unavailable: the web search isn't switched on or didn't answer. has_address: the prospect already has one."
    )
    suggestion_id: uuid.UUID | None = Field(None, description="What to answer Yes or No to, when state is found.")
    url: str | None = Field(None, description="The suggested public profile, linkedin.com/in/<name>.")
    via: Literal["google", "exa", "none"] | None = Field(None, description="Which search found it.")
    name: str = Field(description="Who it was searched for.")
    company: str = Field(description="Their company, as searched.")
    message: str | None = Field(None, description="Plain words for the rep when there is nothing to check.")


class AddressAnswer(BaseModel):
    answer: Literal["yes", "no"] = Field(description="yes saves the suggested address on the prospect. no remembers that page isn't them.")
