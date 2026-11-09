"""A turn, end to end: store the question, run Zippy, stream progress, store the answer and its cost."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import anthropic

from gtm.modules.assistant import brief, engine, profiles, prompt, service
from gtm.modules.assistant.faq import TOOLS as FAQ
from gtm.modules.assistant.insights import TOOLS as INSIGHTS
from gtm.modules.assistant.knowledge_reads import TOOLS as KNOWLEDGE
from gtm.modules.assistant.plan_reads import TOOLS as PLAN
from gtm.modules.assistant.lookup import local_now
from gtm.modules.assistant.meeting_reads import TOOLS as MEETINGS
from gtm.modules.assistant.models import ActionRecord, MessageRecord
from gtm.modules.assistant.playbooks import Playbook
from gtm.modules.assistant.reads import TOOLS as READS
from gtm.modules.assistant.schemas import PageContext
from gtm.modules.assistant.toolkit import ToolContext, declare
from gtm.modules.assistant.writes import TOOLS as WRITES
from gtm.platform import ai
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.db import SessionFactory

logger = logging.getLogger(__name__)

TOOLS = {tool.name: tool for tool in [*READS, *MEETINGS, *INSIGHTS, *KNOWLEDGE, *PLAN, *WRITES, *FAQ]}
# Declared once, in a fixed order, so the cached prefix never changes.
DECLARED = [declare(tool) for tool in TOOLS.values()]
PROBLEM = "Something broke on my side, so I couldn't finish this answer. Nothing was changed. Ask again, or narrow the question."
HARDER = {"low": "medium", "medium": "high", "high": "xhigh"}  # the effort a deep playbook runs at
SAID = {"refused": "I can't help with that one.", "truncated": "That answer ran long and was cut off. Ask for a shorter version.",
        "stopped": "I stopped after several steps. Narrow the question and I'll pick it up."}  # fmt: skip


def sse(event: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(event, default=str, separators=(',', ':'))}\n\n".encode()


async def turn(
    sessions: SessionFactory, client: anthropic.AsyncAnthropic, actor: Actor, thread_id: uuid.UUID, question: str,
    playbook: Playbook | None, page: PageContext | None, tz: str, company: str | None, team_brief: str | None = None, writing: str | None = None,
) -> AsyncIterator[bytes]:  # fmt: skip
    settings = get_settings()
    model = settings.zippy_model
    effort = HARDER.get(settings.zippy_effort, settings.zippy_effort) if playbook and playbook.deep else settings.zippy_effort
    feature = f"zippy.{playbook.key}" if playbook else "zippy"
    async with sessions() as session:
        thread = await service.owned(session, actor.user_id, thread_id, lock=True)
        replay, seq = await service.history(session, thread_id)
        outcomes = await service.decisions_since_last_turn(session, thread_id)
        page_dict = page.model_dump(mode="json") if page else None
        # The first turn says where they stand; later turns replay it from the conversation.
        standing = await brief.build(session, actor, tz) if seq == 0 else None
        note = prompt.note(name=actor.name, role=actor.role, now=local_now(tz), tz=tz, page=page_dict, playbook=playbook.instructions if playbook else None,
                           standing=standing)  # fmt: skip
        opener = engine.opening(model, question, f"{note}\n{outcomes}" if outcomes else note)
        session.add(MessageRecord(id=uuid.uuid4(), thread_id=thread_id, seq=seq, role="user", api_messages=[],
                                  display={"text": question, "playbook": playbook.label if playbook else None}))  # fmt: skip
        if seq == 0 or thread.title == "New conversation":
            thread.title = service.title_from(question)
        if page_dict and not thread.context:
            thread.context = page_dict
        thread.updated_at = datetime.now(UTC)
        await session.commit()

        ctx = ToolContext(session=session, actor=actor, tz=tz, thread_id=thread_id)
        result = engine.TurnResult()

        def log(**kwargs: Any) -> Any:
            return ai.log_call(session, user_id=actor.user_id, feature=feature, model=model, **kwargs)

        params = engine.request(model, effort, prompt.system(company, team_brief, profiles.for_role(actor.role), writing), DECLARED)
        yield sse({"type": "start"})
        try:
            async for event in engine.run_turn(client, params, replay, opener, TOOLS, ctx, log, result):
                yield sse(event)
        except Exception:  # noqa: BLE001 - any failure still ends the turn cleanly for the person
            logger.exception("Zippy turn failed on thread %s", thread_id)
            await session.rollback()
            result.status, result.error = "error", PROBLEM
            ctx.failed("zippy", "Answering", "The turn raised; the log has the traceback.")
        finally:
            view = await asyncio.shield(_stored(session, thread_id, seq + 1, model, result, ctx))
        yield sse({"type": "done", "message": view})


def _closing(result: engine.TurnResult, ctx: ToolContext) -> str:
    """What the person always gets: the answer, or why there isn't one, with what did and didn't work. Never nothing."""
    text = result.text.strip()
    if result.status != "ok":
        broken = {failure["label"] for failure in ctx.failures}
        read = [step for step in dict.fromkeys(result.steps) if step not in broken]
        parts = [text, result.error or SAID.get(result.status, PROBLEM)]
        if result.status == "error" and read and not text:
            parts.append("I did get this far: " + ", ".join(read) + ".")
        return "\n\n".join(part for part in parts if part)
    return text or engine.WROTE_NOTHING


async def _stored(session: Any, thread_id: uuid.UUID, seq: int, model: str, result: engine.TurnResult, ctx: ToolContext) -> dict[str, Any]:
    try:
        return await _save(session, thread_id, seq, model, result, ctx)
    except Exception:  # noqa: BLE001 - an answer that can't be stored whole is still stored, or the panel would show nothing at all
        logger.exception("Zippy couldn't store an answer on thread %s", thread_id)
        await session.rollback()
        ctx.cards.clear()
        ctx.failed("zippy", "Saving the answer", "The answer couldn't be stored whole; the log has the traceback.")
        return await _save(session, thread_id, seq, model, engine.TurnResult(text=result.text, steps=result.steps, cost=result.cost, status="error", error=PROBLEM), ctx)


async def _save(session: Any, thread_id: uuid.UUID, seq: int, model: str, result: engine.TurnResult, ctx: ToolContext) -> dict[str, Any]:
    text = _closing(result, ctx)
    # Replay only turns the model actually answered; a failed opener is dropped so the next turn starts clean.
    answered = any(message["role"] == "assistant" for message in result.added)
    records = {path: ref for path, ref in ctx.refs.items() if path in text}
    if ctx.failures or result.status in ("error", "truncated", "stopped"):
        logger.warning("Zippy turn on thread %s ended %s: %s", thread_id, result.status, ctx.failures)
    message = MessageRecord(
        id=uuid.uuid4(), thread_id=thread_id, seq=seq, role="zippy", api_messages=result.added if answered else [],
        display={"text": text, "steps": result.steps, "cards": ctx.cards, "records": records, **({"failures": ctx.failures} if ctx.failures else {})},
        status=result.status, model=model, cost_usd=result.cost,
    )  # fmt: skip
    session.add(message)
    await session.flush()
    for card in ctx.cards:
        action = await session.get(ActionRecord, uuid.UUID(card["id"]))
        if action:
            action.message_id = message.id
    await session.commit()
    return {"id": str(message.id), "role": "zippy", "text": text, "steps": result.steps, "cards": ctx.cards, "records": records,
            "status": result.status, "cost_usd": float(result.cost), "created_at": datetime.now(UTC).isoformat()}  # fmt: skip
