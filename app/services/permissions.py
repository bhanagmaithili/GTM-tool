from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError
from app.models.settings import WorkspaceSettings
from app.models.user import User


async def get_workspace_settings_row(session: AsyncSession) -> WorkspaceSettings:
    row = await session.get(WorkspaceSettings, 1)
    if row is None:
        row = WorkspaceSettings(id=1)
        session.add(row)
        await session.commit()
        await session.refresh(row)
    return row


async def user_has_permission(session: AsyncSession, user: User, permission_key: str) -> bool:
    """The rebuilt app's rule, so both apps agree: the role's permissions (gtm.platform.identity's one list), then
    what's given to or taken from the person in Settings → Roles & permissions."""
    from sqlmodel import select

    from gtm.platform.identity import UserPermissionRecord, resolve_person

    if user.is_admin:
        return True
    row = await get_workspace_settings_row(session)
    personal = await session.execute(
        select(UserPermissionRecord.capability, UserPermissionRecord.allowed).where(UserPermissionRecord.user_id == user.id)
    )
    return permission_key in resolve_person(user.role or "", row.role_permissions, dict(personal.all()))


async def require_workspace_permission(session: AsyncSession, user: User, permission_key: str) -> None:
    if await user_has_permission(session, user, permission_key):
        return
    raise ForbiddenError("You do not have permission to perform this action")


async def can_view_all_prospects(session: AsyncSession, user: User) -> bool:
    """Every authenticated teammate can view all prospects; edits require ownership."""
    return True


async def can_view_all_deals(session: AsyncSession, user: User) -> bool:
    """The live deal pipeline is visible to every authenticated teammate.

    Keep this helper (and its signature) so callers cannot accidentally bring
    back ownership-based deal scoping. The legacy per-user allowlist is no
    longer consulted; it remains in the settings table solely for backwards
    compatibility with existing workspaces.
    """
    return True
