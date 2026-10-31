"""The context API under /api/v1, for agents rather than people: Studio calls it with the service token (spec section 27)."""
import hmac
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.core.dependencies import DBSession
from gtm.modules.context import service
from gtm.platform.config import get_settings
from gtm.platform.types import utc_now_naive


def _require_service_token(x_beacon_service_token: str | None = Header(default=None)) -> None:
    """With no token set on the server, nothing gets in."""
    expected = get_settings().crm_service_token
    if not expected or not x_beacon_service_token or not hmac.compare_digest(x_beacon_service_token.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "A service token is required.")


router = APIRouter(prefix="/context", tags=["context"], dependencies=[Depends(_require_service_token)])


def _found(built: dict[str, Any] | None) -> dict[str, Any]:
    if built is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That record doesn't exist.")
    return built


@router.get("/contact/{contact_id}")
async def contact_context(contact_id: UUID, session: DBSession) -> dict[str, Any]:
    return _found(await service.for_contact(session, contact_id, utc_now_naive()))


@router.get("/account/{company_id}")
async def account_context(company_id: UUID, session: DBSession) -> dict[str, Any]:
    return _found(await service.for_account(session, company_id, utc_now_naive()))


@router.get("/deal/{deal_id}")
async def deal_context(deal_id: UUID, session: DBSession) -> dict[str, Any]:
    return _found(await service.for_deal(session, deal_id, utc_now_naive()))
