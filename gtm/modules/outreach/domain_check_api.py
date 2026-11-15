"""Settings → Outreach → Check email domains with AI before flagging, and the AI-accepted domains on an account."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.outreach import domain_check_settings
from gtm.modules.outreach.domain_check_settings import AiAcceptedDomain, DomainCheckStatus, DomainCheckSwitch
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["outreach"])


@router.get("/outreach/domain-check", response_model=DomainCheckStatus)
async def get_email_domain_check(session: DbSession, actor: CurrentActor) -> DomainCheckStatus:
    """The switch, and what the check did in the last 24 hours."""
    return await domain_check_settings.status(session, actor, utc_now_naive())


@router.put("/outreach/domain-check", response_model=DomainCheckStatus)
async def switch_email_domain_check(body: DomainCheckSwitch, session: DbSession, actor: CurrentActor) -> DomainCheckStatus:
    """Switch the check on or off (admins)."""
    return await domain_check_settings.switch(session, actor, body.on, utc_now_naive())


@router.get("/outreach/domain-check/accounts/{account_id}", response_model=list[AiAcceptedDomain])
async def list_ai_accepted_domains(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[AiAcceptedDomain]:
    """The email domains the AI accepted for this account, each with its reason."""
    return await domain_check_settings.accepted_for(session, account_id)


@router.delete("/outreach/domain-check/accounts/{account_id}/{domain}", response_model=list[AiAcceptedDomain])
async def remove_ai_accepted_domain(account_id: uuid.UUID, domain: str, session: DbSession, actor: CurrentActor) -> list[AiAcceptedDomain]:
    """Take an AI-accepted domain off the account (anyone who can edit the account). It is never accepted again."""
    return await domain_check_settings.remove(session, actor, account_id, domain, utc_now_naive())
