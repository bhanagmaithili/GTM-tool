"""Content pieces, R2: Mark as posted (the URL is required and lands on the marketing asset), the standing approver per kind, and the approval link (OFF).

Nothing here posts or sends anything: a person posts, then says where. The approval link is a signed, single-use, expiring token; using it still needs the approver
to be signed in as themselves, and it is refused unless an admin turned the setting on (default OFF).
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from urllib.parse import urlparse

import jwt
from fastapi import APIRouter
from sqlalchemy import select

from gtm.modules.content import bell, chains, make_live, piece_extras, publish, queues, service, suggested, tool_publish_flow
from gtm.modules.content_sequences import agent as content_agent
from gtm.modules.content.models import ApprovalLinkRecord as Link
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import ApprovalLink, ContentApprovalSettings, ContentApprovalSettingsChange, ApproveByLink, ContentPieceDetail, LinkView, MarkPosted, SendBackByLink, SuggestedChains, SuggestedChainsIn
from gtm.modules.marketing_assets import service as assets
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import CurrentActor
from gtm.platform.config import get_settings
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["content"])  # included by gtm.modules.content.api, before its /{piece_id} routes
LINK_KEY, APPROVERS_KEY, LINK_DAYS, TOKEN_TYPE = "content_email_link_approval", "content_kind_approvers", 3, "content-approve"
ASSET_KIND = {"post": "post", "newsletter": "newsletter", "page": "page", "article": "article", "case_study": "article", "ad_copy": "ad", "video": "video", "share_kit": "share_kit", "comparison_page": "page", "founder_post": "post"}


async def _settings(session: DbSession) -> ContentApprovalSettings:
    stored = (await load_settings(session)).event_sweeps or {}
    ids = {kind: uuid.UUID(who) for kind, who in (stored.get(APPROVERS_KEY) or {}).items()}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(set(ids.values())), UserRecord.is_active.is_(True)))).all()} if ids else {}
    return ContentApprovalSettings(email_link_approval=bool(stored.get(LINK_KEY)), approvers={k: PersonRef(id=i, name=people[i].name) for k, i in ids.items() if i in people},
                            chains=await chains.view(session), role_holders=await chains.holders_view(session), delegate=await chains.delegate_view(session))  # fmt: skip


async def standing_approver(session: DbSession, kind: str) -> uuid.UUID | None:
    """The approver an admin set for this kind of piece, used when a new draft names none."""
    person = (await _settings(session)).approvers.get(kind)
    return person.id if person else None


@router.get("/settings", response_model=ContentApprovalSettings)
async def get_content_approval_settings(session: DbSession, actor: CurrentActor) -> ContentApprovalSettings:
    """The standing approver for each kind of piece, and whether approval links are on."""
    service.require_marketing(actor)
    return await _settings(session)


@router.put("/settings", response_model=ContentApprovalSettings)
async def put_content_approval_settings(body: ContentApprovalSettingsChange, session: DbSession, actor: CurrentActor) -> ContentApprovalSettings:
    """Admins only: choose a standing approver per kind, and turn approval links on (default off)."""
    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin changes these settings.")
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})
    if body.email_link_approval is not None:
        stored[LINK_KEY] = body.email_link_approval
    if body.approvers is not None:
        chosen = dict(stored.get(APPROVERS_KEY) or {})
        for kind, who in body.approvers.items():
            if who is None:
                chosen.pop(kind, None)
            elif await session.scalar(select(UserRecord.id).where(UserRecord.id == who, UserRecord.is_active.is_(True))) is None:
                raise Unprocessable("The approver must be an active teammate.")
            else:
                chosen[kind] = str(who)
        stored[APPROVERS_KEY] = chosen
    if body.chains is not None:
        stored[chains.CHAINS_KEY] = await chains.save(session, dict(stored.get(chains.CHAINS_KEY) or {}), body.chains)
    if body.role_holders is not None:
        stored[chains.HOLDERS_KEY] = await chains.save_holders(session, dict(stored.get(chains.HOLDERS_KEY) or {}), body.role_holders)
    if body.delegate is not None:
        stored[chains.DELEGATE_KEY] = await chains.save_delegate(session, body.delegate)
    row.event_sweeps = stored
    await session.commit()
    return await _settings(session)


async def apply_posted(session: DbSession, by_id: uuid.UUID | None, piece, address: str, asset_id: uuid.UUID | None = None) -> None:
    """The one Mark as posted: the address is required and lands on the piece's marketing asset. Used by the button and by the publish step when it sees a page is live (by_id empty then). Does not commit."""
    url = address.strip()
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Unprocessable("Give the address it was posted at, starting with http:// or https://.")
    now = utc_now_naive()
    asset = await session.get(AssetRecord, asset_id or piece.asset_id) if (asset_id or piece.asset_id) else None
    if (asset_id or piece.asset_id) and asset is None:
        raise Unprocessable("That asset doesn't exist.")
    if asset is None and (found := await assets.find_by_address(session, url)) is not None:  # the page is already registered (an imported Pillar page): attach to it, never a second asset...
        if await session.scalar(select(Piece.id).where(Piece.asset_id == found.id, Piece.id != piece.id).limit(1)) is None:  # ...unless another piece already posted at this address (that stays refused below)
            asset = found
            asset.channel, asset.program = asset.channel or piece.channel, asset.program or piece.program
    if asset is None:
        key = await assets._unique_key(session, assets.slug(piece.title) or "piece")
        asset = AssetRecord(id=uuid.uuid4(), asset_key=key, title=piece.title[:300], kind=ASSET_KIND.get(piece.kind, "other"), channel=piece.channel, program=piece.program,
                            author_id=piece.author_id, owner_id=piece.owner_id, created_by_id=by_id)  # fmt: skip
        session.add(asset)
    asset.url = asset.url if asset.url and await assets.find_by_address(session, url) is asset else await assets._check_url(session, url, asset.id)  # an attached page keeps its registered address
    asset.status, asset.posted_at = "posted", asset.posted_at or now
    await session.flush()
    piece.status, piece.posted_url, piece.posted_at, piece.asset_id, piece.owner_id = "posted", url, now, asset.id, None
    await bell.clear_make_live(session, piece)  # the publisher's 'make it live' alert closes now, not on the next sweep
    session.add(service.Event(piece_id=piece.id, kind="posted", by_id=by_id, body=url, created_at=now))
    piece.updated_at = now


async def _seats(body: SuggestedChainsIn) -> dict[str, uuid.UUID]:
    return {seat: who for seat, who in (("seo", body.seo), ("head", body.head), ("keeper", body.keeper), ("final", body.final)) if who is not None}


@router.post("/settings/suggested-chains/preview", response_model=SuggestedChains)
async def preview_suggested_chains(body: SuggestedChainsIn, session: DbSession, actor: CurrentActor) -> SuggestedChains:
    """Admins only: what Suggested chains would do, kind by kind. Writes nothing."""
    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin changes these settings.")
    return SuggestedChains(kinds=await suggested.plan(session, await _seats(body)))


@router.post("/settings/suggested-chains/apply", response_model=SuggestedChains)
async def apply_suggested_chains(body: SuggestedChainsIn, session: DbSession, actor: CurrentActor) -> SuggestedChains:
    """Admins only: fill in the approval steps for every kind that has none. A kind that already has steps is never changed; a kind whose seat you left empty is skipped and reported."""
    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin changes these settings.")
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})
    stored[chains.CHAINS_KEY], rows = await suggested.apply(session, dict(stored.get(chains.CHAINS_KEY) or {}), await _seats(body))
    row.event_sweeps = stored
    await session.commit()
    return SuggestedChains(kinds=rows)


@router.post("/{piece_id}/mark-posted", response_model=ContentPieceDetail)
async def mark_content_piece_posted(piece_id: uuid.UUID, body: MarkPosted, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """After you posted an approved piece by hand: say where. A public address (written to the piece's marketing asset, starts the measure), or for a newsletter Sent from Brevo with its send date, or an explicit No link (no measure starts)."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    service.need(service.may_edit(actor, piece, (await service.step_people(session, piece))[0]) or actor.user_id == await queues.publisher_of(session, piece), "Only its author, whoever makes it live, or an admin can mark it as posted.")
    service.need_status(piece, "approved")
    if piece.kind == "page":  # a Pillar page is never posted by hand, whatever its website section or the publish route (kind rule, not a switch)
        raise Conflict("A page is marked as posted by the website check when it sees it live: there is no Mark as posted by hand for a page. Send it to the website staging area and a team member takes it live.")
    if publish.by_check_only(piece):
        raise Conflict("This one goes to the website: the website check marks it as posted when it sees it live. To post it by hand instead, clear its website section first.")
    if await tool_publish_flow.by_tool_only(session, piece):
        raise Conflict("This one goes out through its tool, which reports back when it is posted or sent. Use the button on the piece, or Refresh status.")
    if body.how == "link":
        await apply_posted(session, actor.user_id, piece, body.url or "", body.asset_id)  # a real address: starts the 14-day measure
    else:
        make_live.apply_without_link(session, actor, piece, body)
        await bell.clear_make_live(session, piece)  # Brevo / No link: the publisher's alert closes now too
    await session.commit()
    return await service.detail(session, actor, piece)


async def _link_allowed(session: DbSession) -> None:
    if not (await _settings(session)).email_link_approval:
        raise Forbidden("Approval links aren't turned on.")


@router.post("/{piece_id}/approval-link", response_model=ApprovalLink, status_code=201)
async def make_content_approval_link(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ApprovalLink:
    """A single-use link that opens the piece for its approver to approve; only while it is in review and only if an admin turned links on. Nothing is sent."""
    service.require_marketing(actor)
    await _link_allowed(session)
    piece = await service.get(session, piece_id)
    service.need(actor.is_admin or actor.user_id in (piece.author_id, piece.approver_id), "Only its author, its approver or an admin can make a link.")
    service.need_status(piece, "in_review")
    service.need_approver(piece)
    now = utc_now_naive()
    link = Link(id=uuid.uuid4(), piece_id=piece.id, approver_id=piece.approver_id, expires_at=now + timedelta(days=LINK_DAYS), created_by_id=actor.user_id, created_at=now)
    session.add(link)
    service.log(session, piece, actor, "link_made")
    await session.commit()
    settings = get_settings()
    token = jwt.encode({"typ": TOKEN_TYPE, "jti": str(link.id), "step": piece.chain_step, "stage": piece.stage, "exp": link.expires_at}, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return ApprovalLink(url=f"/content-approval?approve={token}", expires_at=link.expires_at)


async def _open_link(session: DbSession, actor: CurrentActor, token: str) -> tuple[Link, Piece]:
    """Check a link and return it with its piece. NOT a Marketing endpoint: the account owner who approves their own step is usually a Sales rep with no Marketing access, so the token plus
    "signed in as the named approver" is the whole door. It opens the one piece the token was made for and nothing else."""
    await _link_allowed(session)
    settings = get_settings()
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        link = await session.get(Link, uuid.UUID(claims["jti"])) if claims.get("typ") == TOKEN_TYPE else None
    except (jwt.PyJWTError, ValueError, KeyError):
        link = None
    if link is None or link.expires_at < utc_now_naive():
        raise Unprocessable("This link has expired or isn't valid.")
    if link.used_at is not None:
        raise Conflict("This link has already been used.")
    piece = await service.get(session, link.piece_id)
    service.need(actor.is_admin or actor.user_id == link.approver_id, "This link is for its approver: sign in as them.")
    service.need_status(piece, "in_review")
    # A link is for ONE step of ONE stage: once the piece has moved on (another step, another stage, another approver) the old link opens nothing.
    if claims.get("step") != piece.chain_step or claims.get("stage") != piece.stage or piece.approver_id != link.approver_id:
        raise Conflict("This link was for an earlier step: the piece has moved on. Open the piece to approve it.")
    return link, piece


async def _answer(session: DbSession, actor: CurrentActor, piece: Piece) -> ContentPieceDetail:
    """The piece after a decision. Someone outside Marketing gets it without its team discussion."""
    out = await service.detail(session, actor, piece)
    return out if actor.can("marketing_workspace") else out.model_copy(update={"events": []})


@router.post("/link/view", response_model=LinkView)
async def view_content_piece_by_link(body: ApproveByLink, session: DbSession, actor: CurrentActor) -> LinkView:
    """What the link is for: the piece's text, who asked and which step. Reading it does not use the link up."""
    _, piece = await _open_link(session, actor, body.token)
    author = (await service._people(session, piece.author_id)).get(piece.author_id) if piece.author_id else None
    return LinkView(piece_id=piece.id, title=piece.title, kind=piece.kind, body=piece.body, requested_by=PersonRef(id=author.id, name=author.name) if author else None, step=chains.step_text(piece), status=piece.status)


@router.post("/approve-by-link", response_model=ContentPieceDetail)
async def approve_content_piece_by_link(body: ApproveByLink, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """Approve through a link: the approver signed in as themselves (an admin may too), once, before it expires. Same rules as Approve. Marketing access is not needed."""
    link, piece = await _open_link(session, actor, body.token)
    service.need_someone_else(actor, piece)
    accepted = piece_extras.accepted_text(piece, body.reason)  # a failed Checker needs the reason, same as Approve; refused before the link is used up
    link.used_at = utc_now_naive()
    if await chains.approve(session, actor, piece):
        piece.status, piece.owner_id, piece.approved_at, piece.approved_by_id = "approved", piece.author_id, link.used_at, actor.user_id
        service.log(session, piece, actor, "approved_by_link", accepted)
        await content_agent.start_package(session, piece, link.used_at)
        await tool_publish_flow.on_approved(session, piece, link.used_at)
    elif accepted:
        service.log(session, piece, actor, "comment", accepted)
    await bell.after_approve(session, piece)
    await session.commit()
    return await _answer(session, actor, piece)


@router.post("/send-back-by-link", response_model=ContentPieceDetail)
async def send_back_content_piece_by_link(body: SendBackByLink, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """Send it back to its author through the link, with what to change. Uses the link up, like approving does."""
    link, piece = await _open_link(session, actor, body.token)
    service.need_someone_else(actor, piece)
    link.used_at = utc_now_naive()
    piece.status, piece.owner_id = "sent_back", piece.author_id
    service.log(session, piece, actor, "sent_back", body.body.strip())
    await session.commit()
    return await _answer(session, actor, piece)
