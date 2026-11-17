"""Reading and changing who may do what. Only admins change permissions, and every change goes in the access log."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.access.schemas import AccessEvent, AccessLog, AccessView, PermissionInfo, PersonAccess, PersonalUpdate, RolesUpdate
from gtm.platform import access_log
from gtm.platform.access_log import ACTIONS, AccessEventRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import (
    ADMIN_ROLES, BY_KEY, EDITABLE_ROLES, NAMED_ONLY, PERMISSIONS, UserPermissionRecord, UserRecord, WorkspaceSettingsRecord, resolve_person, resolve_role,
    role_permissions,
)  # fmt: skip
from gtm.platform.schemas import PersonRef

# Admins can already do everything, so a permission of their own only says something about their job: reviewing (My Day leads with it), or
# working in Partnerships, which makes Partnerships where they open (spec 46.3).
ADMIN_JOBS = frozenset({"review_sales_sourcing", "review_partner_sourcing", "partner_workspace", "marketing_workspace", "marketing_admin", "tier1_approve"})


def can_edit(actor: Actor) -> bool:
    return actor.is_admin and not actor.impersonated_by


def _require_edit(actor: Actor) -> None:
    if not can_edit(actor):
        raise Forbidden("Only admins change permissions.")


def _effective(role: str, configured: dict, grants: dict[str, bool]) -> frozenset[str]:
    """What the person can do, the same as ``capabilities_for``: an admin other than the CEO holds a named-only permission only if granted by name."""
    held = resolve_person(role, configured, grants)
    if role in ADMIN_ROLES and role != "ceo":
        held = frozenset(c for c in held if c not in NAMED_ONLY or grants.get(c) is True)
    return held


async def view(session: AsyncSession, actor: Actor) -> AccessView:
    configured = await role_permissions(session)
    users = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)).order_by(UserRecord.name))).all()
    rows = (await session.scalars(select(UserPermissionRecord))).all()
    personal: dict[uuid.UUID, dict[str, bool]] = {}
    for row in rows:
        if row.capability in BY_KEY:
            personal.setdefault(row.user_id, {})[row.capability] = row.allowed
    people = [PersonAccess(user=PersonRef(id=u.id, name=u.name or u.email), role=u.role, personal=personal.get(u.id, {}),
                           effective=sorted(_effective(u.role, configured, personal.get(u.id, {})))) for u in users]  # fmt: skip
    return AccessView(
        permissions=[PermissionInfo(key=p.key, label=p.label, does=p.does, group=p.group) for p in PERMISSIONS],
        roles={role: sorted(resolve_role(role, configured)) for role in EDITABLE_ROLES}, people=people, can_edit=can_edit(actor),
    )  # fmt: skip


async def save_roles(session: AsyncSession, actor: Actor, body: RolesUpdate) -> AccessView:
    _require_edit(actor)
    if unknown := [r for r in body.roles if r not in EDITABLE_ROLES]:
        raise Unprocessable(f"{unknown[0]} isn't a role whose permissions can change (admins may do everything).")
    if unknown := [c for flags in body.roles.values() for c in flags if c not in BY_KEY]:
        raise Unprocessable(f"No such permission: {unknown[0]}.")
    if named := [c for flags in body.roles.values() for c in flags if c in NAMED_ONLY]:
        raise Unprocessable(f"{BY_KEY[named[0]].label} is given to a person by name, never to a whole role.")
    row = await session.get(WorkspaceSettingsRecord, 1)
    if row is None:
        row = WorkspaceSettingsRecord(id=1, role_permissions={})
        session.add(row)
    stored = dict(row.role_permissions or {})
    before = {role: sorted(resolve_role(role, stored)) for role in body.roles}
    for role, flags in body.roles.items():
        stored[role] = {**(stored.get(role) or {}), **{cap: bool(on) for cap, on in flags.items()}}
    row.role_permissions = stored
    after = {role: sorted(resolve_role(role, stored)) for role in body.roles}
    changes = {role: {"added": sorted(set(after[role]) - set(before[role])), "removed": sorted(set(before[role]) - set(after[role]))} for role in body.roles}
    changes = {role: c for role, c in changes.items() if c["added"] or c["removed"]}
    if changes:
        summary = "; ".join(f"{role}: " + ", ".join([*(f"+{c}" for c in ch["added"]), *(f"-{c}" for c in ch["removed"])]) for role, ch in changes.items())
        await access_log.record(session, actor_id=actor.user_id, action="role_permissions", summary=summary, detail=changes)
    await session.commit()
    return await view(session, actor)


async def save_personal(session: AsyncSession, actor: Actor, user_id: uuid.UUID, body: PersonalUpdate) -> AccessView:
    _require_edit(actor)
    if body.capability not in BY_KEY:
        raise Unprocessable(f"No such permission: {body.capability}.")
    if body.capability in NAMED_ONLY:
        if not (actor.role == "ceo" or "marketing_admin" in actor.capabilities):
            raise Forbidden("Only the CEO, or someone who runs the marketing plan, gives or takes these permissions.")
        if user_id == actor.user_id and actor.role != "ceo":  # a holder may give or take it for other people, never for themselves: only the CEO changes their own
            raise Forbidden("You cannot give or take this permission for yourself.")
    user = await session.get(UserRecord, user_id)
    if user is None or not user.is_active:
        raise NotFound("No active teammate with that id.")
    if user.role in ADMIN_ROLES and (body.capability not in ADMIN_JOBS or body.allowed is False):
        raise Unprocessable(f"{user.name} is an admin and may already do everything.")
    label = BY_KEY[body.capability].label
    if body.allowed is None:
        await session.execute(delete(UserPermissionRecord).where(UserPermissionRecord.user_id == user_id, UserPermissionRecord.capability == body.capability))
        what = f"{label}: back to {user.name}'s role setting"
    else:
        row = await session.get(UserPermissionRecord, (user_id, body.capability))
        if row is None:
            row = UserPermissionRecord(user_id=user_id, capability=body.capability)
            session.add(row)
        row.allowed, row.updated_by_id, row.updated_at = body.allowed, actor.user_id, datetime.now(UTC)
        what = f"{label}: {'given to' if body.allowed else 'taken from'} {user.name}"
    await access_log.record(session, actor_id=actor.user_id, action="personal_permission", summary=what, target_type="user", target_id=user_id,
                            detail={"capability": body.capability, "allowed": body.allowed})  # fmt: skip
    await session.commit()
    return await view(session, actor)


async def log(session: AsyncSession, actor: Actor, action: str | None, limit: int) -> AccessLog:
    if not actor.can("view_audit_log"):
        raise Forbidden("Reading the audit log needs the \"Read the audit log\" permission.")
    query = select(AccessEventRecord).order_by(AccessEventRecord.occurred_at.desc()).limit(limit)
    if action:
        query = query.where(AccessEventRecord.action == action)
    rows = (await session.scalars(query)).all()
    ids = {i for r in rows for i in (r.actor_id, r.impersonated_by) if i}
    names = {u.id: u.name or u.email for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}

    def ref(user_id: uuid.UUID | None) -> PersonRef | None:
        return PersonRef(id=user_id, name=names.get(user_id, "Former teammate")) if user_id else None

    items = [AccessEvent(id=r.id, occurred_at=r.occurred_at, action=r.action, action_label=ACTIONS.get(r.action, r.action), actor=ref(r.actor_id),
                         impersonated_by=ref(r.impersonated_by), summary=r.summary, target_type=r.target_type, target_id=r.target_id,
                         detail=r.detail or {}) for r in rows]  # fmt: skip
    return AccessLog(items=items, actions=ACTIONS)
