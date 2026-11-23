from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from gtm.modules.content.comment_schemas import CommentFields, DetailComments, WaitingOn
from gtm.modules.content.piece_gap_schema import PieceGap
from gtm.modules.content.publish_schemas import PublishBlock, PublishState
from gtm.modules.content.site_fix_schemas import FindingBlock
from gtm.platform.schemas import PersonRef

Kind = Literal[
    "post", "newsletter", "page", "article", "case_study", "ad_copy", "budget_move", "video", "webinar", "share_kit", "pitch", "message", "listing", "site_fix", "account_page",
    "email_template", "review_ask", "advocacy_ask", "briefing", "comparison_page", "founder_post", "other",
]
Status = Literal["draft", "in_review", "sent_back", "approved", "posted"]
Scope = Literal["mine", "approving", "authored", "all", "ready"]


class LinkedAccount(BaseModel):
    id: uuid.UUID
    name: str


class LinkedFact(BaseModel):
    id: uuid.UUID
    claim: str
    value: str | None
    status: Literal["draft", "approved", "retired", "expired"] = Field(description="What the fact is today; only an approved one can go into approved content.")


class LinkedClaim(BaseModel):
    id: uuid.UUID
    competitor: str
    claim: str
    status: Literal["draft", "approved", "retired", "expired"] = Field(description="What the claim is today; only an approved one can go into approved content.")


def _web_link(value: str | None) -> str | None:
    """A draft or final-file link must be an http(s) address (it opens from the piece drawer); empty clears it."""
    if value is None or not value.strip():
        return None
    value = value.strip()
    if not value.lower().startswith(("http://", "https://")) or " " in value:
        raise ValueError("The link must be a web address starting with http:// or https://.")
    return value


class ContentPieceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    kind: Kind = "post"
    body: str = Field("", max_length=20000, description="The draft text.")
    link: str | None = Field(None, max_length=2000, description="Where the draft lives, if it is not pasted here.")
    channel: str | None = Field(None, max_length=120)
    program: str | None = Field(None, max_length=80)
    approver_id: uuid.UUID | None = Field(None, description="Who approves it; needed before it can be sent for review.")
    account_id: uuid.UUID | None = Field(None, description="The customer it is about. A case study, or a piece that names a customer, can't be approved without that customer's sign-off.")
    byline_id: uuid.UUID | None = Field(None, description="Who a founder or leader post is written for: the byline step of its approval chain goes to them.")
    fact_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30, description="Approved facts about that customer it uses; each must be approved and unexpired when it is approved.")
    claim_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30, description="Approved competitor claims it uses (a comparison page); each must be approved and unexpired when the piece is approved.")
    competitor: str | None = Field(None, max_length=120, description="The competitor a comparison page compares us with. When the admin switch is on, a comparison page can't be sent for review without it.")
    cta_text: str | None = Field(None, max_length=200, description="The call to action's words, when set on the piece; Framer uses them in place of the draft's own.")
    cta_route: str | None = Field(None, max_length=500, description="Where the call to action points: an https address, a path, or a route name mapped in the Framer slot's cta_links.")
    editor: Literal["rich", "plain"] | None = Field(None, description="Which editor this piece opens in on the new flow; empty = the channel's setting.")

    _link_ok = field_validator("link")(_web_link)


class ContentPieceChange(BaseModel):
    """Only the fields sent change. Sending null (or an empty text) clears channel, program, link and approver."""

    title: str | None = Field(None, max_length=300)
    kind: Kind | None = None
    body: str | None = Field(None, max_length=20000)
    link: str | None = Field(None, max_length=2000)
    channel: str | None = Field(None, max_length=120)
    program: str | None = Field(None, max_length=80)
    approver_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None
    byline_id: uuid.UUID | None = None
    fact_ids: list[uuid.UUID] | None = Field(None, max_length=30)

    _link_ok = field_validator("link")(_web_link)
    claim_ids: list[uuid.UUID] | None = Field(None, max_length=30)
    competitor: str | None = Field(None, max_length=120)
    cta_text: str | None = Field(None, max_length=200)
    cta_route: str | None = Field(None, max_length=500)
    editor: Literal["rich", "plain"] | None = None
    research_notes: str | None = Field(None, max_length=8000, description="Public, recent sources about the topic (an article) or the rival (a comparison page): links and key facts, one block per source. The drafter reads them; it will not write without research.")
    use_search_evidence: bool | None = Field(None, description="False turns off the search evidence (Search Console, website checks, AI answers gaps) that is added to this piece's research; True turns it back on.")


class Say(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class ContentPieceEvent(CommentFields):
    id: uuid.UUID
    kind: Literal["created", "edited", "comment", "submitted", "sent_back", "approved", "approved_by_link", "posted", "link_made", "step_approved", "publish_details", "brevo_draft", "publish_sent", "stage_approved", "tracked_link", "asset_matched", "resolved_by_audit", "comment_resolved"]
    by: PersonRef | None
    by_label: str = Field("", description="Who to show for this line: the person's name, or for a system entry the sequence's name ('The Newsletter sequence').")
    body: str | None
    created_at: datetime


class AcceptedFail(BaseModel):
    count: int
    reason: str
    by: PersonRef | None


Role = Literal["account_owner", "author", "byline", "product", "client", "named_answerer"]


class ChainStepIn(BaseModel):
    label: str = Field(min_length=1, max_length=40, description="What this step is, for example Product check.")
    approver_id: uuid.UUID | None = Field(None, description="Who approves this step. Leave out when the step goes to a role.")
    role: Role | None = Field(None, description="Or a role, resolved when the piece is sent for review: the account's owner, the piece's author, or the person named for product, client step or named answerer.")
    optional: bool = Field(False, description="An optional step is skipped when its role has nobody behind it yet; a required one stops the piece being sent for review.")
    stage: int = Field(1, ge=1, le=2, description="Which approval stage the step belongs to. Only a video uses a second stage: the script is approved first, then the final file goes through the steps marked 2.")


class ChainStep(BaseModel):
    label: str
    approver: PersonRef | None
    role: Role | None
    optional: bool
    stage: int = 1


class ChainState(BaseModel):
    label: str
    approver: PersonRef | None
    role: Role | None
    state: Literal["done", "current", "waiting"]


class PieceFile(BaseModel):
    id: uuid.UUID
    name: str
    content_type: str
    kind: Literal["image", "pdf"]
    size: int = Field(description="Bytes.")
    uploaded_by: PersonRef | None = None
    uploaded_at: datetime
    is_cover: bool = False
    url: str = Field(description="The authenticated download address (no public address exists).")


class PieceFiles(BaseModel):
    files: list[PieceFile]
    max_bytes: int
    max_files: int
    can_change: bool = Field(description="You may add, remove or choose the cover: its author or an admin, until it is posted.")


class CoverChange(BaseModel):
    file_id: uuid.UUID | None = Field(None, description="One of the piece's own image files; empty clears the cover.")


class FilesUsage(BaseModel):
    files: int
    pieces: int
    bytes: int
    max_bytes: int
    max_files: int


class MissingField(BaseModel):
    field: str = Field(description="Which required field: title, body, meta_description, slug, cta, sources or internal_links.")
    reason: str = Field(description="What to do about it, in plain words.")


class CheckIssue(BaseModel):
    rule: str = Field(description="What the Checker flagged, in its words.")
    excerpt: str = Field(description="The text it pointed at; empty when it gave none.")
    severity: str = Field(description="How serious it called it, as sent; empty when it gave none.")
    fix: str = Field("", description="How the Checker says to fix it; empty when it gave none.")
    location: str = Field("", description="Where in the draft it pointed; empty when it gave none.")


class CheckFlag(BaseModel):
    issue: str = Field("", description="What the Checker flagged on this check, in its words.")
    fix: str = Field("", description="How it says to fix it; empty when it gave none.")
    evidence: str = Field("", description="The text it quoted; empty when it gave none.")
    location: str = Field("", description="Where in the draft it pointed; empty when it gave none.")


class CheckRow(BaseModel):
    id: str = Field("", description="The check's id as the Checker sent it, e.g. C7.")
    name: str = Field("", description="The check's name when it sent one, else the catalog's name for a known id; empty otherwise.")
    meaning: str = Field("", description="One line on what this check verifies, from the CRM's catalog; empty when the Checker's own name for it is not the catalog's.")
    result: Literal["pass", "warn", "fail", ""] = Field("", description="What this check found: pass, warn or fail; empty when it said something else.")
    flags: list[CheckFlag] = Field(default_factory=list, description="What it flagged under this check.")


class ContentPiece(WaitingOn):
    id: uuid.UUID
    kind: Kind
    title: str
    channel: str | None
    program: str | None
    body: str
    link: str | None
    status: Status
    author: PersonRef | None
    owner: PersonRef | None = Field(description="Who it is waiting on now.")
    approver: PersonRef | None
    approved_at: datetime | None
    posted_url: str | None
    posted_at: datetime | None
    asset_id: uuid.UUID | None = Field(description="The marketing asset the posted URL was written to.")
    byline: PersonRef | None = Field(None, description="Who a founder or leader post is written for.")
    account: LinkedAccount | None = Field(description="The customer it is about.")
    facts: list[LinkedFact] = Field(description="The facts it uses, with what each is today.")
    stage: int = Field(1, description="Which approval stage it is in. Only a video has a second one: the script first, then the final file.")
    claims: list[LinkedClaim] = Field(default_factory=list, description="The competitor claims it uses, with what each is today.")
    competitor: str | None = Field(None, description="The competitor a comparison page compares us with; empty for every other kind until set.")
    research_notes: str | None = Field(None, description="The research notes an author pasted for an article or a comparison page (what the content pipeline's drafter reads as research); empty for every other kind or until set.")
    use_search_evidence: bool = Field(True, description="Whether the search evidence is added to this piece's research (on unless its author turned it off).")
    chain: list[ChainState] = Field(description="Its approval steps, when this kind of piece has a chain: who, and which are done. Empty for a single approval.")
    created_at: datetime
    updated_at: datetime
    can_edit: bool = Field(description="You may change the draft (its author or an admin, while it is a draft or sent back).")
    can_submit: bool = Field(description="You may send it for review.")
    can_review: bool = Field(description="You may approve it or send it back (its approver or an admin, while it is in review).")
    can_post: bool = Field(description="You may mark it as posted (its author or an admin, once it is approved).")
    publish_state: PublishState | None = Field(None, description="Where it is with the website (a page, article or comparison page only; empty for every other kind): none, publishing, staged, live, failed, edited or removed.")
    check_verdict: Literal["pass", "flag", "fail"] | None = Field(None, description="What the pipeline's Checker said about the draft: pass, flag or fail; empty when it said nothing (or something that is not one of those). Display only: it blocks nothing, approval stays a person's call.")
    check_issues: list[CheckIssue] = Field(default_factory=list, description="What the Checker found, when it said anything.")
    check_at: datetime | None = Field(None, description="When the Checker's answer came in.")
    check_summary: str | None = Field(None, description="The Checker's one-paragraph note for the approver, when it sent one.")
    gap: PieceGap | None = Field(None, description="The AI answers gap this piece closes; empty for every other piece (a Website fix keeps its own finding panel).")
    check_rows: list[CheckRow] = Field(default_factory=list, description="The Checker's answer one check at a time (passes included), for the plain-words panel; empty when it sent no per-check list. Display only.")
    check_stale: bool = Field(False, description="The text was edited after the Checker last read it, so its verdict may no longer hold.")
    can_recheck: bool = Field(False, description="You may ask the Checker to read this draft again (its author, owner or an admin, on a draft the agent pipeline made). A paid Studio run: the button asks first.")
    rechecking: bool = Field(False, description="A Checker run on this draft is queued or running now.")
    recheck_note: str | None = Field(None, description="Why a new check can't start now, in plain words (for example the Checker is switched off); empty when it can.")
    next_step: str | None = Field(None, description="The second line of its Review & send row: the next step in words for the person looking.")
    empty_note: str | None = Field(None, description="An empty draft: what the drawer says it waits for, in the same resolver's words as the row (\"No draft yet. Waiting for a theme.\"); empty when the piece has text.")
    publisher: PersonRef | None = Field(None, description="Who makes an approved piece live (queues.publisher_of); empty for any other status.")
    cta_text: str | None = Field(None, description="The call to action's words set on the piece, if any.")
    cta_route: str | None = Field(None, description="Where the piece's call to action points, if set.")
    editor: Literal["rich", "plain"] | None = Field(None, description="The piece's own editor choice; empty = the channel's setting.")
    new_flow: bool = Field(False, description="The piece's channel is on the new content flow (mp_channel.new_flow). False for every channel until the cutover.")
    rich_editor: bool = Field(True, description="Open the rich editor (the piece's choice, else the channel's Editor setting, else rich). Only used when new_flow is true.")
    cover_file_id: uuid.UUID | None = Field(None, description="The piece's cover image: one of its own image files (new flow).")
    attachment_count: int = Field(0, description="How many files are attached (new flow).")
    required_missing: list[MissingField] = Field(default_factory=list, description="New flow only: the channel's ticked required fields that are still empty, with what to do. Empty on any other channel.")
    checker_label: str | None = Field(None, description="New flow only: the checker the channel's Content template names (\"Long-form checker\"); empty for None, an unset choice, a checker that does not exist and any other channel. The check's own verdict is check_verdict.")
    accepted_fail: AcceptedFail | None = Field(None, description="An approved piece whose Checker failed: how many fails were accepted, why, and by whom.")


class PieceFaqItem(BaseModel):
    question: str
    answer: str


class PieceRunActions(BaseModel):
    """The paid-run buttons the drawer shows for the sequence run that made this piece. Each calls the run's own endpoint, asks first, and only runs on the click."""

    run_id: uuid.UUID
    can_draft_now: bool = Field(False, description="An empty agent draft (not drafted, still waiting, or failed): Draft it now (POST /content-sequences/runs/{run_id}/draft).")
    can_package_again: bool = Field(False, description="The approved piece's package failed: Package again (POST /content-sequences/runs/{run_id}/package-again).")


class PieceCostLine(BaseModel):
    stage: str = Field(description="Draft, Research, Check or Package.")
    agent: str
    calls: int | None = Field(None, description="Model calls Studio says it made (usage.agent_calls); empty when it did not say.")
    cost_usd: float | None = Field(None, description="Studio's own dollar figure for the call; empty when it sent none (never an estimate).")
    at: datetime


class ContentPieceDetail(ContentPiece, DetailComments):
    events: list[ContentPieceEvent]
    faq_items: list[PieceFaqItem] = Field(default_factory=list, description="An article's '## FAQ' section split into up to five question and answer pairs for the website; derived from the text, never changes it. Empty for every other kind or an article with no FAQ.")
    publish: PublishBlock | None = Field(None, description="The publish step, for a page, article or comparison page only; empty for every other kind.")
    staging_link: str | None = Field(None, description="A page's staging preview address (http or https), when the website step wrote one; empty for every other piece.")
    finding: FindingBlock | None = Field(None, description="The audit finding a Website fix was made from; empty for every other piece.")
    fact_names: dict[str, str] = Field(default_factory=dict, description="What each approved fact the draft cites says, by fact id (an anonymised fact never carries its customer's name), so the Preview can show a Source cell as words, not an id. Display only; empty when the draft cites none.")
    run_cost: list[PieceCostLine] = Field(default_factory=list, description="The real Studio calls made for this piece with their model calls and dollars as Studio reported them; empty for a piece no real agent worked on. Display only.")
    checker_applies: bool = Field(False, description="The agent pipeline made this draft, so it gets a Checker run: Send for review waits for it.")
    theme_task_id: uuid.UUID | None = Field(None, description="An empty draft: the open My day task that waits for its theme (/marketing/my-day?task=<id>); empty when there is none.")
    posted_how: Literal["link", "brevo", "no_link"] | None = Field(None, description="How a posted piece was marked: with a public link, as sent from Brevo (no link), or with no link.")
    measure_note: str | None = Field(None, description="Posted without a link: 'Measure not started: no link'; empty otherwise.")
    run_actions: PieceRunActions | None = Field(None, description="Draft it now / Package again for the run that made this piece, only for someone who may press them; empty otherwise.")
    readable: bool = Field(False, description="Whether this piece's draft opens on a Preview with an Edit tab: the admin switch is on and the piece is a page, article or comparison page.")


class ContentPieceCounts(BaseModel):
    """Every tab's number for the person asking, from the same queues as its rows (content/queues.py)."""

    waiting_on_me: int
    approving: int
    ready_to_make_live: int = 0
    my_drafts: int = 0
    all: int = 0
    review: int = Field(0, description="Pieces page 'To review': new-flow pieces waiting on you (your draft or sent-back piece, or its current approval step is yours).")
    pending: int = Field(0, description="Pieces page 'Pending approval': new-flow pieces in review whose current step is someone else's.")
    ready: int = Field(0, description="Pieces page 'Ready to publish': new-flow pieces approved and not yet posted.")
    published: int = Field(0, description="Pieces page 'Published': new-flow pieces that are posted.")
    all_new_flow: int = Field(0, description="Pieces page 'All': every new-flow piece.")


class ApproveIn(BaseModel):
    reason: str | None = Field(None, max_length=4000, description="Why the approver accepts a draft whose Checker failed. Required then, ignored otherwise.")
    note: str | None = Field(None, max_length=4000, description="An optional word from the approver, kept with the piece as a comment.")


class MarkPosted(BaseModel):
    url: str | None = Field(None, max_length=2000, description="Where it was posted: an http(s) address. Required unless `how` says otherwise.")
    how: Literal["link", "brevo", "no_link"] = Field("link", description="link: a public address (starts the 14-day measure). brevo: a newsletter sent from Brevo on `sent_on` (no address needed). no_link: posted with no address; the measure does not start.")
    sent_on: date | None = Field(None, description="brevo only: the day the newsletter was sent (today when left out; never in the future).")
    asset_id: uuid.UUID | None = Field(None, description="An existing asset to write the URL to; left out, an asset is made from the piece.")


class ChainDelegate(BaseModel):
    from_person: PersonRef | None
    to_person: PersonRef | None
    kinds: list[str]
    away: bool


class ChainDelegateIn(BaseModel):
    from_id: uuid.UUID | None = Field(None, description="The approver who is sometimes away.")
    to_id: uuid.UUID | None = Field(None, description="The teammate who approves in their place while it is on.")
    kinds: list[Kind] = Field(default_factory=list, max_length=22, description="Which kinds of piece the stand-in covers.")
    away: bool = Field(False, description="While on, a piece sent for review goes to the stand-in at every step of those kinds that names the person who is away. Off by default.")


class ContentApprovalSettings(BaseModel):
    email_link_approval: bool = Field(description="Whether an approval link can be made for a piece. Off until an admin turns it on; the CRM sends no email either way.")
    approvers: dict[str, PersonRef] = Field(description="The standing approver for each kind of piece; the New piece form offers them.")
    chains: dict[str, list[ChainStep]] = Field(description="Kinds with more than one approval step, in order. A kind not listed has one approval, as before.")
    role_holders: dict[str, PersonRef] = Field(description="The person behind the product, named-answerer and website-owner roles, if an admin named them.")
    delegate: ChainDelegate = Field(description="The stand-in for an approver who is away, for the kinds an admin chose. Off by default.")


class ContentApprovalSettingsChange(BaseModel):
    email_link_approval: bool | None = None
    approvers: dict[str, uuid.UUID | None] | None = Field(None, description="Kind -> approver; null clears that kind.")
    chains: dict[str, list[ChainStepIn] | None] | None = Field(None, description="Kind -> approval steps in order (at most 5); null or an empty list clears that kind.")
    role_holders: dict[Literal["product", "client", "named_answerer", "website_owner"], uuid.UUID | None] | None = Field(None, description="Role -> the person behind it; null clears it.")
    delegate: ChainDelegateIn | None = Field(None, description="Set or switch off the stand-in for an approver who is away.")


class SuggestedChainsIn(BaseModel):
    seo: uuid.UUID | None = Field(None, description="The teammate for the SEO check step.")
    head: uuid.UUID | None = Field(None, description="The teammate for the head of marketing's approval step.")
    keeper: uuid.UUID | None = Field(None, description="The teammate who keeps the approved facts: the second step of every fact approval.")
    final: uuid.UUID | None = Field(None, description="The teammate who gives the last approval to a NEW fact.")


class SuggestedStep(BaseModel):
    label: str
    who: str
    stage: int = 1


class SuggestedChain(BaseModel):
    kind: str
    state: Literal["create", "skip", "blocked"] = Field(description="create: written on Apply. skip: this kind already has steps and is never overwritten. blocked: a teammate for a seat is not picked yet.")
    steps: list[SuggestedStep]
    reason: str | None


class SuggestedChains(BaseModel):
    kinds: list[SuggestedChain]


class ApprovalLink(BaseModel):
    url: str = Field(description="The link for the approver. Single use, expires, and still needs them to sign in. Nothing is sent: pass it on yourself.")
    expires_at: datetime


class ApproveByLink(BaseModel):
    token: str = Field(min_length=20, max_length=2000)
    reason: str | None = Field(default=None, max_length=2000, description="Why the approver accepts a draft the Checker failed. Required then; ignored otherwise.")


class SendBackByLink(BaseModel):
    token: str = Field(min_length=20, max_length=2000)
    body: str = Field(min_length=1, max_length=5000, description="What to change.")


class LinkView(BaseModel):
    """What an approval link shows its approver, and nothing more: the one piece, who asked, and which step this is. An account owner who is not in Marketing sees this, never the Marketing workspace."""

    piece_id: uuid.UUID
    title: str
    kind: Kind
    body: str
    requested_by: PersonRef | None = Field(description="Its author.")
    step: str | None = Field(description="'Step 1 of 2: Account owner', when the kind has a chain.")
    status: Status
