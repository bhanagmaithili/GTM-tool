"""Settings → Prompts: how the team wants its text written, and handing that to whatever's writing it, Studio or Zippy."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prompts import versions
from gtm.modules.prompts.models import PromptRecord
from gtm.modules.prompts.schemas import PromptChange, PromptsOverview, PromptView
from gtm.modules.prompts.vocabulary import EMAIL_NEW, EMAIL_REPLY, LINKEDIN_CONNECT, LINKEDIN_MESSAGE, MAX_SAMPLE, MAX_SAMPLES, PROMPTS, VOICE
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_p = PromptRecord
# The kinds a person asks Zippy to write. Studio's signal touches don't come through Zippy.
_ZIPPY_WRITES = (EMAIL_NEW, EMAIL_REPLY, LINKEDIN_CONNECT, LINKEDIN_MESSAGE)
CAPABILITY = "manage_sequences"


@dataclass(frozen=True)
class Prompt:
    instructions: str
    samples: list[str] = field(default_factory=list)


async def load_all(session: AsyncSession) -> dict[str, Prompt]:
    """Every prompt as it stands: what someone wrote, else how it started."""
    rows = {row.key: row for row in (await session.scalars(select(_p))).all()}
    found = {}
    for key, info in PROMPTS.items():
        row = rows.get(key)
        found[key] = Prompt(row.instructions, list(row.samples or [])) if row is not None else Prompt(info.default)
    return found


def _with_samples(prompt: Prompt) -> str:
    if not prompt.samples:
        return prompt.instructions
    examples = "\n\n".join(f"Example {index}:\n{sample}" for index, sample in enumerate(prompt.samples, start=1))
    return f"{prompt.instructions}\n\nExamples the team likes. Learn the tone and shape from them, and don't copy them:\n{examples}"


def compose(voice: Prompt, kind: Prompt, *, template: str | None = None) -> str:
    """The whole brief for one piece of text, broadest first."""
    parts = [voice.instructions, _with_samples(kind)]
    if template and template.strip():
        parts.append(template.strip())
    return "\n\n".join(parts)


async def brief_for(session: AsyncSession, key: str, *, template: str | None = None) -> str:
    prompts = await load_all(session)
    return compose(prompts[VOICE], prompts[key], template=template)


async def writing_guide(session: AsyncSession) -> str:
    """For Zippy: how this team writes to prospects, whenever someone asks it to draft something."""
    prompts = await load_all(session)
    sections = [f"{PROMPTS[key].label}:\n{_with_samples(prompts[key])}" for key in _ZIPPY_WRITES]
    return "\n\n".join([
        "How this team writes (Settings → Prompts). Follow it whenever you draft something for someone outside the company, unless the person asks for something different.",
        f"For everything you draft:\n{prompts[VOICE].instructions}",
        "For outreach to a prospect, as well:", *sections,
    ])  # fmt: skip


async def overview(session: AsyncSession, actor: Actor) -> PromptsOverview:
    rows = {row.key: row for row in (await session.scalars(select(_p))).all()}
    authors = {row.updated_by_id for row in rows.values() if row.updated_by_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(authors)))).tuples().all()) if authors else {}
    views = []
    for key, info in PROMPTS.items():
        row = rows.get(key)
        author = row.updated_by_id if row is not None else None
        views.append(PromptView(
            key=key, label=info.label, description=info.description, instructions=row.instructions if row is not None else info.default, samples=list(row.samples or []) if row is not None else [], default_instructions=info.default, edited=row is not None,
            updated_by=PersonRef(id=author, name=names.get(author, "Former teammate")) if author else None, updated_at=row.updated_at if row is not None else None,
        ))  # fmt: skip
    return PromptsOverview(can_edit=actor.can(CAPABILITY), max_samples=MAX_SAMPLES, prompts=views)


def _require(actor: Actor, key: str) -> None:
    if not actor.can(CAPABILITY):
        raise Forbidden("Only someone who manages sequences can change prompts.")
    if key not in PROMPTS:
        raise NotFound("There's no such prompt.")


async def save(session: AsyncSession, actor: Actor, key: str, body: PromptChange, now: datetime) -> PromptsOverview:
    _require(actor, key)
    instructions = body.instructions.strip()
    samples = [sample.strip() for sample in body.samples if sample.strip()] if key != VOICE else []
    if not instructions:
        raise Unprocessable("Write what you'd like, or reset it to how it started.")
    if any(len(sample) > MAX_SAMPLE for sample in samples):
        raise Unprocessable(f"Keep each sample under {MAX_SAMPLE} characters.")
    row = await session.get(_p, key)
    if row is None:
        row = _p(key=key, instructions=instructions)
        session.add(row)
    row.instructions, row.samples, row.updated_by_id, row.updated_at = instructions, samples, actor.user_id, now
    await versions.record(session, key, instructions, samples, actor.user_id, "Edited in Settings", now)
    await session.commit()
    return await overview(session, actor)


async def reset(session: AsyncSession, actor: Actor, key: str) -> PromptsOverview:
    _require(actor, key)
    row = await session.get(_p, key)
    if row is not None:
        await session.delete(row)
        await versions.record(session, key, PROMPTS[key].default, [], actor.user_id, "Reset to how it started", utc_now_naive())
        await session.commit()
    return await overview(session, actor)

