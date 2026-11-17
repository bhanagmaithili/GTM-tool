"""Client permissions: a change that WIDENS what we may use waits for approval steps (X-6 f, D37-4). Nothing here sends anything.

Which changes wait: granting a permission (new, or again after it was withdrawn or ran out), a different scope, sign-off or person who agreed on one that is granted, and a later end date. Narrowing never waits:
withdrawing, declining, going back to "requested" and an earlier end date all apply at once, and clear any change that was waiting. Until a waiting change is approved the permission's own fields stay as they
were, so every reader (the sign-off check, what the Brief agent is sent) keeps using only what is in force today. The steps are the "permission_change" kind in the same Approval settings the content kinds use,
each a person or a role; a kind with no steps behaves as before (the change applies at once). The proposer is never the approver (an admin may be).
"""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import permissions as base
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive

KIND = "permission_change"
GATED = ("status", "granted_by_name", "granted_by_title", "scope", "granted_on", "expires_on", "evidence_url")  # the fields that define what is granted
DATES = ("granted_on", "expires_on")


def needs_approval(old: dict, new: dict, old_effective: str, now: date) -> bool:
    """True when the new values would let us use more than the old ones do today."""
    if new["status"] != "granted":
        return False
    if old_effective != "granted":
        return True
    if any(old[f] != new[f] for f in ("scope", "evidence_url", "granted_by_name", "granted_by_title")):
        return True
    return old["expires_on"] is not None and (new["expires_on"] is None or new["expires_on"] > old["expires_on"])


def proposal(old: dict, new: dict) -> dict:
    """The gated fields that differ, ready to store (dates as text)."""
    return {f: (new[f].isoformat() if f in DATES and new[f] is not None else new[f]) for f in GATED if old[f] != new[f]}


def overlay(permission: Permission) -> dict:
    """The record as it would stand once the waiting change is approved."""
    values = {f: getattr(permission, f) for f in base.FIELDS}
    for f, v in (permission.pending or {}).items():
        values[f] = date.fromisoformat(v) if f in DATES and v else v
    return values


def waiting_summary(permission: Permission) -> str | None:
    if not permission.pending:
        return None
    return base.describe({f: getattr(permission, f) for f in base.FIELDS}, overlay(permission))


def step_text(permission: Permission) -> str | None:
    if not permission.pending or not permission.chain:
        return None
    return f"Step {permission.chain_step + 1} of {len(permission.chain)}: {permission.chain[permission.chain_step]['label']}"


def _missing(role: str) -> str:
    from gtm.modules.content import roles

    if role == "account_owner":
        return "This step goes to the account owner, but this customer account has none yet. Ask an admin to set an owner or make that step optional."
    return f"This step needs {roles.WORDS.get(role, role)}, and nobody is named for that role yet. Ask an admin to set it in Approval settings."


async def start(session: AsyncSession, actor: Actor, permission: Permission, change: dict) -> bool:
    """Put the change in the queue when the kind has steps: True. No steps (or none that apply): False, and the caller applies it at once."""
    from gtm.modules.content import chains, roles  # here, not at the top: content's links import the advocacy permissions

    if permission.pending:
        raise Conflict("A change is already waiting for approval. Approve it or cancel it first.")
    steps = (await chains.stored(session)).get(KIND) or []
    held, chain = await chains.holders(session), []
    for s in steps:
        who = uuid.UUID(s["approver_id"]) if s.get("approver_id") else await roles.resolve(session, s["role"], account_id=permission.account_id, author_id=actor.user_id, holders=held)
        if who is None:
            if s.get("optional"):
                continue
            raise Unprocessable(_missing(s["role"]))
        chain.append({"label": s["label"], "approver_id": str(who), "role": s.get("role")})
    if not chain:
        return False
    permission.pending, permission.chain, permission.chain_step = change, chain, 0
    permission.approver_id, permission.pending_by_id, permission.pending_at = uuid.UUID(chain[0]["approver_id"]), actor.user_id, utc_now_naive()
    base.log(session, permission, actor, "change_requested", base.describe({f: getattr(permission, f) for f in base.FIELDS}, overlay(permission)))
    return True


def clear(permission: Permission) -> None:
    permission.pending = permission.chain = permission.approver_id = permission.pending_by_id = permission.pending_at = None
    permission.chain_step = 0


def _need_waiting(permission: Permission) -> None:
    if not permission.pending:
        raise Conflict("No change is waiting for approval.")


async def approve(session: AsyncSession, actor: Actor, permission: Permission) -> str:
    """Approve the current step. Returns 'moved' (next person's turn) or 'applied' (it was the last step: the change is now in force)."""
    _need_waiting(permission)
    if not actor.is_admin and actor.user_id != permission.approver_id:
        raise Forbidden("This step is for someone else.")
    if actor.user_id == permission.pending_by_id and not actor.is_admin:
        raise Forbidden("You proposed this change, so someone else approves it.")
    chain = permission.chain or []
    if chain and permission.chain_step < len(chain) - 1:
        base.log(session, permission, actor, "step_approved", chain[permission.chain_step]["label"])
        permission.chain_step += 1
        permission.approver_id = uuid.UUID(chain[permission.chain_step]["approver_id"])
        return "moved"
    old, new = {f: getattr(permission, f) for f in base.FIELDS}, base.checked(overlay(permission))  # checked again: the sign-off and dates must still hold
    for f, v in new.items():
        setattr(permission, f, v)
    clear(permission)
    base.log(session, permission, actor, "changed", f"Approved. {base.describe(old, new) or 'No difference.'}")
    return "applied"


def cancel(session: AsyncSession, actor: Actor, permission: Permission, reason: str | None) -> None:
    """Drop the waiting change: its proposer, the person whose step it is, or an admin. The permission is untouched."""
    _need_waiting(permission)
    if not actor.is_admin and actor.user_id not in (permission.pending_by_id, permission.approver_id):
        raise Forbidden("Only who proposed this change, the person whose step it is, or an admin can cancel it.")
    clear(permission)
    base.log(session, permission, actor, "change_cancelled", base.tidy(reason))
