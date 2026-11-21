"""Workflows (Phase 1, T1): the Channels page and a channel's setup, read and written through the records the Control panel already holds.

No second copy: the owner and approver stay on the channel, the output goal reuses its Target output, and the status is the channel's one stored state read in four words (Active, Paused, Draft, Parked; Paused is a
parked channel flagged in its setup, which stops new slots and nothing else). The rest of the setup is a typed JSON on the channel. Category, channel type and the motions it feeds are worked out from
channel_types, never stored. Nothing here posts, sends, schedules or starts a run.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import agent_defaults, channel_ready, channel_template, channel_types, edit, setup_defaults, setup_spec, target, trail
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord, TrailRecord
from gtm.modules.marketing_plan.vocabulary import group_of
from gtm.modules.marketing_plan.workflows_schemas import (
    WorkflowChannelDetail, WorkflowChannelList, WorkflowIdentity, WorkflowChannelRow, WorkflowField, WorkflowOption, WorkflowSection, WorkflowStep, WorkflowTypeInfo,
)
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

STATUS_OPTIONS = [WorkflowOption(value=v, label=label) for v, label in setup_spec.STATUSES]
MOTION_FEEDS = {"be-found": "Be found", "be-there": "Be there", "abm": "ABM", "advocacy": "Advocacy", "events": "Be there"}  # the Events motion feeds Be there (spec 3.1)
PHASE_NOTE = "Phase 2/3: this type's module is not built yet, so its setup is shown here read-only."
STEPS_NOTE = "This is the template for the channel's steps. Changes apply to new work; work already in progress keeps its own steps."


def status_of(channel: ChannelRecord) -> tuple[str, str | None]:
    """The channel's state in the spec's four words. Running = Active, planned = Draft, stopped = Parked, or Paused when the setup says it was a pause."""
    group = group_of(channel.state)
    if group == "parked":
        return ("paused" if (channel.setup or {}).get("paused") else "parked"), channel.state_reason
    return ("draft" if group == "planned" else "active"), channel.state_reason


def _person(users: dict[uuid.UUID, UserRecord], user_id: uuid.UUID | None) -> PersonRef | None:
    u = users.get(user_id) if user_id else None
    return PersonRef(id=u.id, name=u.name) if u else None


def _type_of(channel: ChannelRecord) -> tuple[channel_types.Entry | None, channel_types.ChannelType | None]:
    entry = channel_types.entry_of(channel.name)
    return entry, (channel_types.BY_KEY[entry.type] if entry else None)


def _sections(setup: dict[str, Any]) -> dict[str, Any]:
    return setup.get("sections") or {}


def _has_approver(channel: ChannelRecord) -> bool:
    return bool(channel.approver_user_id or channel.approver_role or (_sections(channel.setup or {}).get("People") or {}).get("approvers"))


def missing_of(channel: ChannelRecord) -> list[str]:
    _, ctype = _type_of(channel)
    if ctype is None or not ctype.editable:
        return []
    sections = dict(_sections(channel.setup or {}))
    out = dict(sections.get("Output goal and schedule") or {})
    if channel.target_count and channel.target_per:  # the output goal lives on the channel's Target output
        out.setdefault("units", str(channel.target_count))
        out.setdefault("period", channel.target_per)
    if channel.target_per == "once":
        out.setdefault("units", "1")
    sections["Output goal and schedule"] = out
    sections = setup_defaults.fill(channel.name, ctype.sections, sections)  # a default the page shows as picked counts as filled in
    return setup_spec.missing_required(ctype.sections, sections, bool(channel.owner_user_id or channel.owner_role), _has_approver(channel), ctype.key)


def identity_of(channel: ChannelRecord, motion: MotionRecord) -> WorkflowIdentity:
    """Category and motions in effect for a channel: the stored override (setup["identity"]) over the registry's default."""
    entry, _ = _type_of(channel)
    stored = (channel.setup or {}).get("identity") or {}
    default_motions = [entry.motion] if entry else ([MOTION_FEEDS[motion.key]] if motion.key in MOTION_FEEDS else [])
    default_category = entry.category if entry else None
    category = stored.get("category") or default_category
    motions = [m for m in channel_types.FEEDS if m in (stored.get("motions") or [])] or default_motions
    return WorkflowIdentity(category=category, category_default=default_category, category_options=list(channel_types.CATEGORIES), motions=motions, motions_default=default_motions, motion_options=list(channel_types.FEEDS),
                            overridden=bool(stored.get("category") or stored.get("motions")))


def recommended_of(channel: ChannelRecord) -> list[str]:
    """The required setup fields not filled in yet that neither the Approve setup button nor the slot gate ask for (those are template_gaps): "Section: Field". Recommended before the first piece publishes;
    it never greys Approve setup. The owner, approver and output goal belong to the gate's own list, so they are left out here."""
    from gtm.modules.marketing_plan import channel_ready  # noqa: PLC0415 - channel_ready imports this module

    needed = channel_ready.all_gaps(channel)
    return [m for m in missing_of(channel)
            if m not in ("People: Owner or author", "People: Approver") and m not in needed and not ("output goal" in needed and m.startswith(("Output goal and schedule: Units", "Output goal and schedule: Period")))]


def _row(channel: ChannelRecord, motion: MotionRecord, users: dict[uuid.UUID, UserRecord]) -> WorkflowChannelRow:
    entry, ctype = _type_of(channel)
    status, reason = status_of(channel)
    labels = dict(setup_spec.STATUSES)
    identity = identity_of(channel, motion)
    gaps = channel_ready.all_gaps(channel)  # the template rule plus the page's own "Still to fill in" (one list: the Approve setup button reads it)
    feeds = identity.motions
    return WorkflowChannelRow(
        id=channel.id, name=channel.name, display_name=entry.name if entry else channel.name, category=identity.category, type_key=ctype.key if ctype else None, type_label=ctype.label if ctype else None, motion_key=motion.key,
        motion_name=motion.name, feeds=feeds, status=status, status_label=labels[status], status_reason=reason, owner=_person(users, channel.owner_user_id), approver=_person(users, channel.approver_user_id),
        new_flow=bool(channel.new_flow), editable=bool(ctype and ctype.editable), setup_started=bool(_sections(channel.setup or {}) or (channel.setup or {}).get("steps")), missing=len(missing_of(channel)), template_ready=not gaps and bool(ctype and ctype.editable), template_gaps=gaps,
        target_label=target.label(channel.target_count, channel.target_per), fit=entry.fit if entry else None)


async def _users(session: AsyncSession, channels: list[ChannelRecord]) -> dict[uuid.UUID, UserRecord]:
    ids = {i for c in channels for i in (c.owner_user_id, c.approver_user_id) if i}
    return {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}


async def list_channels(session: AsyncSession) -> WorkflowChannelList:
    rows = (await session.execute(select(ChannelRecord, MotionRecord).join(MotionRecord, MotionRecord.id == ChannelRecord.motion_id).order_by(MotionRecord.sort_order, ChannelRecord.sort_order, ChannelRecord.name))).all()
    users = await _users(session, [c for c, _ in rows])
    return WorkflowChannelList(channels=[_row(c, m, users) for c, m in rows], categories=list(channel_types.CATEGORIES), statuses=STATUS_OPTIONS)


def types() -> list[WorkflowTypeInfo]:
    count: dict[str, int] = {}
    for e in channel_types.REGISTRY:
        count[e.type] = count.get(e.type, 0) + 1
    return [WorkflowTypeInfo(key=t.key, label=t.label, unit=t.unit, sections=list(t.sections), steps=list(t.steps), editable=t.editable, channels=count.get(t.key, 0)) for t in channel_types.TYPES]


def _field(f: setup_spec.Field, section: str = "", defaults: dict[str, Any] | None = None) -> WorkflowField:
    return WorkflowField(key=f.key, label=f.label, kind=f.kind, options=[WorkflowOption(value=v, label=label, disabled=v in f.disabled) for v, label in f.options], default=(defaults or {}).get(f.key, f.default if f.implied else None), required=f.required, note=f.note,
                         when=f.when, when_in=list(f.when_in), inactive=(section, f.key) in setup_spec.INACTIVE)


def _values(channel: ChannelRecord, name: str) -> dict[str, Any]:
    saved = dict(_sections(channel.setup or {}).get(name) or {})
    if name == "Output goal and schedule":  # the output goal is the channel's Target output
        if channel.target_count and channel.target_per not in (None, "once"):
            saved["units"], saved["period"] = str(channel.target_count), channel.target_per
    if name == "People":
        saved["approvers"] = saved.get("approvers") or ([str(channel.approver_user_id)] if channel.approver_user_id else [])
        if channel.owner_user_id:
            saved["owner"] = str(channel.owner_user_id)
    return saved


async def detail(session: AsyncSession, channel_id: uuid.UUID) -> WorkflowChannelDetail:
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    motion = await session.get(MotionRecord, channel.motion_id)
    users = await _users(session, [channel])
    row = _row(channel, motion, users)
    _, ctype = _type_of(channel)
    sections = [WorkflowSection(name=n, fields=[_field(f, n, setup_defaults.for_section(channel.name, n)) for f in setup_spec.fields_for(n, ctype.key if ctype else None)], values=_values(channel, n) if n in setup_spec.SECTIONS else {}, editable=bool(ctype and ctype.editable), note=None if ctype and ctype.editable else PHASE_NOTE)
                for n in (ctype.sections if ctype else ())]
    raghav = await default_approver(session)
    for section in sections:
        if section.name == "Destination and publishing" and raghav is not None and "tell_posted" not in section.values and section.editable:
            section.values = {**section.values, "tell_posted": [str(raghav)]}  # the spec's default for Tell when posted (shown; stored when the section is saved)
    own = (channel.setup or {}).get("steps")
    default = [{"name": s, "on": True} for s in (ctype.steps if ctype else ())]
    people = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)).order_by(UserRecord.name))).all()
    return WorkflowChannelDetail(channel=row, type=WorkflowTypeInfo(**types_by_key()[ctype.key].model_dump()) if ctype else None, sections=sections, steps=[WorkflowStep(**s) for s in (own if own is not None else default)],
                                 steps_are_default=own is None, steps_note=STEPS_NOTE, missing_required=missing_of(channel), people=[PersonRef(id=p.id, name=p.name) for p in people], statuses=STATUS_OPTIONS, identity=identity_of(channel, motion), **await _last_changed(session, channel), **await _slot_facts(session, channel), recommended_gaps=recommended_of(channel))


async def _slot_facts(session: AsyncSession, channel: ChannelRecord) -> dict[str, Any]:
    """Read only, for the Summary: the next slot not yet published and the newest run that needs attention, both worked out from the channel's runs.
    A run belongs to the channel by its own channel_key (slots of the new flow; read defensively until that column exists) or by its sequence's channel name."""
    from gtm.modules.content.models import ContentPieceRecord as Piece
    from gtm.modules.content_sequences.models import ContentRunRecord as Run, ContentSequenceRecord as Seq
    from gtm.modules.marketing_plan import program_match
    from gtm.platform.types import utc_now_naive

    key = program_match.channel_key(channel.name, loose=True)
    own_key = getattr(Run, "channel_key", None)
    rows = (await session.execute(select(Run, Seq.channel, Piece.status).outerjoin(Seq, Seq.id == Run.sequence_id).outerjoin(Piece, Piece.id == Run.piece_id)
                                  .where((Run.slot_state.is_not(None)) | (Run.agent_state == "needs_attention")))).all()
    mine = [(run, status) for run, seq_channel, status in rows if (program_match.channel_key(seq_channel, loose=True) if run.sequence_id else (getattr(run, "channel_key", None) if own_key is not None else None)) == key]
    today = utc_now_naive().date()
    upcoming = [r.publish_on for r, status in mine if r.slot_state is not None and r.publish_on and r.publish_on >= today and status != "posted"]
    problems = sorted((r for r, _ in mine if r.agent_state == "needs_attention" and r.agent_message), key=lambda r: r.created_at, reverse=True)
    return {"next_slot_on": min(upcoming) if upcoming else None, "last_problem": problems[0].agent_message if problems else None}


async def _last_changed(session: AsyncSession, channel: ChannelRecord) -> dict[str, Any]:
    """The newest recorded change to this channel: who and when (a data load has no person)."""
    row = (await session.execute(select(TrailRecord.at, TrailRecord.by_user_id).where(TrailRecord.record_kind == "channel", TrailRecord.record_id == channel.id).order_by(TrailRecord.at.desc()).limit(1))).first()
    if row is None:
        return {"last_changed_by": None, "last_changed_at": None}
    user = await session.get(UserRecord, row.by_user_id) if row.by_user_id else None
    return {"last_changed_by": PersonRef(id=user.id, name=user.name) if user else None, "last_changed_at": row.at}


def types_by_key() -> dict[str, WorkflowTypeInfo]:
    return {t.key: t for t in types()}


async def save_setup(session: AsyncSession, actor_id: uuid.UUID, channel_id: uuid.UUID, body: Any) -> None:
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    motion = await session.get(MotionRecord, channel.motion_id)
    _, ctype = _type_of(channel)
    if ctype is None or not ctype.editable:
        raise Unprocessable("Phase 2/3: the setup of this kind of channel is built with its module. It is shown here read-only for now.")
    setup = dict(channel.setup or {})
    sections = {k: dict(v) for k, v in _sections(setup).items()}
    diffs: dict[str, tuple[Any, Any]] = {}
    for name, sent in (body.sections or {}).items():
        if name not in ctype.sections or name not in setup_spec.SECTIONS:
            raise Unprocessable(f"{name}: this kind of channel has no such section.")
        sections[name] = setup_spec.check_section(name, sent, sections.get(name))
    # The output goal is the channel's Target output: units and period move together.
    out = sections.get("Output goal and schedule") or {}
    if "Output goal and schedule" in (body.sections or {}) and {"units", "period"} & set(body.sections["Output goal and schedule"]):
        units, period = out.get("units"), out.get("period")
        if period == "once":
            units = "1"  # a one-off goal has no number: one slot
        if units and period:
            before = (channel.target_count, channel.target_per)
            await target.set_target(session, motion, channel, actor_id, int(units), period)
            diffs["output goal"] = (target.label(*before), target.label(channel.target_count, channel.target_per))
    people = sections.get("People") or {}
    if body.owner_user_id is not None:
        await edit.require_users(session, body.owner_user_id)
        diffs["owner"] = (channel.owner_user_id, body.owner_user_id)
        channel.owner_user_id, channel.owner_role = body.owner_user_id, None
    if "approvers" in people:
        ids = [uuid.UUID(i) for i in people["approvers"]]
        await edit.require_users(session, *ids, *(uuid.UUID(people[k]) for k in ("researcher", "backup", "escalate_to") if people.get(k)))
        if ids and channel.approver_user_id != ids[0]:
            diffs["approver"] = (channel.approver_user_id, ids[0])
            channel.approver_user_id, channel.approver_role = ids[0], None
    elif any(people.get(k) for k in ("researcher", "backup", "escalate_to")):
        await edit.require_users(session, *(uuid.UUID(people[k]) for k in ("researcher", "backup", "escalate_to") if people.get(k)))
    if body.identity is not None:
        before = identity_of(channel, motion)
        stored = dict(setup.get("identity") or {})
        if body.identity.category is not None:
            if body.identity.category and body.identity.category not in channel_types.CATEGORIES:
                raise Unprocessable("Category: pick one of the seven categories.")
            stored["category"] = body.identity.category or None
        if body.identity.motions is not None:
            bad = [m for m in body.identity.motions if m not in channel_types.FEEDS]
            if bad:
                raise Unprocessable("Motions: tick only Be found, Be there, ABM or Advocacy.")
            stored["motions"] = [m for m in channel_types.FEEDS if m in body.identity.motions] or None
        setup["identity"] = {k: v for k, v in stored.items() if v}
        channel.setup = {**setup}
        after = identity_of(channel, motion)
        diffs["category"] = (before.category, after.category)
        diffs["motions"] = (", ".join(before.motions), ", ".join(after.motions))
    if body.steps is not None:
        setup["steps"] = setup_spec.check_steps(body.steps)
        diffs["steps"] = ("template", f"{len(setup['steps'])} steps")
    sections = setup_spec.apply_defaults(ctype.sections, sections, ctype.key)  # what the page shows as picked is what Save stores
    sections = setup_defaults.fill(channel.name, ctype.sections, sections)  # Voice, piece type and destination for this channel, never over a saved value
    out_goal = sections.get("Output goal and schedule") or {}
    if ctype.key == setup_spec.PROJECT_TYPE and out_goal.get("period") == "once" and channel.target_per != "once":
        before = (channel.target_count, channel.target_per)
        await target.set_target(session, motion, channel, actor_id, 1, "once")  # the preselected one-off goal is the channel's output goal
        diffs["output goal"] = (target.label(*before), target.label(channel.target_count, channel.target_per))
    setup["sections"] = sections
    channel.setup = setup
    if body.status is not None:
        await _set_status(session, motion, channel, actor_id, body.status, body.status_reason)
    if diffs:
        trail.changes(session, by=actor_id, motion_id=motion.id, kind="channel", record_id=channel.id, action="edit", diffs=diffs)
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Changed the setup of {channel.name}: {', '.join(diffs)}.")
    await session.flush()


async def _set_status(session: AsyncSession, motion: MotionRecord, channel: ChannelRecord, actor_id: uuid.UUID, status: str, reason: str | None) -> None:
    if status not in dict(setup_spec.STATUSES):
        raise Unprocessable("Status: pick Active, Paused, Draft or Parked.")
    setup = dict(channel.setup or {})
    if status == "active":
        gaps = missing_of(channel)
        if gaps:
            raise Unprocessable("A channel cannot be made Active yet. Still to fill in: " + "; ".join(gaps) + ".")
        state = channel.state if group_of(channel.state) == "running" else "on_track"
        setup.pop("paused", None)
    elif status == "draft":
        state = "not_started"
        setup.pop("paused", None)
    elif status == "paused":
        state, reason = "parked", "Paused: no new slots until it is switched back on."
        setup["paused"] = True
    else:
        if not (reason or "").strip():
            raise Unprocessable("Say why: a parked channel needs a reason.")
        state = "parked"
        setup.pop("paused", None)
    channel.setup = setup
    await edit.set_channel_state(session, motion, channel, actor_id, state, reason)


async def set_new_flow(session: AsyncSession, actor_id: uuid.UUID, channel_id: uuid.UUID, on: bool) -> None:
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    _, ctype = _type_of(channel)
    if on and (ctype is None or not ctype.editable):
        raise Unprocessable("Phase 2/3: the new flow is for the piece-based channels first.")
    if bool(channel.new_flow) != on:
        motion = await session.get(MotionRecord, channel.motion_id)
        channel.new_flow = on
        trail.changes(session, by=actor_id, motion_id=motion.id, kind="channel", record_id=channel.id, action="edit", diffs={"new flow": ("off" if not on else "on", "on" if on else "off")})
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Switched the new flow {'on' if on else 'off'} for {channel.name}. Nothing else changed: the old screens work as before.")
    await session.flush()


async def default_approver(session: AsyncSession) -> uuid.UUID | None:
    """Raghav, the Content approver by the spec: the one active user whose name starts with Raghav (None when there is none or more than one, so nobody is guessed)."""
    found = (await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(True), UserRecord.name.ilike("Raghav%")))).all()
    return found[0] if len(found) == 1 else None


def _template_view(channel: ChannelRecord, names: dict[uuid.UUID, str] | None = None, approver: uuid.UUID | None = None) -> channel_template.ChannelTemplateView:
    entry, ctype = _type_of(channel)
    defaults = channel_template.defaults_for(ctype.key if ctype else None)
    if approver is not None and ctype is not None and ctype.editable:
        defaults = defaults.model_copy(update={"approver_ids": [approver]})  # the spec's default approver; saved with the first save like any other value
    saved = channel_template.template_of(channel.setup)
    shown = saved or defaults
    defaulted = bool(saved and saved.motion and channel_template.sales_motion_of(saved.motion) is None)
    if defaulted:
        shown = saved.model_copy(update={"motion": channel_template.effective_motion(saved.motion)})  # the view shows the default M1; the stored text changes only on the next Save
    return channel_template.ChannelTemplateView(channel_id=channel.id, channel_name=channel.name, new_flow=bool(channel.new_flow), editable=bool(ctype and ctype.editable), saved=saved is not None,
                                                allow_agent=not (ctype and ctype.key in channel_template.NO_AGENT_TYPES), template=shown, motion_defaulted=defaulted, defaults=defaults, options=channel_template.options(), approval=channel_template.approval_of(channel.setup, names))


async def template_detail(session: AsyncSession, channel_id: uuid.UUID) -> channel_template.ChannelTemplateView:
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    view = _template_view(channel, await _approver_names(session, channel), await default_approver(session))
    view.options.agents = [channel_template.AgentOption(**o) for o in await agent_defaults.options(session)]
    return view


async def _approver_names(session: AsyncSession, channel: ChannelRecord) -> dict[uuid.UUID, str]:
    raw = ((channel.setup or {}).get(channel_template.APPROVAL_KEY) or {}).get("by")
    if not raw:
        return {}
    user = await session.get(UserRecord, uuid.UUID(raw))
    return {user.id: user.name} if user else {}


async def _store_template(session: AsyncSession, actor_id: uuid.UUID, channel: ChannelRecord, template: channel_template.ChannelTemplate) -> None:
    """Write the typed template into the channel's setup JSON (an edit after sign-off puts the approval back to not approved) and leave the trail and log lines. Shared by the save and the agent-mode switch."""
    setup = dict(channel.setup or {})
    before = setup.get(channel_template.KEY)
    reset = False
    setup[channel_template.KEY] = channel_template.stored(template)
    if before != setup[channel_template.KEY] and (setup.get(channel_template.APPROVAL_KEY) or {}).get("status") == "approved":
        setup[channel_template.APPROVAL_KEY] = {**setup[channel_template.APPROVAL_KEY], "status": "not_approved", "changed_since": True}  # edited after sign-off: it needs approving again
        reset = True
    channel.setup = setup
    if before != setup[channel_template.KEY]:
        motion = await session.get(MotionRecord, channel.motion_id)
        trail.changes(session, by=actor_id, motion_id=motion.id, kind="channel", record_id=channel.id, action="edit", diffs={"template": ("saved" if before else "defaults", f"{len(template.steps)} steps"), **({"setup approval": ("approved", "not_approved")} if reset else {})})
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Changed the sequence template of {channel.name}: {len(template.steps)} steps. Nothing was started.")
    await session.flush()



async def save_template(session: AsyncSession, actor_id: uuid.UUID, channel_id: uuid.UUID, template: channel_template.ChannelTemplate) -> None:
    """Store the typed template in the channel's setup JSON, beside (never over) its sections and steps. Piece-based types only; every person must be an active user. Starts nothing."""
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    _, ctype = _type_of(channel)
    if ctype is None or not ctype.editable:
        raise Unprocessable("Phase 2/3: the template of this kind of channel is built with its module. It is shown here read-only for now.")
    if not template.steps:
        raise Unprocessable("Steps: add at least one step.")
    stored_motion = ((channel.setup or {}).get(channel_template.KEY) or {}).get("motion")
    if template.motion and channel_template.sales_motion_of(template.motion) is None and template.motion != stored_motion:  # an unchanged older text is never refused
        raise Unprocessable("Motion: choose one of the sales motions M1 to M5.")
    if ctype.key in channel_template.NO_AGENT_TYPES and any(step.kind == "agent" or step.studio_agent or step.agent_action not in (None, "none") for step in template.steps):
        raise Unprocessable("A project has steps done by people only: no agent step, Studio agent or agent action.")
    stored_agents = {st.studio_agent for st in (channel_template.template_of(channel.setup).steps if channel_template.template_of(channel.setup) else []) if st.studio_agent}
    await agent_defaults.check_names(session, [st.studio_agent for st in template.steps if st.studio_agent], stored_agents)  # an agent must be the stub or an existing marketing.agent.* slot
    saved_mode = channel_template.template_of(channel.setup)
    template = template.model_copy(update={"agent_mode": saved_mode.agent_mode if saved_mode else "test"})  # the mode changes only through the admin switch, never through a plain save
    people = [template.owner_id, *template.approver_ids, *(s.person_id for s in template.steps), *(s.approver_id for s in template.steps), *(t for s in template.steps for t in s.tell_ids)]
    await edit.require_users(session, *people)
    await _store_template(session, actor_id, channel, template)


async def approve_template(session: AsyncSession, actor_id: uuid.UUID, channel_id: uuid.UUID, approved: bool) -> None:
    """Raghav or the CEO signs off (or withdraws the sign-off of) the channel's saved template. Only a saved template can be approved. Starts nothing."""
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    if channel_template.template_of(channel.setup) is None:
        raise Unprocessable("Save the template first: only a saved setup can be approved.")
    if approved and (still := channel_ready.all_gaps(channel)):  # the same list the button and the slot gate read: no direct call can approve an incomplete template
        raise Unprocessable("This setup cannot be approved yet. Still to fill in: " + "; ".join(still) + ".")
    from gtm.platform.types import utc_now_naive

    setup = dict(channel.setup or {})
    before = (setup.get(channel_template.APPROVAL_KEY) or {}).get("status", "not_approved")
    setup[channel_template.APPROVAL_KEY] = {"status": "approved", "by": str(actor_id), "at": utc_now_naive().isoformat(), "changed_since": False} if approved else {"status": "not_approved", "changed_since": False}
    channel.setup = setup
    motion = await session.get(MotionRecord, channel.motion_id)
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="channel", record_id=channel.id, action="edit", diffs={"setup approval": (before, "approved" if approved else "not_approved")})
    trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"{'Approved' if approved else 'Withdrew the approval of'} the setup of {channel.name}. Nothing was sent or started.")
    await session.flush()


async def set_agent_mode(session: AsyncSession, actor_id: uuid.UUID, channel_id: uuid.UUID, mode: str) -> None:
    """The admin switch: Test puts every agent step on the stub; Live fills the agents for this kind of channel, refused with a plain reason (nothing changes) unless every agent it needs has a ready Studio slot and the
    daily spend cap is above 0. A change that alters the steps re-opens approval. Never automatic; starts nothing."""
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    entry, ctype = _type_of(channel)
    if ctype is None or not ctype.editable or ctype.key in channel_template.NO_AGENT_TYPES:
        raise Unprocessable("This kind of channel has no agent steps, so there is no agent mode to switch.")
    template = channel_template.template_of(channel.setup)
    if template is None:
        raise Unprocessable("Save the people and steps first: the agent mode applies to the saved steps.")
    if mode == "live":
        plan = await agent_defaults.plan_for(session, entry.name if entry else None)
        why = await agent_defaults.live_refusal(session, plan, template.motion)
        if why:
            raise Unprocessable(why)
        steps = agent_defaults.go_live(list(template.steps), plan)
    else:
        steps = agent_defaults.go_test(list(template.steps))
    await _store_template(session, actor_id, channel, template.model_copy(update={"steps": steps, "agent_mode": mode}))
