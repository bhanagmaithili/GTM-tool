from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

MAX_TARGETS = 5000


class TagRead(BaseModel):
    id: uuid.UUID
    name: str
    shared: bool = Field(description="Everyone sees it and can filter by it; only its owner (and admins) change it.")
    mine: bool
    owner: str | None = Field(description="Whose tag, for a shared one that isn't yours.")
    accounts: int = Field(description="Accounts it is on.")
    people: int = Field(description="People it is on directly (not counting those who carry their account's).")


class TagIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    shared: bool = False


class TagPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    shared: bool | None = None


class Targets(BaseModel):
    account_ids: list[uuid.UUID] = Field(default=[], max_length=MAX_TARGETS)
    prospect_ids: list[uuid.UUID] = Field(default=[], max_length=MAX_TARGETS)


class ApplyIn(Targets):
    include_excluded: bool = Field(default=False, description="On accounts: also put the tag back on people who were taken off it before. Otherwise they stay off.")


class ApplyPreview(BaseModel):
    accounts: int
    already_tagged: int = Field(description="Of the accounts, how many already carry it.")
    people_excluded: int = Field(description="People at these accounts who were taken off this tag before.")


class Applied(BaseModel):
    added: int
    already: int
    cleared_exclusions: int


class Removed(BaseModel):
    removed: int
    excluded: int = Field(description="People who carried it through their account and were taken off it alone.")


class TagOn(BaseModel):
    tag_id: uuid.UUID
    name: str
    shared: bool
    mine: bool
    inherited: bool = Field(description="A person carries it through their account.")


class TagsOn(BaseModel):
    accounts: dict[str, list[TagOn]]
    prospects: dict[str, list[TagOn]]


class TagsOnIn(Targets):
    pass
