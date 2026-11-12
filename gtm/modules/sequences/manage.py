"""Looking after sequences: rename, share, its own sending rules, clone, pause, archive; and the workspace's sending
rules with each mailbox's health (Settings → Sequences)."""
from __future__ import annotations

import uuid

from sqlalchemy import Boolean, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sequences import engine, sending
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sequences.models import SequenceRecord, SettingsRecord, StepRecord
from gtm.modules.sequences.schemas import MailboxHealth, SendingSettings, SendingView, SequenceDetail, SequencePatch
from gtm.modules.sequences.service import FIELDS, NEW_ARE_REVIEWED, _new_version, detail, get
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.identity import ADMIN_ROLES, UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_connections = table("user_email_connections", column("user_id", UUID), column("is_active", Boolean))
STATUSES = ("active", "paused", "archived")


async def patch(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: SequencePatch) -> SequenceDetail:
    sequence = await get(session, actor, sequence_id, edit=True)
    if body.name is not None:
        sequence.name = body.name.strip()
    if body.description is not None:
        sequence.description = body.description.strip() or None
    if body.shared is not None:
        sequence.shared = body.shared
    if body.settings is not None:
        sequence.settings = body.settings.model_dump(exclude_none=True)
    sequence.updated_at = utc_now_naive()
    await session.commit()
    return await detail(session, actor, sequence.id)


async def clone(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID) -> SequenceDetail:
    source = await get(session, actor, sequence_id)
    version_id = source.current_version_id or source.draft_version_id
    steps = list((await session.scalars(select(StepRecord).where(StepRecord.version_id == version_id).order_by(StepRecord.order))).all())
    now = utc_now_naive()
    copy = SequenceRecord(id=uuid.uuid4(), name=f"{source.name} (copy)"[:200], description=source.description, shared=False, reviewed=NEW_ARE_REVIEWED, owner_id=actor.user_id,
                          status="draft", settings=dict(source.settings or {}), created_at=now, updated_at=now)  # fmt: skip
    session.add(copy)
    await session.flush()
    copy.draft_version_id = (await _new_version(session, copy, actor, [{**{f: getattr(s, f) for f in FIELDS}, "variant_b": s.variant_b} for s in steps])).id
    await session.commit()
    return await detail(session, actor, copy.id)


async def set_status(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, status: str) -> SequenceDetail:
    """Pause holds everyone in it (nothing sends, their tasks wait); archive also hides it from the list. Live again resumes."""
    if status not in STATUSES:
        raise Unprocessable("A sequence is live, paused or archived.")
    sequence = await get(session, actor, sequence_id, edit=True)
    if sequence.current_version_id is None and status == "active":
        raise Unprocessable("Publish it first.")
    sequence.status = status
    sequence.archived_at = utc_now_naive() if status == "archived" else None
    sequence.updated_at = utc_now_naive()
    await session.commit()
    return await detail(session, actor, sequence.id)


async def sending_view(session: AsyncSession, actor: Actor) -> SendingView:
    conf = await engine.settings(session)
    health = {h["sender_id"]: h for h in await sending.mailbox_health(session, conf)}
    connected = set((await session.scalars(select(_connections.c.user_id).where(_connections.c.is_active.is_(True)))).all())
    people = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True), UserRecord.role.in_(("ae", "sdr", *ADMIN_ROLES)))
                                    .order_by(UserRecord.name))).all()  # fmt: skip
    paused = {str(s) for s in conf.get("paused_senders") or []}
    mailboxes = [MailboxHealth(sender=PersonRef(id=p.id, name=p.name or p.email), connected=p.id in connected, sent_7d=health.get(p.id, {}).get("sent", 0),
                               bounced_7d=health.get(p.id, {}).get("bounced", 0), bounce_rate=round(health.get(p.id, {}).get("rate", 0.0), 4),
                               paused=str(p.id) in paused) for p in people]  # fmt: skip
    keys = SendingSettings.model_fields
    return SendingView(settings=SendingSettings(**{k: conf[k] for k in keys if k in conf}), bounce_min_sends=int(outreach_settings(conf)["bounce_min_sends"]), paused_senders=[uuid.UUID(s) for s in paused],
                       mailboxes=mailboxes, can_edit=actor.can("manage_sequences") and not actor.impersonated_by)  # fmt: skip


async def _store(session: AsyncSession, actor: Actor, changes: dict) -> None:
    row = await session.get(SettingsRecord, 1)
    if row is None:
        row = SettingsRecord(id=1, settings={}, updated_at=utc_now_naive())
        session.add(row)
    row.settings = {**(row.settings or {}), **changes}
    row.updated_by_id, row.updated_at = actor.user_id, utc_now_naive()
    await session.commit()


async def save_sending(session: AsyncSession, actor: Actor, body: SendingSettings) -> SendingView:
    if not actor.can("manage_sequences") or actor.impersonated_by:
        raise Forbidden("Setting the sending rules needs the \"Set sending rules\" permission.")
    if body.window_end <= body.window_start:
        raise Unprocessable("Sending hours must end after they start.")
    if not body.days or any(d < 0 or d > 6 for d in body.days):
        raise Unprocessable("Pick at least one sending day.")
    data = body.model_dump()
    data["max_gap_minutes"] = max(data["max_gap_minutes"], data["min_gap_minutes"])
    await _store(session, actor, data)
    return await sending_view(session, actor)


async def resume_sender(session: AsyncSession, actor: Actor, sender_id: uuid.UUID) -> SendingView:
    """Turn automatic sending back on for a mailbox paused for bounces (after fixing the list it was sending to)."""
    if not actor.can("manage_sequences") or actor.impersonated_by:
        raise Forbidden("Resuming a mailbox needs the \"Set sending rules\" permission.")
    conf = await engine.settings(session)
    await _store(session, actor, {"paused_senders": [s for s in conf.get("paused_senders") or [] if str(s) != str(sender_id)]})
    return await sending_view(session, actor)
