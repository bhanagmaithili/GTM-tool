"""What senders post, and the lead inbox as marketing sees it."""
from __future__ import annotations

import uuid
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_serializer

from gtm.modules.intake.attribution import ATTRIBUTION_KEYS, LIMIT, URL_LIMIT, normalise
from gtm.modules.intake.review_schemas import MatchState
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Status = Literal["pending", "marketing_lead", "converted", "not_a_fit", "accepted", "rejected", "duplicate", "test"]


class CalculatorRow(BaseModel):
    label: str
    value: str


class Attribution(BaseModel):
    """Where a lead came from. Every field is optional text."""

    campaign: str | None = Field(None, max_length=LIMIT, description="The campaign's human name.")
    asset: str | None = Field(None, max_length=LIMIT, description="The content piece, form or ad.")
    utm_source: str | None = Field(None, max_length=LIMIT)
    utm_medium: str | None = Field(None, max_length=LIMIT)
    utm_campaign: str | None = Field(None, max_length=LIMIT)
    utm_content: str | None = Field(None, max_length=LIMIT)
    utm_term: str | None = Field(None, max_length=LIMIT)
    gclid: str | None = Field(None, max_length=LIMIT, description="Google Ads click ID.")
    gbraid: str | None = Field(None, max_length=LIMIT, description="Google Ads click ID (app to web).")
    wbraid: str | None = Field(None, max_length=LIMIT, description="Google Ads click ID (web to app).")
    li_fat_id: str | None = Field(None, max_length=LIMIT, description="LinkedIn Ads click ID.")
    rdt_cid: str | None = Field(None, max_length=LIMIT, description="Reddit Ads click ID.")
    fbclid: str | None = Field(None, max_length=LIMIT, description="Meta Ads click ID.")
    fbc: str | None = Field(None, max_length=LIMIT, description="Meta click cookie (_fbc).")
    landing_page_url: str | None = Field(None, max_length=URL_LIMIT, description="The page the person landed on; missing utm_* fields are read from its query string.")
    referrer_url: str | None = Field(None, max_length=URL_LIMIT, description="The site that sent the visit, when the form passes it.")
    touch_channel: str | None = Field(None, description="The channel the CRM placed this touch in, by the flow document's rules; set by the CRM, never by a sender.")
    touch_group: str | None = Field(None, description="That channel's group: Paid, Organic social, Organic search, AI answers, PR, Referral, Direct or Other.")
    asset_id: str | None = Field(None, description="The marketing asset it came through, set by the CRM when the asset or campaign matches; anything a sender sends here is dropped.")

    @field_validator(*ATTRIBUTION_KEYS, mode="before")
    @classmethod
    def _never_rejects(cls, value: object, info: ValidationInfo) -> str | None:
        """Too long, odd or not text: kept tidied and cut, never a rejected lead."""
        return normalise({info.field_name: value}).get(info.field_name)

    @model_serializer(mode="wrap")
    def _asset_id_only_when_matched(self, handler: Any) -> dict[str, Any]:
        """asset_id is shown only on a lead an asset matched, so every other lead reads as it always did."""
        out = handler(self)
        if out.get("asset_id") is None:
            out.pop("asset_id", None)
        return out


class LeadIn(BaseModel):
    """One form submission or list row. Anything else sent with it is kept as received."""

    model_config = ConfigDict(extra="allow")

    email: str | None = Field(None, max_length=320)
    first_name: str | None = Field(None, max_length=120)
    last_name: str | None = Field(None, max_length=120)
    name: str | None = Field(None, max_length=240, description="Full name, split when first and last aren't sent.")
    company: str | None = Field(None, max_length=200)
    website: str | None = Field(None, max_length=300, description="The company's site or domain.")
    title: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=60)
    country: str | None = Field(None, max_length=80)
    linkedin_url: str | None = Field(None, max_length=300, description="The person's LinkedIn profile.")
    message: str | None = Field(None, max_length=4000)
    form: str | None = Field(None, max_length=200, description="Which form, campaign or event it came from.")
    external_id: str | None = Field(None, max_length=200, description="The sender's id for the submission, so a retry isn't counted twice.")
    lead_type: Literal["demo_request", "contact_sales", "content_download", "event", "partnership", "other"] | None = Field(None, description="What kind of lead it is, when the sender knows: it picks the marketing sequence.")
    channel: str | None = Field(None, max_length=160, description="A marketing source to file it under instead of the key's.")
    campaign: str | None = Field(None, max_length=LIMIT, description="Attribution: the campaign's human name.")
    asset: str | None = Field(None, max_length=LIMIT, description="Attribution: the content piece, form or ad.")
    utm_source: str | None = Field(None, max_length=LIMIT, description="Attribution: utm_source (kept lower-case).")
    utm_medium: str | None = Field(None, max_length=LIMIT, description="Attribution: utm_medium (kept lower-case).")
    utm_campaign: str | None = Field(None, max_length=LIMIT, description="Attribution: utm_campaign (kept lower-case).")
    utm_content: str | None = Field(None, max_length=LIMIT, description="Attribution: utm_content.")
    utm_term: str | None = Field(None, max_length=LIMIT, description="Attribution: utm_term.")
    gclid: str | None = Field(None, max_length=LIMIT, description="Attribution: Google Ads click ID (case kept; read from the landing page when missing).")
    gbraid: str | None = Field(None, max_length=LIMIT, description="Attribution: Google Ads click ID (app to web).")
    wbraid: str | None = Field(None, max_length=LIMIT, description="Attribution: Google Ads click ID (web to app).")
    li_fat_id: str | None = Field(None, max_length=LIMIT, description="Attribution: LinkedIn Ads click ID.")
    rdt_cid: str | None = Field(None, max_length=LIMIT, description="Attribution: Reddit Ads click ID.")
    fbclid: str | None = Field(None, max_length=LIMIT, description="Attribution: Meta Ads click ID.")
    fbc: str | None = Field(None, max_length=LIMIT, description="Attribution: Meta click cookie (_fbc).")
    landing_page_url: str | None = Field(None, max_length=URL_LIMIT, description="Attribution: the landing page; missing utm_* fields are read from its query string.")
    referrer_url: str | None = Field(None, max_length=URL_LIMIT, description="Attribution: the site that sent the visit (document.referrer), used to place the lead in a channel when it has no click ID or UTMs.")

    @field_validator(*ATTRIBUTION_KEYS, mode="before")
    @classmethod
    def _never_rejects(cls, value: object, info: ValidationInfo) -> str | None:
        """Too long, odd or not text: kept tidied and cut, never a rejected lead."""
        return normalise({info.field_name: value}).get(info.field_name)


class LeadBatch(BaseModel):
    leads: list[LeadIn] = Field(min_length=1, max_length=100)


class IntakeError(BaseModel):
    index: int
    message: str


class IntakeResult(BaseModel):
    received: int
    pending: int = Field(description="New leads waiting in the inbox.")
    duplicates: int = Field(description="Already received (same submission, or the same person still waiting).")
    tests: int = Field(description="From the workspace's own domains, kept aside as tests.")
    errors: list[IntakeError] = []
    ids: list[uuid.UUID] = []


class LeadMatch(BaseModel):
    id: uuid.UUID
    name: str
    owner: str | None = None
    marketing: bool = Field(False, description="A Marketing Inbound account, where marketing's leads keep their channel.")


class InboundLead(BaseModel):
    id: uuid.UUID
    received_at: UtcDatetime
    source: Literal["api", "import", "website"] = Field(description="api (a sender with a key), import (a list someone uploaded) or website (a website form delivery). The stored value for a website lead is import; it is shown as website.")
    sender: str | None = Field(description="The key's name, or who imported the list.")
    channel: str | None
    channel_label: str | None
    form: str | None
    email: str | None
    first_name: str | None
    last_name: str | None
    company_name: str | None
    domain: str | None
    title: str | None
    phone: str | None
    country: str | None
    linkedin_url: str | None = Field(None, description="The person's LinkedIn profile, when the sender gave it.")
    attribution: Attribution | None = Field(None, description="Campaign, asset and UTM fields, when the sender gave them.")
    message: str | None
    status: Status
    is_test: bool = Field(False, description="An internal address playing a lead: it runs the whole flow, nothing is sent outside, and it is left out of every count.")
    reason: str | None
    account: LeadMatch | None = Field(description="The account it went to, or the one its domain matches while pending.")
    prospect: LeadMatch | None = Field(description="The prospect it became, or the one its email matches while pending.")
    state: MatchState | None = Field(None, description="For a waiting lead that matches an account or person: the account's status, deals, owners, hold, campaign, and why auto-accept never takes it.")
    decided_by: PersonRef | None
    decided_at: UtcDatetime | None
    side: Literal["sales", "partnership", "unclear"] | None = Field(None, description="Which side the lead is on. Null = never asked; the Sales inbox treats it as sales.")
    motion: str | None = Field(None, description="M1, M2, M4 (sales) or M3, M5 (partnership).")
    also_partner: bool = Field(False, description="A sales lead that could also be a partner (\"Could also be a partner\").")
    partner_fit: Literal["strong", "possible", "weak"] | None = Field(None, description="For a partnership lead: how good a partner it looks.")
    importance: str | None = Field(None, description="How important the lead looks, from the qualifier: A, B or C (any other word it sends is kept as text). None = not said.")
    importance_reason: str | None = Field(None, description="Why, in the qualifier's words.")
    calculator: list[CalculatorRow] | None = Field(None, description="For a lead from the ROI calculator form (Marketing side): the calculator's inputs and result, label and value.")
    side_set_by: PersonRef | None = Field(None, description="The person who chose the side, when one did (else the qualifier did).")
    late: bool = Field(False, description="A partnership lead nobody has acted on in 24 hours: the inbox shows \"Late: 24 hours, no one has acted\".")
    assigned_to: PersonRef | None = Field(None, description="The SDR it was given to, shown to everyone who sees the inbox.")
    ae: PersonRef | None = Field(None, description="The deal owner (AE) of the lead's account, when it has one. Assigned tab only.")
    tag: Literal["pending", "active"] | None = Field(None, description="Assigned tab only: pending (a new account Annie has not approved for account research) or active (already in the pipeline). Derived, never stored.")
    tag_why: str | None = Field(None, description="The tag in words.")
    can_activate: bool = Field(False, description="You may approve this lead's account for account research and prospecting from the inbox (pending tag, a row waits in Account Research, and you hold its review capability).")
    activation_section: Literal["sales", "partner"] | None = Field(None, description="The Account Research section whose row approving moves; set for any viewer, can_activate says whether you may.")
    closed_by: Literal["agent", "person"] | None = Field(None, description="Closed tab only: the qualifying agent's verdict, or a person's decision (decided_by names them).")


class LeadEvent(BaseModel):
    id: uuid.UUID
    at: UtcDatetime
    kind: str = Field(description="arrived, qualification_run, fit, not_a_fit, assigned, research_started, annie_approved, annie_overturned, annie_ignored, converted, accepted_by_hand, rejected, duplicate or reopened, side_set (qualified or moved to a side) or late_alert.")
    summary: str
    by: str | None = Field(None, description="The person who did it, when a person did.")
    agent: str | None = Field(None, description="The agent that did it, when one did.")
    detail: dict[str, object] = Field(default_factory=dict)


class ActivateResult(BaseModel):
    approved: bool
    company: str | None = None
    note: str | None = Field(None, description="Why nothing was approved, when nothing was.")


class Inbox(BaseModel):
    items: list[InboundLead]
    total: int
    counts: dict[str, int] = Field(description="Leads in each status.")
    tab_counts: dict[str, int] = Field(default_factory=dict, description="Leads in each tab (new, assigned, closed, duplicates) with the same filters, honouring the Tests filter; tests is how many test leads there are.")
    tag_counts: dict[str, int] = Field(default_factory=dict, description="Assigned tab only: leads per tag (pending, active), before the tag filter.")
    can_approve: bool = Field(False, description="You accept, reject and import here: you have Approve inbound leads, or you're an approver in Settings → Lead routing. "
                              "Never while viewing as someone.")  # fmt: skip


class SideChange(BaseModel):
    side: Literal["sales", "partnership", "unclear"]
    motion: str | None = Field(None, max_length=8, description="M1, M2 or M4 for sales; M3 or M5 for partnership. Left out, Sales takes M1 and Partnership M3.")


class Decision(BaseModel):
    status: Literal["accepted", "rejected", "duplicate", "pending"]
    reason: str | None = Field(None, max_length=500)
    account_id: uuid.UUID | None = None
    prospect_id: uuid.UUID | None = None
    assignee_id: uuid.UUID | None = Field(None, description="Who the accepted lead went to.")
    routing_reason: Literal["works_account", "works_prospects", "rotation", "chosen"] | None = None
    territory: Literal["us", "outside_us"] | None = Field(None, description="The rotation it came from, so the next lead goes to the next rep.")
    nudge: bool = Field(False, description="With duplicate on a lead that matches a person or account we have: note the prospect's timeline and tell the account's AE and SDR in My Day. Nothing is sent or started.")


Day = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
Covers = Literal["all", "us", "outside_us"]


class WorkingHours(BaseModel):
    timezone: str = Field(min_length=1, max_length=64)
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[Day] = Field(min_length=1)

    @field_validator("timezone")
    @classmethod
    def known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError(f"{value} isn't a time zone") from error
        return value


class RoutingMember(BaseModel):
    user_id: uuid.UUID
    rotation: bool = Field(True, description="Takes turns for fresh leads (companies nobody works yet).")
    covers: Covers = Field("all", description="Which accounts they take, by where the account is based.")
    hours: WorkingHours | None = Field(None, description="Their working hours; empty means the team's.")


class RoutingSettings(BaseModel):
    """Lead routing, as the sales head sets it."""

    approver_ids: list[uuid.UUID] = Field(description="Who accepts or rejects leads, besides anyone with Approve inbound leads, and who hears that one is waiting.")
    members: list[RoutingMember] = Field(max_length=100, description="The reps leads can go to, in rotation order.")
    default_hours: WorkingHours
    us_countries: list[str] = Field(max_length=20, description="Account countries that count as US.")
    pickup_hours: float = Field(ge=0.5, le=48, description="Working hours the rep has for a first outreach.")
    escalate_hours: float = Field(ge=0, le=48, description="Working hours after that before the approvers are told.")
    pickup_rule_on: bool = Field(description="Use this pickup rule instead of the classic 24-hour reminder.")


class RoutingPerson(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    is_admin: bool
    is_active: bool


class RoutingView(RoutingSettings):
    people: list[RoutingPerson] = Field(description="Everyone named in the settings, plus the team to pick from.")
    next_up: dict[str, uuid.UUID | None] = Field(description="Who the rotation gives the next lead to, per territory.")
    updated_by: PersonRef | None
    updated_at: UtcDatetime | None


class RoutingSuggestion(BaseModel):
    assignee: RoutingPerson | None
    role: Literal["sdr", "ae"] | None = Field(description="The owner slot to fill on the account and prospect.")
    reason: Literal["works_account", "works_prospects", "rotation", "needs_location", "no_rotation"]
    territory: Literal["us", "outside_us"] | None
    detail: str


class ImportRequest(BaseModel):
    form: str = Field(min_length=1, max_length=200, description="The event or list's name.")
    channel: str | None = Field(None, max_length=160, description="Defaults to Events, under this list's name.")
    rows: list[LeadIn] = Field(min_length=1, max_length=2000)
    attribution: Attribution | None = Field(None, description="List-level attribution, used for rows that don't carry the value.")


class AddLeadResult(BaseModel):
    id: uuid.UUID = Field(description="The lead: the new one, or the one already in the inbox.")
    existing: bool = Field(description="True when that person was already in the inbox and nothing was created.")
    status: str | None = Field(None, description="The existing lead's status.")


class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120, description="Who sends with it, e.g. Website forms.")
    channel: str = Field(min_length=1, max_length=160, description="The marketing source its leads are filed under.")


class KeyRead(BaseModel):
    id: uuid.UUID
    name: str
    channel: str
    channel_label: str
    prefix: str
    created_by: PersonRef | None
    created_at: UtcDatetime
    last_used_at: UtcDatetime | None
    revoked_at: UtcDatetime | None


class KeyCreated(KeyRead):
    key: str = Field(description="Shown once: copy it into the sender now.")


class AutomationView(BaseModel):
    qualify_on: bool = Field(description="Leads that arrive are sent to the qualification agent (the marketing.qualify slot must be on too).")
    location_on: bool = Field(description="A fit lead whose form gave no country is looked up (MoltSets, then Exa); the marketing.location slot must be on too.")
    auto_accept_on: bool = Field(description="A fit lead is accepted and given an SDR by territory; a non-fit one is marked Not a fit.")
    chat_post_on: bool = Field(description="A chat post for a new lead (needs the chat space set in Settings).")
    sequence_on: bool = Field(description="An assigned lead's person is added as a prospect and joins the reviewed sequence set for its lead type; every step lands in the SDR's Review.")
    unassigned_notice_on: bool = Field(description="Approvers get a daily notice of marketing accounts that still have no SDR.")
    partner_route_on: bool = Field(False, description="A fit partnership lead goes to the partner SDR in Sourcing settings (no rotation) and the Partner Leads chat post tags them.")
    partner_alert_on: bool = Field(False, description="A partnership lead nobody has acted on in 24 hours is announced once in the Partnership leads chat space (once it is set).")
    website_webhook_on: bool = Field(False, description="The website form webhook takes deliveries (it answers 404 while off). Also needs the signing secret set.")
    linkedin_relay_on: bool = Field(False, description="A LinkedIn lead form row posted by the lead sheet also becomes a lead in the inbox, with its campaign. The sheet's own handling is unchanged.")
    linkedin_pull_on: bool = Field(False, description="Lead form leads are pulled from LinkedIn (needs the LinkedIn connection) and added to the inbox with their campaign and form name. Nothing is sent.")
    arrival_alert_on: bool = Field(False, description="A chat post the moment a website lead arrives, before anyone is assigned (the Marketing leads space, or Partner Leads for a partnership form).")
    exa_daily_cap: int
    exa_alert_at: int
    exa_today: int = Field(0, description="Exa lookups made today for lead locations.")
    qualify_slot_ready: bool = False
    location_slot_ready: bool = False


class AutomationChange(BaseModel):
    qualify_on: bool | None = None
    location_on: bool | None = None
    auto_accept_on: bool | None = None
    chat_post_on: bool | None = None
    sequence_on: bool | None = None
    unassigned_notice_on: bool | None = None
    partner_route_on: bool | None = None
    partner_alert_on: bool | None = None
    website_webhook_on: bool | None = None
    linkedin_relay_on: bool | None = None
    linkedin_pull_on: bool | None = None
    arrival_alert_on: bool | None = None
    exa_daily_cap: int | None = Field(None, ge=1, le=10000)
    exa_alert_at: int | None = Field(None, ge=1, le=10000)


class SequenceRule(BaseModel):
    """One rule: a null field matches anything; the first active rule in list order that matches a lead picks its sequence."""

    id: uuid.UUID | None = None
    name: str = Field("", max_length=120)
    active: bool = True
    workspace: Literal["sales", "partner"] | None = None
    motion: Literal["M1", "M2", "M3", "M4", "M5"] | None = None
    lead_type: Literal["demo_request", "contact_sales", "event", "ad_content"] | None = None
    key_id: uuid.UUID | None = Field(None, description="An integration key: only leads that came in through it.")
    channel_prefix: str | None = Field(None, max_length=160, description="The lead's channel starts with this (any case).")
    form_contains: str | None = Field(None, max_length=200, description="The lead's form name contains this (any case).")
    sequence_id: uuid.UUID


class SequenceRules(BaseModel):
    rules: list[SequenceRule] = Field(max_length=100)


class WebsiteFormIn(BaseModel):
    form_key: str = Field(max_length=80, description="Lower-case letters, digits, - and _: the last part of the webhook address.")
    label: str = Field(min_length=1, max_length=200, description="The form's name as people see it on the lead.")
    lead_type: Literal["demo_request", "contact_sales", "content_download", "event", "partnership", "other"]
    channel: str | None = Field(None, max_length=160, description="A marketing source, as the integration keys store it.")
    side: Literal["sales", "partnership"] = "sales"
    active: bool = True


class WebsiteForms(BaseModel):
    forms: list[WebsiteFormIn] = Field(max_length=50)


class WebsiteSetup(BaseModel):
    secret_set: bool
    secret_hint: str | None = Field(None, description="The last four characters of the signing secret, never the secret.")
    last_delivery_at: UtcDatetime | None = None
    webhook_path: str = Field(description="Add the form key at the end: /api/v2/intake/webhooks/framer/<form key>.")
    forms: list[WebsiteFormIn]
    captures_unmade: int = Field(0, description="Deliveries kept whose lead could not be made: a person looks at them.")


class WebsiteSecret(BaseModel):
    secret: str = Field(min_length=16, max_length=200, description="The signing secret Framer shows for the webhook. Write-only.")
