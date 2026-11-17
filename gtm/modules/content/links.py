"""Content pieces: the customer a piece is about, the approved facts it uses, and the checks that stop approval until both are in order. Nothing here sends anything."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import permissions as advocacy
from gtm.modules.client_facts import service as facts
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.competitor_claims import service as claim_rules
from gtm.modules.competitor_claims.models import CompetitorClaimRecord as ClaimRow
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import LinkedAccount, LinkedClaim, LinkedFact
from gtm.modules.marketing.tables import companies
from gtm.platform.errors import Conflict, NotFound, Unprocessable


async def check_links(session: AsyncSession, account_id: uuid.UUID | None, fact_ids: list[uuid.UUID]) -> None:
    """On save: the account is a live customer, and every linked fact exists and is about that same customer."""
    if account_id is not None:
        if (await session.execute(select(companies.c.id).where(companies.c.id == account_id, companies.c.deleted_at.is_(None)))).first() is None:
            raise NotFound("That customer account doesn't exist.")
        await facts.need_customer(session, account_id)
    if not fact_ids:
        return
    rows = {f.id: f for f in (await session.scalars(select(Fact).where(Fact.id.in_(set(fact_ids))))).all()}
    for fact_id in fact_ids:
        fact = rows.get(fact_id)
        if fact is None:
            raise NotFound("One of those facts doesn't exist.")
        if fact.account_id is None:
            continue  # a fact about a customer that is only a typed name is not tied to an account, so any piece may use it
        if account_id is None:
            raise Unprocessable("Pick the customer first: facts belong to a customer.")
        if fact.account_id != account_id:
            raise Unprocessable(f"“{fact.claim[:60]}” is about a different customer.")


async def check_claims(session: AsyncSession, claim_ids: list[uuid.UUID]) -> None:
    """On save: every linked competitor claim exists and is not retired (a draft or expired one may be linked; approving the piece is what needs them in order)."""
    if not claim_ids:
        return
    rows = {c.id: c for c in (await session.scalars(select(ClaimRow).where(ClaimRow.id.in_(set(claim_ids))))).all()}
    for claim_id in claim_ids:
        claim = rows.get(claim_id)
        if claim is None:
            raise NotFound("One of those competitor claims doesn't exist.")
        if claim.status == "retired":
            raise Unprocessable(f"“{claim.claim[:60]}” was retired: pick a current claim.")


async def need_clear_to_approve(session: AsyncSession, piece: Piece) -> None:
    """Before approving: a case study (or any piece that names a customer) needs that customer's sign-off on record (P-18), and every fact it uses must be approved and unexpired (P-27)."""
    if piece.kind == "case_study" and piece.account_id is None:
        raise Conflict("A case study can't be approved until you say which customer it is about.")
    if piece.account_id is not None:
        # a case study needs the case-study permission; any other piece that names the customer needs the logo-and-name permission
        sign = await advocacy.signoff(session, piece.account_id, "case_study" if piece.kind == "case_study" else "logo")
        if not sign.ok:
            raise Conflict(f"Can't approve yet: {sign.reason}")
    ids = [uuid.UUID(str(i)) for i in piece.fact_ids or []]
    if ids:
        check = await facts.use_check(session, ids)
        if not check.ok:
            raise Conflict("Can't approve yet: " + "; ".join(check.reasons) + ".")
    claim_ids = [uuid.UUID(str(i)) for i in piece.claim_ids or []]
    if claim_ids:  # a page that makes a statement about a competitor needs each claim approved and unexpired
        said = await claim_rules.use_check(session, claim_ids)
        if not said.ok:
            raise Conflict("Can't approve yet: " + "; ".join(said.reasons) + ".")


async def linked(session: AsyncSession, pieces: list[Piece]) -> tuple[dict[uuid.UUID, LinkedAccount], dict[uuid.UUID, LinkedFact]]:
    """Names for the accounts and facts these pieces point to, in one read each."""
    account_ids = {p.account_id for p in pieces if p.account_id}
    fact_ids = {uuid.UUID(str(i)) for p in pieces for i in p.fact_ids or []}
    accounts = {r.id: LinkedAccount(id=r.id, name=r.name) for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(account_ids)))).all()} if account_ids else {}
    rows = {f.id: LinkedFact(id=f.id, claim=f.claim, value=f.value, status=facts.effective(f)) for f in (await session.scalars(select(Fact).where(Fact.id.in_(fact_ids)))).all()} if fact_ids else {}
    return accounts, rows


async def linked_claims(session: AsyncSession, pieces: list[Piece]) -> dict[uuid.UUID, LinkedClaim]:
    """Names for the competitor claims these pieces point to, in one read."""
    ids = {uuid.UUID(str(i)) for p in pieces for i in p.claim_ids or []}
    return {c.id: LinkedClaim(id=c.id, competitor=c.competitor, claim=c.claim, status=claim_rules.effective(c)) for c in (await session.scalars(select(ClaimRow).where(ClaimRow.id.in_(ids)))).all()} if ids else {}
