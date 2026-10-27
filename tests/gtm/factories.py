"""Small builders for gtm tests. They insert rows with SQL so tests don't depend on legacy models."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform.config import get_settings


async def make_user(
    session: AsyncSession,
    *,
    role: str = "ae",
    name: str | None = None,
    email: str | None = None,
    is_active: bool = True,
) -> uuid.UUID:
    user_id = uuid.uuid4()
    short = user_id.hex[:8]
    await session.execute(
        text(
            "INSERT INTO users (id, email, name, google_id, role, is_active) "
            "VALUES (:id, :email, :name, :google_id, :role, :is_active)"
        ),
        {
            "id": user_id,
            "email": email or f"{role}-{short}@beacon.test",
            "name": name or f"{role.upper()} {short}",
            "google_id": f"google-{short}",
            "role": role,
            "is_active": is_active,
        },
    )
    return user_id


def token_for(
    user_id: uuid.UUID,
    role: str = "ae",
    *,
    impersonated_by: uuid.UUID | None = None,
    secret: str | None = None,
    expires_in: timedelta = timedelta(hours=1),
) -> str:
    now = datetime.now(timezone.utc)
    claims: dict[str, Any] = {"sub": str(user_id), "role": role, "iat": now, "exp": now + expires_in}
    if impersonated_by:
        claims["imp_by"] = str(impersonated_by)
    return jwt.encode(claims, secret or get_settings().jwt_secret, algorithm="HS256")


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
