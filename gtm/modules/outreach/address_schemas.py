"""What Find their LinkedIn answers with, and what the rep answers back."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class AddressFinding(BaseModel):
    state: Literal["found", "none", "unavailable", "has_address", "nofind"] = Field(
        description="found: a profile to check (url). none: nothing sure turned up. unavailable: the web search isn't switched on or didn't answer. has_address: the prospect already has one. nofind: the rep said they can't be found."
    )
    suggestion_id: uuid.UUID | None = Field(None, description="What to answer Yes or No to, when state is found.")
    url: str | None = Field(None, description="The suggested public profile, linkedin.com/in/<name>.")
    via: Literal["google", "exa", "none", "crm"] | None = Field(None, description="Which search found it, or crm when another record of them at the account already holds it (nothing was searched or billed).")
    name: str = Field(description="Who it was searched for.")
    company: str = Field(description="Their company, as searched.")
    message: str | None = Field(None, description="Plain words for the rep when there is nothing to check.")


class AddressAnswer(BaseModel):
    answer: Literal["yes", "no"] = Field(description="yes saves the suggested address on the prospect. no remembers that page isn't them.")


class AddressHint(BaseModel):
    """On a card whose LinkedIn step has no address: the suggestion kept for that prospect, or that the rep said they can't be found."""

    suggestion_id: uuid.UUID | None = None
    url: str | None = Field(None, description="A kept suggestion waiting for Accept or Reject.")
    via: str | None = None
    known_url: str | None = Field(None, description="Another record of them at the same account holds this public page; Use it saves it on this prospect, only if it still has none.")
    not_found: bool = Field(False, description="The rep said they can't be found; no card asks again.")
