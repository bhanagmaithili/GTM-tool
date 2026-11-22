"""The Newsletter's Brevo sender (name and email), a Marketing setting an admin types on the Channel types screen. It lives in the one existing workspace settings key ``content_brevo_sender`` (the event_sweeps map: no table, no migration) that the Brevo packager's input
(content_sequences.v2_inputs) reads. Marketing admins only (the routes depend on MarketingAdmin). Nothing is sent, posted or spent here."""
from __future__ import annotations

import re

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Unprocessable

KEY = "content_brevo_sender"
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class BrevoSender(BaseModel):
    name: str = Field("", description="The sender name the newsletter goes out under; empty until an admin sets it.")
    email: str = Field("", description="The sender email (a verified Brevo sender); empty until an admin sets it.")
    set: bool = Field(False, description="True when both are set (the Brevo packager can be built).")


class BrevoSenderBody(BaseModel):
    name: str = Field(max_length=80)
    email: str = Field(max_length=200)


async def read(session: AsyncSession) -> BrevoSender:
    stored = ((await load_settings(session)).event_sweeps or {}).get(KEY)
    stored = stored if isinstance(stored, dict) else {}
    name, email = str(stored.get("name") or "").strip(), str(stored.get("email") or "").strip()
    return BrevoSender(name=name, email=email, set=bool(name and _EMAIL.match(email)))


async def save(session: AsyncSession, body: BrevoSenderBody) -> BrevoSender:
    name, email = " ".join(body.name.split()), body.email.strip()
    if not name:
        raise Unprocessable("Type the sender name.")
    if not _EMAIL.match(email):
        raise Unprocessable("Type the sender email as name@company.com.")
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: {"name": name, "email": email}}
    await session.flush()
    return await read(session)
