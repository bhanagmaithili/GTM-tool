"""What the watch list card, My day's Engage on LinkedIn, and Watchtower send and read (spec 47, handoff 21:45)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.linkedin_watch.vocabulary import WatchType
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class WatchProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    profile_url: str = Field(min_length=1, max_length=500)
    type: WatchType
    company: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=1000)
    active: bool = True


class WatchProfileChange(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    profile_url: str | None = Field(None, min_length=1, max_length=500)
    type: WatchType | None = None
    company: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=1000)
    active: bool | None = None


class WatchReaderChange(BaseModel):
    user_id: uuid.UUID


class WatchProfileView(BaseModel):
    id: uuid.UUID
    name: str
    profile_url: str
    type: WatchType
    company: str | None
    notes: str | None
    active: bool
    archived: bool
    last_checked_at: UtcDatetime | None
    last_status: str | None
    posts_7d: int
    created_at: UtcDatetime
    created_by: PersonRef | None


class WatchEventView(BaseModel):
    at: UtcDatetime
    who: str
    said: str


class WatchList(BaseModel):
    profiles: list[WatchProfileView]
    active: int
    max_active: int
    reader: PersonRef | None = Field(description="Whose Watchtower reads the list. Everyone else's gets nothing.")
    reader_last_report_at: UtcDatetime | None
    reader_stale: bool = Field(description="The reader's Watchtower hasn't reported for two days.")
    classify_on: bool = Field(description="New posts are sent to the Intent Tracking Agent to be sorted. Off until Rakesh says go: it spends Studio credits.")
    posts_waiting: int = Field(description="Posts not sorted yet, including any the agent is working on.")
    posts_stuck: int = Field(description="Posts the agent has failed on five times. They're kept, and not sent again.")
    classify_error: str | None = Field(description="Why the agent's last call ended without an answer, if it did.")
    test_posts: int = Field(description="Test posts in the store, not archived.")
    test_items: int = Field(description="Test items still open in someone's My day.")
    history: list[WatchEventView]


class WatchClassifyChange(BaseModel):
    on: bool


class TestDigestSent(BaseModel):
    queued: int = Field(description="Emails queued. A test digest goes to Rakesh alone.")


class TestArchived(BaseModel):
    posts: int
    items: int


# Watchtower's side (handoff 21:45).
class WatchedProfile(BaseModel):
    id: uuid.UUID
    profile_url: str
    name: str
    last_post_url: str | None
    last_post_id: str | None


class WatchedProfiles(BaseModel):
    profiles: list[WatchedProfile]


class SeenPost(BaseModel):
    post_url: str | None = Field(None, max_length=2000)
    post_id: str | None = Field(None, max_length=64)
    post_author_name: str | None = Field(None, max_length=300)
    post_author_url: str | None = Field(None, max_length=2000)
    post_author_headline: str | None = Field(None, max_length=1000)
    post_author_company: str | None = Field(None, max_length=300)
    post_text_snippet: str | None = Field(None, max_length=5000)
    competitor_comment_snippet: str | None = Field(None, max_length=5000)
    post_age: str | None = Field(None, max_length=16)
    comment_age: str | None = Field(None, max_length=16)
    seen_at: UtcDatetime | None = None


class WatchResults(BaseModel):
    profile_id: uuid.UUID | None = None
    profile_url: str | None = Field(None, max_length=500)
    status: str = Field("ok", max_length=500)
    checked_at: UtcDatetime | None = None
    posts: list[SeenPost] = Field(default_factory=list, max_length=200)
    test: bool = Field(False, description="Admins only: these posts are test data. They're marked, kept out of real lists, digests and alerts, and can be archived in one click.")


class WatchResultsTaken(BaseModel):
    posts: int
    new_posts: int
    engagements: int


class EngageCheck(BaseModel):
    id: uuid.UUID
    kind: Literal["post", "profile"]
    post_url: str | None
    person_url: str | None
    created_at: UtcDatetime


class EngageChecks(BaseModel):
    items: list[EngageCheck]


class Evidence(BaseModel):
    type: Literal["comment", "reaction"] | None = None
    match: str | None = Field(None, max_length=32)
    post_url: str | None = Field(None, max_length=2000)
    post_author_url: str | None = Field(None, max_length=2000)
    comment_snippet: str | None = Field(None, max_length=5000)
    age: str | None = Field(None, max_length=16)


class EngageResult(BaseModel):
    id: uuid.UUID
    found: bool
    checked_at: UtcDatetime | None = None
    evidence: Evidence | None = None


class EngageAck(BaseModel):
    results: list[EngageResult] = Field(max_length=200)


class EngageAcked(BaseModel):
    closed: int


# My day.
class EngagedBy(BaseModel):
    name: str | None
    company: str | None
    kind: str
    comment: str | None


class EngageRow(BaseModel):
    id: uuid.UUID
    kind: Literal["post", "profile", "account"] = Field(description="account: an account-level Sales Navigator alert with no post to comment on; its link is the company.")
    route: str
    high_intent: bool
    deal_risk: bool
    priority: int
    account: PersonRef | None = Field(description="The account it's on, as an id and a name.")
    person_name: str | None
    person_url: str | None
    post_url: str | None
    post_author: str | None
    post_text: str | None
    why: str | None
    engage_angle: str | None
    engaged_by: list[EngagedBy]
    profile_url: str | None = Field(None, description="The person's own LinkedIn page (linkedin.com/in/...), never a Sales Navigator address: from the alert, the post's author or the prospect.")
    profile_found: bool = Field(False, description="profile_url came from a web search (name and company), not from the alert or the CRM: say so, so a rep can check it.")
    company_page_url: str | None = Field(None, description="The company's own LinkedIn page (linkedin.com/company/...), when the alert carries one.")
    competitor_post: bool = Field(False, description="The post's author, or their company, is an active competitor on the watch list: engage on this person's own posts instead.")
    created_at: UtcDatetime


class EngageList(BaseModel):
    test_items: int = Field(0, description="Open test items for you, hidden unless you ask to show them. Admins only.")
    engage: list[EngageRow] = Field(description="Engage on LinkedIn: deal risk first, then high intent, then warm-ups.")
    thought_leadership: list[EngageRow] = Field(description="Your own list, like Rakesh's Thought leadership (30 min).")
