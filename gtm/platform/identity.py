"""Users as gtm sees them, and what each person may do: their role's permissions, plus any granted to them personally.

The one list of permissions is ``PERMISSIONS``; the legacy app reads it through ``capabilities_for`` too, so both apps
always agree. Admins can do everything. Record access inside the team stays open by owner decision (anyone edits or
deletes meetings, deletes prospects and completes a teammate's sequence tasks; deals are workspace-wide), so none of
these gate a record; they gate workspace-level powers.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, func, select
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

ROLES = ("ceo", "superadmin", "admin", "sales_head", "ae", "sdr", "marketing_head", "marketing", "agency", "finance")
# The workspace's owners: the CEO and the developers who build the CRM. They hold every power, wipes and view-as included.
OWNER_ROLES = frozenset({"ceo", "superadmin"})
# Admin-level: every setting and permission. The sales head runs the team, so he's admin-level too (owner, 2026-10-29).
ADMIN_ROLES = frozenset({"admin", "sales_head", *OWNER_ROLES})
# Rights kept for the leaders: other admins don't get them (owner, 2026-11-14: the weekly sales review is for Rakesh and John only).
LEADERS_ONLY: dict[str, frozenset[str]] = {"view_sales_review": frozenset({*OWNER_ROLES, "sales_head"})}
MARKETING_ROLES = frozenset({"marketing", "marketing_head"})
# Who sees the whole team's work (the leaders' home, their Zippy): admins and the marketing head.
LEADER_ROLES = frozenset({*ADMIN_ROLES, "marketing_head"})
TEAM_ROLES = ("ae", "sdr", "marketing", "marketing_head")
# The agency is an owner label for prospects an outside partner works; its members never sign in (owner, 2026-10-28).
EDITABLE_ROLES = TEAM_ROLES
# Finance (event approvals only, phase 2): signs in, but gtm.platform.auth lets it call only the approval pages' routes. It has its
# own defaults (just the event finance view) and is not in EDITABLE_ROLES, so Settings can't widen it; it is not a TEAM_ROLES member
# either, so nothing (lead routing, rosters) treats it as selling staff. Named in no code path as a person.
FINANCE_ROLE = "finance"


@dataclass(frozen=True)
class Permission:
    key: str
    label: str
    does: str
    group: str
    # Which non-admin roles have it until Settings says otherwise.
    roles: tuple[str, ...] = field(default=())


PERMISSIONS: tuple[Permission, ...] = (
    Permission("export_data", "Export lists", "Download accounts, prospects and the pipeline as CSV. Every export is logged.", "Data",
               ("ae", "sdr", "marketing", "marketing_head")),
    Permission("prospect_migration", "Import prospects", "Upload a spreadsheet or CSV of prospects and map its columns.", "Data", ("ae", "sdr")),
    Permission("run_pre_meeting_intel", "Run meeting prep", "Generate a meeting's research, pre-brief and demo strategy on demand.", "Selling", ("ae",)),
    Permission("approve_leads", "Approve inbound leads", "Accept or reject leads in the lead inbox.", "Selling", ("marketing_head",)),
    Permission("manage_sequences", "Set sending rules", "Each mailbox's daily email limit, sending hours and holidays, and turning a mailbox "
               "back on after bounces.", "Selling"),
    Permission("manage_users", "Manage teammates", "Add teammates, change their role and deactivate them. Only admins make admins.", "Team"),
    Permission("view_team_scorecards", "See everyone's scorecard", "Read every person's sales-plan points and attainment, and get alerts that quote them.",
               "Team", ("marketing_head",)),
    Permission("view_sales_review", "See the weekly sales review", "Open the Weekly Sales Review: every rep's week, the deals most likely to close and how fast the pipeline moves. "
               "Only the CEO and the Head of Sales have it.", "Team"),
    Permission("manage_plan", "Run the sales plan", "Change the plan's numbers and who it covers, mark any first meeting, set the CEO's part in a deal.",
               "Team"),
    Permission("manage_alerts", "Set alert rules", "Turn alert rules on and choose who hears and who it goes to next.", "Team"),
    Permission("manage_routing", "Set lead routing", "Choose who leads go to, working hours and the pickup rule.", "Team"),
    Permission("view_team_mailboxes", "See team mailboxes", "See who has connected a mailbox, and keep the never-log list for everyone.", "Team"),
    Permission("manage_knowledge", "Keep team knowledge", "Add and change the documents Zippy works from.", "Team", ("marketing_head",)),
    Permission("manage_reports", "Manage pod reports", "Preview, send and schedule the US and India pod call reports.", "Team"),
    Permission("review_sales_sourcing", "Review sales sourcing", "See Sales Account Sourcing, run its research and review its queues.", "Sourcing"),
    Permission("review_partner_sourcing", "Review partner sourcing", "See Partnership Account Sourcing, run its research and review its queue.", "Sourcing"),
    Permission("review_partner_faq", "Review Partnerships FAQ suggestions", "See and accept, merge or dismiss the FAQ suggestions found in Partnerships calls and replies, on Settings → FAQs. "
               "Admins have it. Sales suggestions stay with Review sales sourcing.", "Partnerships"),
    Permission("manage_sourcing", "Set up sourcing", "Change Studio webhooks and agent IDs, research schedules and targets, and how long accounts stay excluded.", "Sourcing"),
    Permission("manage_events", "Create and edit events", "Add events, move them through their stages, ask for approvals, attach documents and work the checklist. Setting up the approval order and switches stays with Set up sourcing.",
               "Marketing", ("marketing", "marketing_head")),
    Permission("manage_event_logistics", "Run event logistics", "Add and change an event's travellers, booth checklist, goodies inventory, shipments, promotion and on-site tests. Everyone can read them.", "Events",
               ("marketing", "marketing_head")),
    Permission("manage_event_accounts", "Run event account lists", "Import an account list onto an event, set who owns each company, start a sequence for a whole group and run the booth schedule. Reps keep viewing, nominating a pass and starting sequences for their own accounts.", "Events",
               ("marketing", "marketing_head")),
    Permission("approve_event_accounts", "Approve an event's accounts", "Decide which imported accounts join an event's list: approve and add, or ignore with a reason.", "Events", ()),
    Permission("make_event_accounts", "Send an event's new companies to review", "On an event's Accounts tab, send the companies no account matches to the sourcing review queue, tagged with the event. A reviewer gives the final approval; nothing becomes an account or gets an owner until then.", "Events", ()),
    Permission("view_event_finance", "See event finance approvals", "Read every event's approval requests and its summary on the Approvals page. Deciding stays with the people named in the approval order.",
               "Events", (FINANCE_ROLE,)),
    Permission("view_audit_log", "Read the audit log", "See who viewed as whom, changed permissions, exported, wiped or deleted in bulk.", "Admin"),
    Permission("work_event_leads", "Capture and debrief event leads", "Use the booth phone screen, the expected-guests list and the end-of-day debrief for event leads.", "Marketing",
               ("ae", "sdr", "marketing", "marketing_head")),
    Permission("partner_workspace", "Work in Partnerships", "See the Partnerships workspace: partner sourcing, accounts, prospects, pipeline, My day "
               "and analytics, and send accounts and leads there. Admins have it.", "Partnerships"),
    Permission("marketing_workspace", "Work in Marketing", "See the Marketing workspace: its dashboard, My day, tasks and programs, and read Sales and "
               "Partnerships accounts, prospects and pipelines without changing them. Admins have it.", "Marketing",
               ("marketing", "marketing_head")),
    Permission("marketing_admin", "Run the marketing plan", "Open the Control panel in Marketing: the plan's motions, channels and action items, the verdicts and the audits. The CEO has it by role; "
               "everyone else, admins included, only by a personal grant by name (Control panel access, below).", "Marketing", ()),
    Permission("tier1_approve", "Approve Tier 1 changes", "Approve or decline the suggested keep, replace and add changes to the Tier 1 hunt list. The CEO has it by role; "
               "everyone else, admins included, only by a personal grant by name (Tier 1 approvers, below). Until forty accounts are Tier 1, only the owner approves.", "Marketing", ()),
)
CAPABILITIES = tuple(p.key for p in PERMISSIONS)
NAMED_ONLY = frozenset({"marketing_admin", "tier1_approve"})  # the CEO has these by role; everyone else only by a grant by name
BY_KEY = {p.key: p for p in PERMISSIONS}
CAPABILITY_DEFAULTS: dict[str, dict[str, bool]] = {role: {p.key: role in p.roles for p in PERMISSIONS} for role in (*EDITABLE_ROLES, FINANCE_ROLE)}
# The old all-in-one "manage the team" power, split on 2026-10-27; a role that still only has it gets every part.
LEGACY_MANAGE_TEAM = ("manage_users", "view_team_scorecards", "manage_plan", "manage_alerts", "manage_routing", "view_team_mailboxes", "manage_knowledge")


class UserRecord(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String)
    is_active: Mapped[bool]
    # Off: skipped by every new-account suggestion (sourcing/owner_suggestions.py, accounts/suggest.py); what they own stays theirs.
    takes_new_accounts: Mapped[bool] = mapped_column(Boolean, server_default="true")
    # Their LinkedIn account in HeyReach. Without one, their LinkedIn steps are done by hand (spec 31.12).
    heyreach_sender_id: Mapped[str | None] = mapped_column(String(64))
    avatar_url: Mapped[str | None] = mapped_column(String)
    # The zone their nightly batch of drafts and their daily sending room follow (IANA name). Unset: the workspace's zone (R3).
    work_timezone: Mapped[str | None] = mapped_column(String(64))
    # A marketing member's functions, a list (events, content, seo_aeo, demand_gen, abm): routes the event checklist's tasks (owner_function).
    function: Mapped[list[str]] = mapped_column(JSONB, server_default="[]", default=list)


class WorkspaceSettingsRecord(Base):
    __tablename__ = "workspace_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    role_permissions: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class UserPermissionRecord(Base):
    """A permission given to, or taken from, one person on top of their role."""

    __tablename__ = "user_permissions"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    capability: Mapped[str] = mapped_column(String(40), primary_key=True)
    allowed: Mapped[bool] = mapped_column(Boolean)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def resolve_role(role: str, configured: Any) -> frozenset[str]:
    """A role's permissions: the defaults, with whatever Settings changed (the stored role permissions)."""
    if role in ADMIN_ROLES:
        return frozenset(CAPABILITIES)
    return frozenset(c for c in _resolve_role(role, configured) if c not in NAMED_ONLY)  # a named-only permission is never a role's: only a personal grant gives it


def _resolve_role(role: str, configured: Any) -> frozenset[str]:
    defaults = CAPABILITY_DEFAULTS.get(role)
    if defaults is None:
        # Unknown or blank roles get nothing, as in the legacy app.
        return frozenset()
    stored = configured.get(role) if isinstance(configured, dict) else None
    stored = stored if isinstance(stored, dict) else {}
    granted = {key for key, default in defaults.items() if bool(stored.get(key, default))}
    if stored.get("manage_team") and not any(key in stored for key in LEGACY_MANAGE_TEAM):
        granted |= set(LEGACY_MANAGE_TEAM)
    return frozenset(granted)


async def role_permissions(session: AsyncSession) -> dict[str, Any]:
    configured = await session.scalar(select(WorkspaceSettingsRecord.role_permissions).where(WorkspaceSettingsRecord.id == 1))
    return configured if isinstance(configured, dict) else {}


async def personal(session: AsyncSession, user_id: uuid.UUID) -> dict[str, bool]:
    rows = (await session.execute(select(UserPermissionRecord.capability, UserPermissionRecord.allowed).where(UserPermissionRecord.user_id == user_id))).all()
    return {cap: allowed for cap, allowed in rows if cap in BY_KEY}


def resolve_person(role: str, configured: Any, grants: dict[str, bool]) -> frozenset[str]:
    """Everything for admins; otherwise the role's permissions, then what's given to (true) or taken from (false) the person."""
    if role in ADMIN_ROLES:
        return frozenset(CAPABILITIES)
    granted = set(resolve_role(role, configured))
    for cap, allowed in grants.items():
        (granted.add if allowed else granted.discard)(cap)
    return frozenset(granted)


async def capabilities_for(session: AsyncSession, role: str, user_id: uuid.UUID | None = None) -> frozenset[str]:
    """What someone may do (see ``resolve_person``)."""
    if role in ADMIN_ROLES:
        # The marketing plan is for the CEO and whoever is named (owner, 2026-11-16), so every role but the CEO lacks it until granted by name.
        if role == "ceo":
            return frozenset(CAPABILITIES)
        mine = (await personal(session, user_id)) if user_id is not None else {}  # an admin has these only if granted by name
        return frozenset(c for c in CAPABILITIES if c not in NAMED_ONLY or mine.get(c) is True)
    return resolve_person(role, await role_permissions(session), await personal(session, user_id) if user_id is not None else {})
