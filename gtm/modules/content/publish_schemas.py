from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

PublishState = Literal["none", "publishing", "staged", "live", "failed", "edited", "removed"]


class PublishDetailsIn(BaseModel):
    """Only the fields sent change. Sending null (or empty text) clears the slug, the meta texts or the section."""

    slug: str | None = Field(None, max_length=120, description="The end of the web address. Left empty it follows the title.")
    meta_title: str | None = Field(None, max_length=120)
    meta_description: str | None = Field(None, max_length=320)
    target: str | None = Field(None, max_length=80, description="The website section, from the short list an admin keeps.")


class PublishBlock(BaseModel):
    state: PublishState = Field(description="none: not sent to the website yet. Staged: a copy is on the website staging area; a team member deploys it in Framer; live is only set when the check sees it live. Edited / removed: the check found the staged copy changed or gone (it can be sent again). There is no Promote button here and no manual Mark as posted for a piece that goes to the website.")
    slug: str = Field(description="What the web address will end with: the one set, else made from the title.")
    meta_title: str | None
    meta_description: str | None
    target: str | None
    targets: list[str] = Field(description="The website sections an admin allows.")
    missing: list[str] = Field(description="What still has to be filled in before it can go to the website, in plain words.")
    staging_url: str | None
    live_url: str | None
    note: str | None = Field(description="Why it failed, in plain words.")
    by_check_only: bool = Field(description="True when a website section is set: Mark as posted is then done by the website check, never by hand (clear the section to post by hand).")
    checked_at: datetime | None = Field(description="When the website was last asked whether it is live.")
    can_edit_details: bool = Field(description="You may change these details (its author or an admin, before it is with the website, or after a failure).")
    can_refresh: bool = Field(description="You may ask the website now whether the staged piece is live (Refresh status).")
    can_send: bool = Field(False, description="You may send it to the website staging area now (Send to website): it is approved, its details are filled in and the website step is turned on. Nothing goes live from here.")
    blocked: list[str] = Field(default_factory=list, description="Why a staged page is not 'ready to go live': open serious findings from the claims or website audits, in plain words. Empty when none. It only shows a reason; a person can still deploy it in Framer.")
    gate: Literal["assured", "blocked", "unchecked", "none"] = Field("none", description="The claims and website audits' answer about a staged page: assured, blocked (see `blocked`), unchecked (nobody has checked it lately: shown as 'Not yet checked', it stops nothing) or none (not a staged page).")
    gate_reason: str | None = Field(None, description="The gate's reason in plain words (why it is unchecked or blocked).")


class PublishTarget(BaseModel):
    name: str = Field(min_length=1, max_length=80, description="The website section, as people pick it.")
    collection: str = Field("", max_length=120, description="The name or id of the website CMS collection (Framer) this section's pieces are put in.")


class PublishTargets(BaseModel):
    targets: list[PublishTarget] = Field(description="The website sections a page or article can go to, each with its website collection.")


class PublishTargetsChange(BaseModel):
    targets: list[PublishTarget] = Field(max_length=20, description="The whole list; an empty list clears it.")


class PublishRefreshed(BaseModel):
    checked: int = Field(description="How many staged or edited pieces were asked about.")
    changed: int = Field(description="How many of them changed state (live, edited, removed or failed).")
