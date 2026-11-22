"""The Newsletter's Brevo sender row on the Channel types screen (marketing admins only). Reads and writes the one settings key ``content_brevo_sender``; nothing is sent, posted or spent."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.marketing_plan import brevo_sender
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.brevo_sender import BrevoSender, BrevoSenderBody
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/workflows/brevo-sender", tags=["marketing workflows"])


@router.get("", response_model=BrevoSender)
async def workflow_brevo_sender(session: DbSession, actor: MarketingAdmin) -> BrevoSender:
    """The sender name and email the Brevo packager uses for the Newsletter draft (empty until an admin types them)."""
    return await brevo_sender.read(session)


@router.put("", response_model=BrevoSender)
async def workflow_save_brevo_sender(body: BrevoSenderBody, session: DbSession, actor: MarketingAdmin) -> BrevoSender:
    """Set the sender: a name and an email address, otherwise 422 with the reason. Nothing is sent."""
    row = await brevo_sender.save(session, body)
    await session.commit()
    return row
