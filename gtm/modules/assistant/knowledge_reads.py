"""Zippy's tools for the team's own playbook (team knowledge) and for recorded phone calls."""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text

from gtm.modules.assistant.toolkit import Tool, ToolContext, Verbatim
from gtm.modules.calls import repo as calls
from gtm.modules.knowledge import retrieval
from gtm.platform import workspace
from gtm.platform.errors import BadRequest, NotFound

TRANSCRIPT = 14_000  # characters of transcript a debrief reads


class TeamKnowledgeParams(BaseModel):
    query: str = Field(min_length=2, max_length=300, description="What to look for, in plain words: a rule, a persona, an objection, a proof point.")
    limit: int = Field(5, ge=1, le=8)


async def search_knowledge(ctx: ToolContext, p: TeamKnowledgeParams) -> Any:
    hits = await retrieval.search(ctx.session, ctx.actor, p.query, p.limit)
    if not hits:
        return "Nothing in team knowledge matches. Say so instead of guessing the team's rule."
    return {"results": [{"source": h.title, "section": h.heading, "link": h.url, "text": Verbatim(h.text)} for h in hits]}


class CallParams(BaseModel):
    call_id: uuid.UUID | None = Field(None, description="A recorded call's id, when the page or a tool gave you one.")
    prospect_id: uuid.UUID | None = Field(None, description="Without a call id: this prospect's latest recorded call.")
    deal_id: uuid.UUID | None = Field(None, description="Without a call id: this deal's latest recorded call.")
    include_transcript: bool = Field(True, description="The transcript is what a debrief reads; leave it out for a quick look.")

    @model_validator(mode="after")
    def _one(self) -> CallParams:
        if not (self.call_id or self.prospect_id or self.deal_id):
            raise ValueError("Give a call_id, a prospect_id or a deal_id.")
        return self


async def _names(ctx: ToolContext, prospect_id: uuid.UUID | None, deal_id: uuid.UUID | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if prospect_id:
        row = (await ctx.session.execute(text("SELECT first_name, last_name FROM contacts WHERE id = :id"), {"id": prospect_id})).first()
        if row:
            name = " ".join(part for part in (row.first_name, row.last_name) if part) or "Prospect"
            out["prospect"] = {"name": name, "url": ctx.ref("prospect", prospect_id, name)}
    if deal_id:
        # Raw SQL isn't scoped by the workspace listener, so this says which workspace's deals it may name (spec 46.2).
        name = await ctx.session.scalar(text("SELECT name FROM deals WHERE id = :id AND workspace = :workspace"), {"id": deal_id, "workspace": workspace.current(ctx.session)})
        if name:
            out["deal"] = {"name": name, "url": ctx.ref("deal", deal_id, name)}
    return out


async def get_call(ctx: ToolContext, p: CallParams) -> Any:
    me, admin = ctx.actor.user_id, ctx.actor.is_admin
    if p.call_id:
        try:
            recording = await calls.get_recording(ctx.session, p.call_id, me, admin)
        except NotFound as error:
            raise BadRequest("No recorded call has that id. Pass the prospect_id or deal_id instead for their latest recorded call.") from error
        prospect_id, deal_id = recording.prospect_id, recording.deal_id
    else:
        prospect_id, deal_id = p.prospect_id, None if p.prospect_id else p.deal_id
        recording = None
    log = await calls.call_log(ctx.session, prospect_id=prospect_id, deal_id=None if prospect_id else deal_id, me=me, is_admin=admin, limit=20) \
        if (prospect_id or deal_id) else None  # fmt: skip
    logged = None
    if log is not None:
        if recording is None:
            with_audio = [c for c in log.items if c.recording and c.recording.transcript] or []
            recording = with_audio[0].recording if with_audio else next((r for r in log.unlinked_recordings if r.transcript), None)
        logged = next((c for c in log.items if recording and c.recording and c.recording.id == recording.id), None)
    if recording is None:
        return "No recorded call with a transcript yet. Calls logged without a recording are in get_timeline."
    out: dict[str, Any] = {
        "call_id": str(recording.id), "at": recording.created_at, "rep": recording.created_by.name if recording.created_by else None,
        "minutes": round(recording.duration_seconds / 60, 1) if recording.duration_seconds else None, "status": recording.status,
        "ai_summary": recording.ai_summary, "ai_disposition": recording.ai_disposition,
        **await _names(ctx, recording.prospect_id, recording.deal_id or deal_id),
    }  # fmt: skip
    if logged:
        out["logged"] = {"disposition": logged.disposition, "outcome": logged.outcome, "notes": logged.notes, "follow_up_at": logged.follow_up_at}
    if recording.status != "ready":
        out["note"] = "The recording is still being transcribed." if recording.status != "failed" else f"Transcription failed: {recording.failure_reason}"
    if p.include_transcript and recording.transcript:
        out["transcript"] = Verbatim(recording.transcript[:TRANSCRIPT])
    return out


TOOLS = [
    Tool("search_knowledge", "Search the team's own playbook (team knowledge): the sales SOP, the BDR training manual, the comp plan and "
         "targets, qualification rules (M1, M2, M4, MEDDPICC), personas, objection handling, proof points, battlecards and call scripts; and "
         "what's inside the Data room (decks, case studies, demo and client videos, the Knowledge Pool, post-POC documents). Use it before "
         "advising on how Beacon sells, the product, a customer story or what to say; name the document and link it in one short line.",
         TeamKnowledgeParams, search_knowledge, "Checking the team's playbook", lambda p: f"Checked the playbook for “{p.query}”"),
    Tool("get_call", "One recorded phone call: who, when, how long, what the rep logged, the AI summary, and the transcript. Use for call "
         "debriefs and coaching; without a call id it reads the prospect's or deal's latest recorded call.", CallParams, get_call,
         "Reading a call", lambda p: "Read the call"),
]
