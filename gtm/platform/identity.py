"""Users as gtm sees them, and the workspace-level capabilities of each role."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

ROLES = ("superadmin", "admin", "ae", "sdr", "marketing", "agency")
ADMIN_ROLES = frozenset({"admin", "superadmin"})

# Workspace-level powers, configurable per role in Settings (same keys and
# defaults as the legacy app). Record-level actions are deliberately absent:
# access inside the team stays open by owner decision, so there is nothing to gate.
CAPABILITY_DEFAULTS: dict[str, dict[str, bool]] = {
    "ae": {
        "crm_import": False,
        "prospect_migration": True,
        "manage_team": False,
        "run_pre_meeting_intel": True,
        "manage_reports": False,
    },
    "sdr": {
        "crm_import": False,
        "prospect_migration": True,
        "manage_team": False,
        "run_pre_meeting_intel": False,
        "manage_reports": False,
    },
    "marketing": {
        "crm_import": False,
        "prospect_migration": False,
        "manage_team": False,
        "run_pre_meeting_intel": False,
        "manage_reports": False,
    },
    "agency": {
        "crm_import": False,
        "prospect_migration": False,
        "manage_team": False,
        "run_pre_meeting_intel": False,
        "manage_reports": False,
    },
}
CAPABILITIES = tuple(CAPABILITY_DEFAULTS["ae"])


class UserRecord(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String)
    is_active: Mapped[bool]
    avatar_url: Mapped[str | None] = mapped_column(String)


class WorkspaceSettingsRecord(Base):
    __tablename__ = "workspace_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    role_permissions: Mapped[dict[str, Any] | None] = mapped_column(JSON)


async def capabilities_for(session: AsyncSession, role: str) -> frozenset[str]:
    if role in ADMIN_ROLES:
        return frozenset(CAPABILITIES)
    defaults = CAPABILITY_DEFAULTS.get(role)
    if defaults is None:
        # Unknown or blank roles get nothing, as in the legacy app.
        return frozenset()
    configured = await session.scalar(
        select(WorkspaceSettingsRecord.role_permissions).where(WorkspaceSettingsRecord.id == 1)
    )
    overrides = configured.get(role) if isinstance(configured, dict) else None
    if not isinstance(overrides, dict):
        overrides = {}
    return frozenset(key for key, default in defaults.items() if bool(overrides.get(key, default)))
