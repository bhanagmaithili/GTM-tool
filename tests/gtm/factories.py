"""Small builders for gtm tests. They insert rows with SQL so tests don't depend on legacy models."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from sqlalchemy import func, insert, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform.config import get_settings
from gtm.platform.types import utc_now_naive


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


async def make_account(
    session: AsyncSession,
    *,
    name: str = "Acme",
    domain: str | None = None,
    **columns: Any,
) -> uuid.UUID:
    """An account in its own sourcing batch (a trigger requires one), with a Zippy ID like most accounts have."""
    batch_id = uuid.uuid4()
    await session.execute(
        text(
            "INSERT INTO sourcing_batches (id, filename, status, created_at, updated_at) "
            "VALUES (:id, 'test.csv', 'completed', now(), now())"
        ),
        {"id": batch_id},
    )
    account_id = uuid.uuid4()
    values = {
        "id": account_id, "name": name, "domain": domain or f"{account_id.hex[:10]}.example", "sourcing_batch_id": batch_id,
        "email_cc_alias": f"account-{account_id.hex[:10]}", **columns,
    }  # fmt: skip
    names = ", ".join(values)
    params = ", ".join(f":{key}" for key in values)
    await session.execute(text(f"INSERT INTO companies ({names}) VALUES ({params})"), values)
    return account_id


async def make_prospect(
    session: AsyncSession,
    account_id: uuid.UUID | None,
    *,
    first_name: str = "Pat",
    last_name: str = "Lee",
    **columns: Any,
) -> uuid.UUID:
    """A prospect (contact row); any column can be set, JSON and arrays included."""
    from gtm.modules.prospects.models import ProspectRecord

    prospect_id = uuid.uuid4()
    values = {
        "id": prospect_id,
        "company_id": account_id,
        "first_name": first_name,
        "last_name": last_name,
        "email": f"{prospect_id.hex[:8]}@acme.example",
        "created_at": func.now(),
        "updated_at": func.now(),
        **columns,
    }
    await session.execute(insert(ProspectRecord).values(**values))
    return prospect_id


async def make_deal(session: AsyncSession, account_id: uuid.UUID | None, *, name: str = "Acme - Beacon", stage: str = "demo_done", **columns: Any) -> uuid.UUID:
    """A deal; any column can be set (JSON included)."""
    from gtm.modules.deals.models import DealRecord

    deal_id = uuid.uuid4()
    values = {
        "id": deal_id,
        "company_id": account_id,
        "name": name,
        "stage": stage,
        "pipeline_type": "deal",
        "email_cc_alias": f"deal-{deal_id.hex[:12]}",
        "tags": [],
        "use_case": [],
        "created_at": func.now(),
        "updated_at": func.now(),
        **columns,
    }
    await session.execute(insert(DealRecord).values(**values))
    return deal_id


async def link_stakeholder(session: AsyncSession, deal_id: uuid.UUID, contact_id: uuid.UUID, role: str | None = None, by_person: bool | None = None) -> None:
    """A stakeholder; a role someone chose (anything but the account linker's) means a person put them there, as the migration read it."""
    await session.execute(
        text("INSERT INTO deal_contacts (deal_id, contact_id, role, added_at, by_person) VALUES (:d, :c, :r, now(), :p)"),
        {"d": deal_id, "c": contact_id, "r": role, "p": (role not in (None, "auto_linked")) if by_person is None else by_person},
    )


async def add_activity(session: AsyncSession, **columns: Any) -> uuid.UUID:
    """An activity row (call, email, linkedin, stage_change, ...); metadata as a dict."""
    activity_id = uuid.uuid4()
    values = {"id": activity_id, "created_at": utc_now_naive(), **{k: json.dumps(v) if k == "metadata" else v for k, v in columns.items()}}
    names = ", ".join(values)
    params = ", ".join(f":{key}" for key in values)
    await session.execute(text(f"INSERT INTO activities ({names}) VALUES ({params})"), values)
    return activity_id


async def insert_row(session: AsyncSession, table: str, **columns: Any) -> uuid.UUID:
    """A row in any table by name, for fixtures the modules only read (JSON values as dicts)."""
    values = {"id": uuid.uuid4(), **{k: json.dumps(v) if isinstance(v, dict | list) and k in JSON_COLUMNS else v for k, v in columns.items()}}
    names = ", ".join(f'"{key}"' for key in values)
    params = ", ".join(f":{key}" for key in values)
    await session.execute(text(f"INSERT INTO {table} ({names}) VALUES ({params})"), values)
    return values["id"]


# Columns stored as JSON, which a raw insert must send as text.
JSON_COLUMNS = frozenset({"metadata", "variants", "talking_points", "enrichment_data", "generation_context", "attendees", "research_data"})
