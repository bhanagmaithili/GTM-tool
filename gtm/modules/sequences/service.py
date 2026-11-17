"""Building sequences: create (blank or from a template), edit a draft, publish it as a new version, clone, archive.

Steps are frozen per version. Editing a live sequence edits its draft; publishing makes the draft the version new
people join, while everyone already in it carries on with the version they started.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import gone
from gtm.modules.prospects.designation import clause as designation_clause
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.merge import bracket_gaps, piece_problems, pieces_in, unknown_fields
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord, StepRecord, VersionRecord
from gtm.modules.sequences.schemas import (
    PeopleCounts, SequenceDetail, SequenceSettings, SequenceSummary, Step, StepIn, Template, VersionRef,
)  # fmt: skip
from gtm.modules.sequences.templates import TEMPLATES
from gtm.modules.sequences.vocabulary import CONDITIONS, EMAIL_MODES, HAND_TOUCH_KINDS, KINDS, SEQUENCE_STATUSES, WAIT_UNITS
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

FIELDS = ("kind", "wait_amount", "wait_unit", "email_mode", "subject", "body", "thread_reply", "ai_instructions", "title", "notes", "condition",
          "instantly_campaign_id", "ai_draft", "goal", "send_via", "linkedin_category")  # fmt: skip
# Everything made from now on is reviewed: nothing goes without a rep's click (spec section 21).
NEW_ARE_REVIEWED = True


def wait_words(amount: int, unit: str, first: bool) -> str:
    if amount == 0:
        return "Right away" if first else "Then, straight after"
    label = WAIT_UNITS.get(unit, unit)
    return f"Wait {amount} {label[:-1] if amount == 1 else label}"


def summarize(step: Any, first: bool) -> str:
    kind = step.kind
    if getattr(step, "ai_draft", False) and kind in ("email", "linkedin"):
        what = "an email" if kind == "email" else "a LinkedIn connection request" if step.linkedin_category == "connection" else "a LinkedIn message"
        what += ", drafted for each person for you to check"
        if step.goal:
            what += f": {step.goal}"
        if step.condition:
            what += f", only if {CONDITIONS.get(step.condition, step.condition)}"
        return f"{wait_words(step.wait_amount, step.wait_unit, first)}, then {what}"
    if kind == "email":
        subject = (step.subject or "").strip()
        what = f"email “{subject}”" if subject else ("email (no subject yet)" if first else "a follow-up email in the same thread")
        if step.ai_instructions:
            what += ", written by Zippy for each person"
        what += f" ({EMAIL_MODES.get(step.email_mode or 'auto', 'sent automatically').lower()})"
    elif kind == "instantly":
        what = "hand over to an Instantly campaign"
    else:
        what = f"{KINDS[kind].lower() if kind != 'linkedin' else 'LinkedIn'}: {(step.title or '').strip() or KINDS[kind]}"
    if step.condition:
        what += f", only if {CONDITIONS.get(step.condition, step.condition)}"
    return f"{wait_words(step.wait_amount, step.wait_unit, first)}, then {what}"


def problems(steps: list[Any]) -> list[list[str]]:
    """What each step still needs before this version can go live."""
    out: list[list[str]] = []
    emailed = False
    for step in steps:
        found: list[str] = []
        if step.kind == "email" and getattr(step, "ai_draft", False):
            emailed = True
        elif step.kind == "email":
            if not (step.body or "").strip() and not (step.ai_instructions or "").strip():
                found.append("Write the email, or let Zippy write it for each person.")
            if not emailed and not (step.subject or "").strip():
                found.append("The first email needs a subject.")
            if bad := unknown_fields(step.subject, step.body, *((step.variant_b or {}).values() if isinstance(step.variant_b, dict) else ())):
                found.append(f"Unknown field{'s' if len(bad) > 1 else ''}: {', '.join('{{' + b + '}}' for b in bad)}.")
            if pieces_in(step.subject) or any(pieces_in(value) for value in (step.variant_b or {}).values() if isinstance(value, str)):
                found.append("An AI piece goes in the body, not in the subject or a test B.")
            found.extend(piece_problems(step.body))
            emailed = True
        elif step.kind == "linkedin" and not getattr(step, "ai_draft", False):
            found.extend(piece_problems(step.notes))
        elif step.kind in HAND_TOUCH_KINDS and pieces_in(step.notes):
            found.append(f"An AI piece can't go in a {KINDS[step.kind]} step: you send it yourself, so write the whole message.")
        if step.kind == "instantly" and not (step.instantly_campaign_id or "").strip():
            found.append("Pick the Instantly campaign.")
        out.append(found)
    return out


def step_view(record: StepRecord, number: int, found: list[str]) -> Step:
    return Step(
        id=record.id, number=number, summary=summarize(record, number == 1), problems=found,
        **{f: getattr(record, f) for f in FIELDS}, variant_b=record.variant_b,
    )  # fmt: skip


async def _steps(session: AsyncSession, version_id: uuid.UUID | None) -> list[Step]:
    if version_id is None:
        return []
    records = list((await session.scalars(select(StepRecord).where(StepRecord.version_id == version_id).order_by(StepRecord.order))).all())
    return [step_view(r, i, p) for i, (r, p) in enumerate(zip(records, problems(records), strict=True), start=1)]


def visible(actor: Actor):
    """Templates someone may use: shared ones and their own, of the workspace they're in (46.4)."""
    return workspace.mine(SequenceRecord.workspace) & ((SequenceRecord.shared.is_(True)) | (SequenceRecord.owner_id == actor.user_id))


def can_edit(actor: Actor, sequence: SequenceRecord) -> bool:
    return not actor.impersonated_by and (actor.is_admin or sequence.owner_id == actor.user_id)


async def get(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, *, edit: bool = False) -> SequenceRecord:
    sequence = await session.get(SequenceRecord, sequence_id)
    if sequence is None or sequence.workspace != workspace.current(session) or not (sequence.shared or sequence.owner_id == actor.user_id or actor.is_admin):
        raise NotFound("No such sequence.")
    if edit and not can_edit(actor, sequence):
        raise Forbidden("Only its owner or an admin changes this sequence.")
    return sequence


async def counts(session: AsyncSession, sequence_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    rows = (await session.execute(select(EnrollmentRecord.sequence_id, EnrollmentRecord.status, EnrollmentRecord.stop_reason, func.count())
                                  # People on a merged or deleted account aren't shown on the People tab, so they aren't counted here either: the tab, its pills and the header agree.
                                  .where(EnrollmentRecord.sequence_id.in_(sequence_ids), gone.not_gone(EnrollmentRecord.contact_id))
                                  .group_by(EnrollmentRecord.sequence_id, EnrollmentRecord.status, EnrollmentRecord.stop_reason))).all()  # fmt: skip
    out: dict[uuid.UUID, dict[str, int]] = {}
    for sequence_id, status, reason, n in rows:
        bucket = out.setdefault(sequence_id, {})
        bucket[status] = bucket.get(status, 0) + n
        if reason in ("replied", "meeting_booked"):
            bucket[reason] = bucket.get(reason, 0) + n
    return out


def closed_to_new(sequence: SequenceRecord, steps: list[tuple[str, str | None]]) -> bool:
    """It sends something on its own, so the people in it finish and nobody new joins."""
    return not sequence.reviewed and any(kind == "instantly" or (kind == "email" and mode != "review") for kind, mode in steps)


async def summaries(session: AsyncSession, actor: Actor, sequences: list[SequenceRecord]) -> list[SequenceSummary]:
    ids = [s.id for s in sequences]
    tallies = await counts(session, ids)
    versions = {v.id: v.number for v in (await session.scalars(select(VersionRecord).where(VersionRecord.sequence_id.in_(ids)))).all()} if ids else {}
    live = [s.current_version_id or s.draft_version_id for s in sequences]
    kinds: dict[uuid.UUID, list[str]] = {}
    steps_by_version: dict[uuid.UUID, list[Any]] = {}
    for version_id, kind, email_mode in (await session.execute(select(StepRecord.version_id, StepRecord.kind, StepRecord.email_mode).where(
            StepRecord.version_id.in_([v for v in live if v])).order_by(StepRecord.version_id, StepRecord.order))).all():  # fmt: skip
        kinds.setdefault(version_id, []).append(kind)
        steps_by_version.setdefault(version_id, []).append((kind, email_mode))
    owners = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({s.owner_id for s in sequences})))).all()) if sequences else {}
    out = []
    for s in sequences:
        t = tallies.get(s.id, {})
        version_kinds = kinds.get(s.current_version_id or s.draft_version_id, [])
        out.append(SequenceSummary(
            id=s.id, name=s.name, description=s.description, status=s.status, status_label=SEQUENCE_STATUSES.get(s.status, s.status), shared=s.shared,
            owner=PersonRef(id=s.owner_id, name=owners.get(s.owner_id, "Former teammate")), mine=s.owner_id == actor.user_id,
            kinds=version_kinds, step_count=len(version_kinds), version=versions.get(s.current_version_id) if s.current_version_id else None,
            has_draft=s.draft_version_id is not None, reviewed=s.reviewed, audience="inbound" if (s.settings or {}).get("audience") == "inbound" else "outbound", closed_to_new=closed_to_new(s, steps_by_version.get(s.current_version_id, [])), people=PeopleCounts(**{k: v for k, v in t.items() if k in PeopleCounts.model_fields}),
            replied=t.get("replied", 0), meetings=t.get("meeting_booked", 0), updated_at=s.updated_at,
        ))  # fmt: skip
    return out


async def list_sequences(session: AsyncSession, actor: Actor, scope: str, designation: list[str] | None = None, designation_contains: str | None = None) -> list[SequenceSummary]:
    query = select(SequenceRecord).where(visible(actor) if not actor.is_admin else workspace.mine(SequenceRecord.workspace))
    query = query.where(SequenceRecord.status == "archived") if scope == "archived" else query.where(SequenceRecord.status != "archived")
    if scope == "mine":
        query = query.where(SequenceRecord.owner_id == actor.user_id)
    if (title := designation_clause(ProspectRecord.title, designation or (), designation_contains)) is not None:
        # Sequences that have, or had, at least one person with that job title.
        query = query.where(exists().where(EnrollmentRecord.sequence_id == SequenceRecord.id, ProspectRecord.id == EnrollmentRecord.contact_id, title, gone.not_gone(EnrollmentRecord.contact_id)))
    return await summaries(session, actor, list((await session.scalars(query.order_by(SequenceRecord.updated_at.desc()))).all()))


async def detail(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID) -> SequenceDetail:
    sequence = await get(session, actor, sequence_id)
    summary = (await summaries(session, actor, [sequence]))[0]
    live = await _steps(session, sequence.current_version_id)
    draft = await _steps(session, sequence.draft_version_id) if sequence.draft_version_id else None
    version_rows = (await session.scalars(select(VersionRecord).where(VersionRecord.sequence_id == sequence.id).order_by(VersionRecord.number.desc()))).all()
    people = dict((await session.execute(select(EnrollmentRecord.version_id, func.count()).where(EnrollmentRecord.sequence_id == sequence.id, gone.not_gone(EnrollmentRecord.contact_id))
                                         .group_by(EnrollmentRecord.version_id))).all())  # fmt: skip
    by = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({v.created_by_id for v in version_rows if v.created_by_id}))))
              .all()) if version_rows else {}  # fmt: skip
    versions = [VersionRef(id=v.id, number=v.number, status=v.status, published_at=v.published_at, note=v.note, people=people.get(v.id, 0),
                           by=PersonRef(id=v.created_by_id, name=by.get(v.created_by_id, "Former teammate")) if v.created_by_id else None)
                for v in version_rows if v.status != "draft"]  # fmt: skip
    return SequenceDetail(**summary.model_dump(), steps=live if sequence.current_version_id else (draft or []), draft_steps=draft,
                          settings=SequenceSettings(**(sequence.settings or {})), versions=versions, can_edit=can_edit(actor, sequence))  # fmt: skip


async def _new_version(session: AsyncSession, sequence: SequenceRecord, actor: Actor, steps: list[StepIn | dict]) -> VersionRecord:
    number = int(await session.scalar(select(func.coalesce(func.max(VersionRecord.number), 0)).where(VersionRecord.sequence_id == sequence.id)) or 0) + 1
    version = VersionRecord(id=uuid.uuid4(), sequence_id=sequence.id, number=number, status="draft", created_by_id=actor.user_id, created_at=utc_now_naive())
    session.add(version)
    await session.flush()
    await _write_steps(session, sequence, version, steps)
    return version


async def _write_steps(session: AsyncSession, sequence: SequenceRecord, version: VersionRecord, steps: list[StepIn | dict]) -> None:
    for record in (await session.scalars(select(StepRecord).where(StepRecord.version_id == version.id))).all():
        await session.delete(record)
    await session.flush()
    for order, raw in enumerate(steps):
        data = raw.model_dump() if isinstance(raw, StepIn) else dict(raw)
        if sequence.reviewed:
            if data["kind"] == "instantly":
                raise Unprocessable("A reviewed sequence can't hand off to Instantly.")
            data["ai_draft"] = bool(data.get("ai_draft", True)) and data["kind"] in ("email", "linkedin")
            if data["kind"] == "email":
                data["email_mode"], data["send_via"] = "review", data.get("send_via") or "gmail_api"
        else:
            data["ai_draft"] = False
        if data["kind"] == "email" and not data.get("email_mode"):
            data["email_mode"] = "auto"
        wait = int(data.get("wait_amount") or 0)
        minutes = wait * {"hours": 60}.get(data.get("wait_unit") or "business_days", 1440)
        session.add(StepRecord(id=uuid.uuid4(), sequence_id=sequence.id, version_id=version.id, order=order, delay_minutes=minutes,
                               **{f: data.get(f) for f in FIELDS if f in data}, variant_b=data.get("variant_b") or None))  # fmt: skip


def templates() -> list[Template]:
    return [Template(key=k, name=t["name"], summary=t["summary"], kinds=[s["kind"] for s in t["steps"]]) for k, t in TEMPLATES.items()]


async def create(session: AsyncSession, actor: Actor, *, name: str, template: str, description: str | None, shared: bool) -> SequenceDetail:
    if template not in TEMPLATES:
        raise Unprocessable("No such template.")
    now = utc_now_naive()
    sequence = SequenceRecord(id=uuid.uuid4(), name=name.strip(), description=description or TEMPLATES[template]["summary"] if template != "blank" else description,
                              shared=shared, reviewed=NEW_ARE_REVIEWED, owner_id=actor.user_id, status="draft", settings={}, created_at=now, updated_at=now)  # fmt: skip
    session.add(sequence)
    await session.flush()
    version = await _new_version(session, sequence, actor, TEMPLATES[template]["steps"])
    sequence.draft_version_id = version.id
    await session.commit()
    return await detail(session, actor, sequence.id)


async def save_draft(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, steps: list[StepIn]) -> SequenceDetail:
    sequence = await get(session, actor, sequence_id, edit=True)
    if sequence.draft_version_id is None:
        sequence.draft_version_id = (await _new_version(session, sequence, actor, steps)).id
    else:
        await _write_steps(session, sequence, await session.get(VersionRecord, sequence.draft_version_id), steps)
    sequence.updated_at = utc_now_naive()
    await session.commit()
    return await detail(session, actor, sequence.id)


async def start_draft(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID) -> SequenceDetail:
    """Edit a live sequence: a draft copy of the live steps, changed freely until published."""
    sequence = await get(session, actor, sequence_id, edit=True)
    if sequence.draft_version_id is None:
        live = list((await session.scalars(select(StepRecord).where(StepRecord.version_id == sequence.current_version_id).order_by(StepRecord.order))).all())
        copies = [{**{f: getattr(s, f) for f in FIELDS}, "variant_b": s.variant_b} for s in live]
        sequence.draft_version_id = (await _new_version(session, sequence, actor, copies)).id
        await session.commit()
    return await detail(session, actor, sequence.id)


async def discard_draft(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID) -> SequenceDetail:
    sequence = await get(session, actor, sequence_id, edit=True)
    if sequence.draft_version_id and sequence.current_version_id:
        draft = await session.get(VersionRecord, sequence.draft_version_id)
        sequence.draft_version_id = None
        if draft is not None:
            await session.delete(draft)
        await session.commit()
    return await detail(session, actor, sequence.id)


async def publish(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, note: str | None) -> SequenceDetail:
    sequence = await get(session, actor, sequence_id, edit=True)
    if sequence.draft_version_id is None:
        raise Unprocessable("There are no changes to publish.")
    steps = list((await session.scalars(select(StepRecord).where(StepRecord.version_id == sequence.draft_version_id).order_by(StepRecord.order))).all())
    if not steps:
        raise Unprocessable("Add at least one step first.")
    if found := [f"Step {i}: {p}" for i, ps in enumerate(problems(steps), start=1) for p in ps]:
        raise Unprocessable(" ".join(found[:3]))
    if sequence.workspace == "marketing" and (left := bracket_gaps(steps)):
        raise Unprocessable(f"Fill in or remove the placeholders in square brackets before publishing: {left[0]}")  # E47-1: a gap like [Company] or [pass offer] must never go out
    now = utc_now_naive()
    if sequence.current_version_id:
        previous = await session.get(VersionRecord, sequence.current_version_id)
        if previous is not None:
            previous.status = "retired"
    draft = await session.get(VersionRecord, sequence.draft_version_id)
    draft.status, draft.published_at, draft.note = "published", now, note
    sequence.current_version_id, sequence.draft_version_id, sequence.updated_at = draft.id, None, now
    if sequence.status == "draft":
        sequence.status = "active"
    await session.commit()
    return await detail(session, actor, sequence.id)
