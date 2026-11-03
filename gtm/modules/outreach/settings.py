"""Settings → Outreach (spec section 28), and the default template behind it."""
from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages
from gtm.modules.outreach.schemas import OutreachSettings, OutreachSettingsView, StageOption, TemplateOption
from gtm.modules.sequences import engine, service
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.models import SequenceRecord, SettingsRecord
from gtm.modules.sequences.templates import BEACON_19_DAY, TEMPLATES
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sourcing.names import root_domain
from gtm.platform import workspace
from gtm.platform.auth import ADMIN_ROLES, Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

STATE_KEY = "outreach_state"
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
# Mail for prospects never goes from the company's own domain.
PROTECTED_DOMAIN = "beacon.li"


async def state_of(session: AsyncSession) -> dict[str, Any]:
    row = await session.get(SettingsRecord, 1)
    return dict((row.settings or {}).get(STATE_KEY) or {}) if row else {}


async def save_state(session: AsyncSession, changes: dict[str, Any]) -> None:
    row = await session.get(SettingsRecord, 1)
    if row is None:
        row = SettingsRecord(id=1, settings={}, updated_at=utc_now_naive())
        session.add(row)
    row.settings = {**(row.settings or {}), STATE_KEY: {**((row.settings or {}).get(STATE_KEY) or {}), **changes}}


async def _seeded_by(session: AsyncSession, actor: Actor) -> Actor:
    """An admin owns the seeded template, so reps can use it and not change it."""
    if actor.is_admin:
        return actor
    admin = await session.scalar(select(UserRecord).where(UserRecord.role.in_(ADMIN_ROLES), UserRecord.is_active.is_(True)).order_by(UserRecord.email).limit(1))
    return Actor(user_id=admin.id, email=admin.email, name=admin.name, role=admin.role) if admin else actor


DEFAULT_KEY = {workspace.SALES: "default_sequence_id", workspace.PARTNER: "partner_default_sequence_id"}


async def default_sequence(session: AsyncSession, actor: Actor) -> SequenceRecord:
    """The template campaigns start from: the chosen one while it's live, else Beacon 19-day, made the first time it's needed.
    Each workspace has its own (46.4): Partnerships' is chosen and seeded in Partnerships."""
    outreach = outreach_settings(await engine.settings(session))
    here = workspace.current(session)
    key = DEFAULT_KEY[here]
    chosen = outreach.get(key)
    sequence = await session.get(SequenceRecord, uuid.UUID(str(chosen))) if chosen else None
    if sequence is not None and sequence.reviewed and sequence.status == "active" and sequence.workspace == here:
        return sequence
    name = TEMPLATES[BEACON_19_DAY]["name"]
    sequence = await session.scalar(select(SequenceRecord).where(
        SequenceRecord.name == name, SequenceRecord.reviewed.is_(True), SequenceRecord.status == "active", workspace.mine(SequenceRecord.workspace, session),
    ).order_by(SequenceRecord.created_at).limit(1))  # fmt: skip
    if sequence is None:
        owner = await _seeded_by(session, actor)
        made = await service.create(session, owner, name=name, template=BEACON_19_DAY, description=None, shared=True)
        await service.publish(session, owner, made.id, "Seeded")
        sequence = await session.get(SequenceRecord, made.id)
    await _store(session, actor, {"outreach": {**outreach, key: str(sequence.id)}})
    return sequence


async def reviewed_templates(session: AsyncSession, actor: Actor) -> list[TemplateOption]:
    rows = (await session.scalars(select(SequenceRecord).where(SequenceRecord.reviewed.is_(True), SequenceRecord.status == "active", service.visible(actor)).order_by(SequenceRecord.name))).all()
    return [TemplateOption(id=row.id, name=row.name) for row in rows]


async def view(session: AsyncSession, actor: Actor) -> OutreachSettingsView:
    await default_sequence(session, actor)
    outreach = outreach_settings(await engine.settings(session))
    pipeline = await stages.load(session)
    return OutreachSettingsView(
        **{name: outreach.get(name) for name in OutreachSettings.model_fields}, can_edit=actor.can("manage_sequences"), templates=await reviewed_templates(session, actor), stages=[StageOption(id=stage.id, label=stage.label) for stage in pipeline.stages],
    )  # fmt: skip


def _domains_of(values: list[str]) -> list[str]:
    """Outreach domains, and the already warmed ones among them, are real domains and never beacon.li."""
    domains = []
    for value in values:
        domain = root_domain(value)
        if not domain:
            raise Unprocessable(f"{value} isn't a domain.")
        if domain == PROTECTED_DOMAIN:
            raise Unprocessable("Outreach inboxes can't be on beacon.li. Use a separate outreach domain.")
        domains.append(domain)
    return domains


async def save(session: AsyncSession, actor: Actor, body: OutreachSettings) -> OutreachSettingsView:
    if not actor.can("manage_sequences"):
        raise Forbidden("Only someone who manages sequences can change this.")
    domains, warmed = _domains_of(body.domains), _domains_of(body.warmed_domains)
    if not _TIME.fullmatch(body.window_start) or not _TIME.fullmatch(body.window_end) or body.window_start >= body.window_end:
        raise Unprocessable("The send window needs a start before its end, like 08:00 to 17:30.")
    if body.ramp_week_1 > body.ramp_week_2 or body.ramp_week_2 > body.inbox_cap:
        raise Unprocessable("The ramp should climb to the inbox cap: week 1, then week 2, then the cap.")
    if body.default_sequence_id:
        chosen = await session.get(SequenceRecord, body.default_sequence_id)
        if chosen is None or not chosen.reviewed or chosen.status != "active":
            raise Unprocessable("The default template has to be a live, reviewed sequence.")
    data = body.model_dump(mode="json")
    current = outreach_settings(await engine.settings(session))
    await _store(session, actor, {"outreach": {**current, **data, "domains": sorted(set(domains)), "warmed_domains": sorted(set(warmed))}})
    return await view(session, actor)
