"""Content sequences, S2: a Draft step drafted by a Studio agent, behind an OFF switch (every draft spends tokens).

Two agents: ``pipeline`` = the Marketing Content Pipeline workflow (brief, draft, check; and, once the piece is approved, package) and ``sequence_run`` = the content sequence agent
(research notes and up to 5 drafts). What they make only ever lands as content pieces in Review and send, for the approver to check. Nothing here posts, publishes or sends. When
the switch is off, or a Studio call fails, the Draft step is an ordinary task for a person (the step is never lost).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.client_facts import anonymise
from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import gap_link, agent_binding, agent_gate, agent_silent, agent_spend, stage_gate, author_first, brief_inputs, checker, internal_links, next_action, package_spec, pipeline, plain_names, refresh_inputs, research_inputs, run_steps, run_template, service, template_inputs, v2_inputs
from gtm.modules.content_sequences.agent_parts import MAX_DRAFTS, drafts_in  # noqa: F401 - drafts_in is re-exported (agent.drafts_in)
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.content_sequences.run_seq import seq_of
from gtm.modules.marketing_backlog import guidelines
from gtm.modules.marketing_backlog import theme as backlog_theme
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks
from gtm.platform.identity import UserRecord

PIPELINE_SLOT, AGENT_SLOT = "marketing.content_pipeline", "marketing.content_sequence_run"
SLOTS = {"pipeline": PIPELINE_SLOT, "sequence_run": AGENT_SLOT}
RUN_TYPE = "content_sequence"
SWITCH_KEY = "content_sequences_agent_on"  # beside the runner switch in the Marketing settings map: no migration
YOUTUBE_PAYLOAD_SPEC = {"youtube": {"title": "", "description": "", "chapters": [{"time": "", "title": ""}], "tags": [], "privacy": "private"}}
LABEL = {"pipeline": "the Marketing content pipeline", "sequence_run": "the content sequence agent"}


def _notes_and_references(run: Any) -> str | None:
    """The period's Notes, then its References in words, so the Brief reads both (it reads only request.notes)."""
    refs = (run.references or "").strip()
    return "\n\n".join(part for part in ((run.notes or "").strip(), f"References: {refs}" if refs else "") if part) or None


async def switch_on(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).event_sweeps or {}).get(SWITCH_KEY))


async def slots_ready(session: AsyncSession) -> bool:
    slots = [await session.get(StudioJobSlotRecord, key) for key in SLOTS.values()]
    return all(slot is not None and slot.ready for slot in slots)


async def unavailable(session: AsyncSession, agent: str) -> str | None:
    """Why this agent can't be started now, in plain words; None when it can."""
    if not await switch_on(session):
        return "Agent drafting is switched off, so this Draft step is for a person to write."
    slot = await session.get(StudioJobSlotRecord, SLOTS[agent])
    if slot is None or not slot.ready:
        return f"The Studio slot for {LABEL[agent]} isn't on yet, so this Draft step is for a person to write."
    return None


def agent_step(steps: list[Step]) -> Step | None:
    return next((st for st in steps if st.kind == "agent" and st.agent in SLOTS), None)


def _queue(session: AsyncSession, run: Run, *, agent: str, stage: str, now: datetime, extra: dict[str, Any] | None = None, slot: StudioJobSlotRecord) -> StudioRunRecord:
    stage_gate.guard(run, slot.key)  # a new-flow run never uses the old pipeline slot, at any stage
    studio = StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={}, skipped=[],
        request={"run_type": RUN_TYPE, "stage": stage, "agent": agent, "content_run_id": str(run.id), **(extra or {})},
    )  # fmt: skip
    session.add(studio)
    return studio


async def ensure_piece(session: AsyncSession, seq: Sequence, run: Run, drafter: uuid.UUID | None, now: datetime) -> Piece:
    """The piece the draft goes into: the run's own, made if the sequence's steps didn't already make one."""
    piece = await session.get(Piece, run.piece_id) if run.piece_id else None
    if piece is not None:
        return piece
    piece = Piece(id=uuid.uuid4(), kind=seq.piece_kind, title=f"{seq.name} ({run.period_start.isoformat()})"[:300], channel=seq.channel, program=seq.program, body="", status="draft", author_id=drafter,
                  owner_id=drafter, approver_id=seq.approver_id, created_by_id=seq.owner_id, created_at=now, updated_at=now, finding_id=await gap_link.of_run(session, run))  # fmt: skip  # an AI answers slot made from a gap links its piece to that gap
    session.add(piece)
    await session.flush()
    session.add(PieceEvent(piece_id=piece.id, kind="created", by_id=None, body=f"Started by the sequence {seq.name}", created_at=now))
    run.piece_id = piece.id
    await backlog_theme.adopt(session, seq, run, now)  # a theme typed in the idea's own words still uses that idea
    await backlog_theme.link_piece(session, run, now)  # the idea this run took now records its piece
    return piece


def theme_missing(steps: list[Step], run: Run) -> bool:
    """A run with an empty theme waits: for a theme_request step's answer, or (no such step, the content pipeline drafting) for the backlog's next idea or a typed theme. The pipeline never drafts blind; the sequence agent, which researches its own topics, still may."""
    return (any(st.kind == "theme_request" for st in steps) or needs_theme(steps)) and not (run.theme or "").strip()


def needs_theme(steps: list[Step]) -> bool:
    step = agent_step(steps)
    return step is not None and step.agent == "pipeline"


NO_TEMPLATE = "This slot's channel has no saved template (owner, persona, motion and steps), so the agent cannot start."
WAIT_FOR_THEME = f"{next_action.THEME_WAIT}: accept an idea for this channel in Backlog (Up next), or type one on this run. The agent drafts once it is in."


async def start_draft(session: AsyncSession, seq: Sequence, run: Run, steps: list[Step], now: datetime) -> str | None:
    """Queue the first call for this run. Returns why it couldn't, in plain words (the run is then left for a person), or None once queued."""
    step = agent_step(steps)
    if step is None:
        return "This sequence has no agent Draft step."
    if run.agent_state not in (None, "waiting", "failed", agent_gate.STATE):
        return "The agent already drafted this period."
    if why := await agent_binding.why_not(session, step.agent or "pipeline", bound := await agent_binding.resolve(session, seq, run), run):  # S3: bound = the agent chosen on a new-flow channel's step (None = today's agent)
        return why
    if theme_missing(steps, run):
        run.agent_state, run.agent_message = "waiting", WAIT_FOR_THEME
        return run.agent_message
    await session.execute(update(tasks).where(tasks.c.system_key.in_([service.task_key(run.id, st.id) for st in steps if st.kind == "theme_request"]), tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))  # the theme is in: its task is done (it was left open beside a theme the run already had)
    held = await session.get(Piece, run.piece_id) if run.piece_id else None
    stub = bound is not None and (bound.stub or v2_inputs.is_v2(bound.name))  # the in-CRM stub needs no motion, persona, tier or research (it never calls Studio); a v2 workflow is gated by its OWN contract below, not the old pipeline checklist
    gap = None if stub else await brief_inputs.gap_message(session, seq, held, " ".join(part for part in (run.theme, run.notes, held.title if held is not None else None) if part))
    if gap:  # the Brief agent rejects a missing motion or persona: the run waits with the reason shown, no Studio call is made, and the daily check starts it once they are set
        run.agent_state, run.agent_message = "waiting", gap
        return gap
    if not stub and (step.agent or "pipeline") == "pipeline" and (gap := await research_inputs.gap_message(session, run, held, seq.piece_kind)):  # Studio's article and comparison drafters refuse without research: the run waits and says "add research notes", no Studio call is made
        run.agent_state, run.agent_message = "waiting", gap
        return gap
    v2 = bound is not None and v2_inputs.is_v2(bound.name)  # a v2 workflow's gate is its own contract's required brief fields (named), not the old channel contract
    if gap := (v2_inputs.brief_gap(run, bound.name, seq.piece_kind, held.title if held is not None else None, seq.channel) if v2 else await agent_gate.pre_send(session, seq, run, step)) or (await v2_inputs.check_gap(session, seq, run, held) if v2 else None):  # the draft is never paid for when its check could not run; Slice 0: a new-flow channel's written contract names a missing input; the run waits, nothing is sent
        return gap
    slot = await agent_binding.slot_of(session, bound, SLOTS[step.agent or "pipeline"])
    if slot is None:  # a named agent with no slot row: a plain refusal (before any piece is made), never an exception
        run.agent_state, run.agent_message = "waiting", stage_gate.no_slot(bound)
        return run.agent_message
    piece = await ensure_piece(session, seq, run, step.user_id or seq.owner_id, now)
    studio = _queue(session, run, agent=step.agent or "pipeline", stage="draft", now=now, extra={"piece_id": str(piece.id), **(bound.extra if bound else {})}, slot=slot)  # type: ignore[arg-type]
    run.agent_state, run.agent_run_id = "queued", studio.id
    run.agent_message = f"Drafting with {LABEL[step.agent or 'pipeline']} in Studio. The draft will appear in Review and send."
    await agent_binding.settle(session, seq, run, studio, bound, now)  # S3: the stub agent answers here, inside the CRM; nothing for any other agent
    return None


async def start_due(session: AsyncSession, today: date, now: datetime) -> int:
    """For the daily sweep: start every run that was waiting for its agent, once its theme is in and its day has come."""
    started = 0
    waiting = (await session.scalars(select(Run).where(Run.agent_state == "waiting").order_by(Run.period_start).limit(20))).all()
    for run in waiting:
        seq = await seq_of(session, run)
        if seq is None and run.sequence_id is None:  # a slot with no sequence and no saved channel template: say so once, never skip it silently
            run.agent_message = NO_TEMPLATE
        if seq is None or seq.status != "approved":
            continue
        steps = await run_steps.steps_for(session, seq.id, run)  # a run's own copy (an agent step switched off there never starts a paid run)
        step = agent_step(steps)
        if step is None or run.period_start + timedelta(days=step.offset_days) > today or theme_missing(steps, run):
            continue
        if await start_draft(session, seq, run, steps, now) is None:
            started += 1
    return started


def _run_of(studio: StudioRunRecord) -> uuid.UUID | None:
    value = (studio.request or {}).get("content_run_id")
    return uuid.UUID(str(value)) if value else None


async def build(session: AsyncSession, studio: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """What Studio gets: the sequence, the period, the theme, notes and references; for the package call, the approved piece and who approved it."""
    run = await session.get(Run, _run_of(studio)) if _run_of(studio) else None
    seq = await seq_of(session, run)
    if run is None or seq is None:
        raise StudioError("That sequence run has gone since this was queued.")
    if why := await agent_spend.refuse(session, studio, run, seq, now):  # new-flow agent spend cap: no real agent call without a daily budget; settled as Needs attention, never retried
        raise StudioError(why)
    request = studio.request or {}
    payload: dict[str, Any] = {
        "run_type": RUN_TYPE, "stage": request.get("stage"), "agent": request.get("agent"), "content_run_id": str(run.id), "period_start": run.period_start.isoformat(),
        "sequence": {"name": plain_names.plain(seq.name), "channel": plain_names.plain(seq.channel), "program": plain_names.plain(seq.program), "piece_kind": seq.piece_kind, "rhythm": seq.rhythm},
        "theme": run.theme, "notes": run.notes, "references": run.references, "nothing_is_sent": True, **{k: request[k] for k in ("studio_agent", "contract_version") if k in request},
    }  # fmt: skip
    if request.get("agent") == "sequence_run":
        payload["max_drafts"] = MAX_DRAFTS
        payload.update(await guidelines.for_request(session, channel_text=seq.channel, program=seq.program))  # additive, only while the writing-guidelines switch is on
    piece = await session.get(Piece, uuid.UUID(str(request["piece_id"]))) if request.get("piece_id") else None
    steps = await run_steps.steps_for(session, seq.id, run)
    step = agent_step(steps)
    due = run.period_start + timedelta(days=step.offset_days if step else 0)
    words = " ".join(part for part in (run.theme, run.notes, piece.title if piece else None) if part)
    derived, missing = await brief_inputs.derive(session, seq, piece, words)
    if request.get("stage") not in ("package", "recheck", "research") and missing:  # the safety net behind start_draft: a run queued before the rule, or a sequence edited since, never reaches Studio blind
        raise StudioError(f"Not sent to Studio: {' '.join(missing)}")
    owner = await session.get(UserRecord, seq.owner_id) if seq.owner_id else None
    asked = {"motion_text": seq.motion, "sales_motion": derived["motion"], "persona": derived["persona"], "tier_given": derived["tier"], "tier_missing": None}
    if request.get("agent") == "pipeline":
        payload.update(await pipeline.payload(session, piece, asset_type=seq.piece_kind, channel=plain_names.plain(seq.channel), program=plain_names.plain(seq.program), theme=run.theme, request_id=str(studio.id), due_hint=due.isoformat(),
                                              requested_by=(owner.name if owner else "") or "", notes=_notes_and_references(run), **asked))
        if request.get("stage") == "draft" and (gap := await research_inputs.gap_message(session, run, piece, seq.piece_kind)):  # the safety net behind start_draft
            raise StudioError(f"Not sent to Studio: {gap.removeprefix('Not started: ')}")
        if request.get("stage") == "draft" and (gap := await agent_gate.build_gap(session, seq, payload)):  # Slice 0: the same contract check on the payload itself
            raise StudioError(gap)
        await template_inputs.add_to(session, payload, seq.channel, request.get("stage"))  # a new-flow channel's Content template (voice): optional extra input, nothing else changes
        payload.update(await research_inputs.for_run(session, run, piece, seq.piece_kind, payload.get("source_library")))  # research / competitor_research: the drafters refuse to write without them
        if refresh := await refresh_inputs.for_run(session, run, await research_inputs.idea_of(session, run), seq.piece_kind):  # a (refresh) theme: the page it replaces, so the Brief does not ask for it
            payload.update(refresh)
            payload["request"].update(refresh)
            page = refresh["existing_asset"]
            payload["registry_overlap"] = [*(payload.get("registry_overlap") or []), {"asset_id": page.get("asset_id"), "title": page.get("title") or "", "url": page.get("url"), "cluster_id": None}]  # where the Brief looks for the page a run replaces (its answer is then refresh_existing with that asset)
            line = f"Refresh existing page {page.get('url')}" + (f", asset {page['asset_id']}" if page.get("asset_id") else "") + "."
            for part in (payload, payload["request"]):
                part["notes"] = f"{part.get('notes') or ''} {line}".strip()  # and in words: the Brief reads request.notes
        for said in (payload.get("approved_facts_note"), payload.get("competitor_claims_note")):
            line = f"{said[0].upper()}{said[1:]}." if said else ""
            if line and line not in (run.agent_message or ""):
                run.agent_message = f"{(run.agent_message or '').rstrip()} {line}".strip()  # the run says which facts and competitor claims it sent
    if request.get("agent") == "sequence_run":  # the same Brief inputs and live pages as the pipeline call, in a request block and top level internal_links (additive; the sequence, theme, notes and references stay as they were)
        brief = pipeline.brief_block(request_id=str(studio.id), channel=plain_names.plain(seq.channel), program=plain_names.plain(seq.program), notes=run.notes, due_hint=due.isoformat(), requested_by=(owner.name if owner else "") or "",
                                     sales_motion=derived["motion"], motion_text=seq.motion, persona=derived["persona"], tier=derived["tier"], tier_missing=None)
        links = await internal_links.for_brief(session, channel=plain_names.plain(seq.channel), program=plain_names.plain(seq.program), hidden=await pipeline.hidden_names(session, piece, words), own_asset_id=piece.asset_id if piece is not None else None)
        payload["request"] = {"asset_type": seq.piece_kind, "channel": plain_names.plain(seq.channel), "program": plain_names.plain(seq.program), "theme": run.theme, "title": plain_names.plain(piece.title) if piece else None, **brief, "internal_links": links}
        payload["internal_links"] = payload["site_map"] = links
    if request.get("stage") == "recheck" and piece is not None:  # the Checker reads the piece as it is now; the brief, facts, sources and guidelines above are the same ones the draft's Checker step got
        from gtm.modules.content_sequences import recheck  # lazy: recheck imports this module
        payload["piece"] = recheck.piece_input(piece)
        if (kept := checker.checked_brief(piece.check_raw)):
            payload["brief"] = kept  # the Checker's C6 only warns "cannot verify" without it
    if request.get("stage") == "package" and piece is not None:
        from gtm.modules.content_sequences import package_page  # lazy: package_page reads the content package's publish settings
        payload.update(await package_page.extras(session, piece))  # cta (the demo_request destination) and, when the Framer base and slug are known, expected_page_url
        await template_inputs.add_to_package(session, payload, piece)  # a new-flow channel's byline and call-to-action link (the piece's own win)
    if request.get("stage") == "package" and piece is not None:
        from gtm.modules.content_sequences import package_page  # lazy, as above
        who = await session.get(UserRecord, piece.approved_by_id) if piece.approved_by_id else None
        payload["piece"] = {"title": plain_names.plain(piece.title), "body": piece.body, "kind": piece.kind, "channel": plain_names.plain(piece.channel)}
        if piece.kind in package_page.PAGE_KINDS and (page_slug := await package_page.page_slug(session, piece)):
            payload["piece"]["slug"] = page_slug  # the slug expected_page_url was made with: Studio's payload.slug and the tracked links' {slug} follow it
        payload["approver"] = {"id": str(piece.approved_by_id) if piece.approved_by_id else None, "name": who.name if who else None}
        payload["approved_at"] = piece.approved_at.isoformat() if piece.approved_at else None
        if piece.kind == "video":
            payload["payload_spec"] = YOUTUBE_PAYLOAD_SPEC  # Studio's Publisher shapes package.payload by this top-level spec (without it the model picks its own keys); the video is uploaded by a person, so it stays private
        elif (spec := package_spec.payload_spec(piece.kind)) is not None:
            payload["payload_spec"] = spec  # the same for a page, comparison, listing or article: the fields a Framer-ready package carries, with tracked links
        payload["utm_rules"] = package_spec.utm_rules(piece, (piece.approved_at or now).strftime("%Y%m"))  # source and medium from the kind's tracked-link defaults; Studio's Publisher builds the tracked links by them
    payload = await v2_inputs.apply(session, studio, run, seq, piece, payload)  # a named v2 workflow gets the input its contract lists (not the old 42-key payload); a missing field or too large an input is refused here, before any Studio call
    names = await pipeline.hidden_names(session, piece, " ".join(part for part in (run.theme, run.notes, piece.title if piece else None) if part))  # an anonymised customer is never named to Studio, in the draft call or the package call
    inner = payload.get("request")
    studio.request = {**(studio.request or {}), "payload_keys": sorted(payload), "request_keys": sorted(inner) if isinstance(inner, dict) else [], "client_labels": sorted(str(c.get("client")) for c in payload.get("client_permissions") or [] if isinstance(c, dict))}  # and which clients the permissions list names (the labels already sent to Studio: a stand-in for an anonymised customer, never its real name), so a refusal about a client can be read from the run  # what was sent, by KEY NAME only (never a value), so a field Studio drops can be seen in the run log
    return anonymise.scrub_deep(payload, names) if names else payload


_fallback = agent_silent.fallback  # the audit's silent exit: the reason is also a History line on the piece (agent_silent.py)


async def finish_draft(session: AsyncSession, studio: StudioRunRecord, *, status: str, output: Any, error: str | None, now: datetime, run: Run, seq: Sequence, partial: bool = False) -> None:
    steps = await run_steps.steps_for(session, seq.id, run)
    checked = None  # the pipeline Checker's verdict, kept on the piece (display only)
    if status == "succeeded" and (studio.request or {}).get("agent") == "pipeline":
        parsed = pipeline.answer(output)
        found, notes = (pipeline.draft_of(parsed) if parsed is not None and pipeline.failure(parsed) is None else ([], None))
        error = error or pipeline.failure(parsed) or (pipeline.partly(parsed) if partial else None)
        checked = checker.parse(parsed) if found else None
        v2_inputs.keep_from_answer(run, studio, parsed)  # the email drafter's subject/preheader/cta (for the Brevo packager) and the approved facts the draft used
        if checked is not None and parsed is not None and parsed.get("brief"):
            checked["brief"] = parsed["brief"]  # kept with the check so a later re-check can send the brief
        if partial:
            found, notes, checked = [], None, None  # Studio's own callback said partial: never taken as a draft
        found, notes, checked, error = await agent_gate.post_check(session, seq, parsed, found, notes, checked, error)  # Slice 0: a new-flow channel's answer must fit its contract
    else:
        found, notes = drafts_in(output) if status == "succeeded" else ([], None)
    from gtm.modules.content_sequences import redraft  # lazy: redraft.py builds on this module

    if redraft.is_redraft(studio):  # a second draft for a run already Drafted: it replaces the body of the same piece, or fails without touching the first draft
        if status != "succeeded" or not found:
            await redraft.failed(session, run, error or "The agent returned no text", now)
        else:
            await redraft.land(session, studio, run, found[0], checked, notes, now)
        return
    if status != "succeeded" or not found:
        why = error or "The agent returned no text."
        if await agent_gate.needs_attention(session, seq, run, steps, why, now, spent=((studio.usage or {}).get("agent_calls") or 0) > 0):  # Slice 0: new-flow channels show one state, "Needs attention", with Studio's reason
            return
        await _fallback(session, seq, run, steps, f"The agent couldn't draft this period ({why.rstrip('.')}). A Draft task was made for a person instead.", now)
        return
    step = agent_step(steps)
    drafter = (step.user_id if step else None) or seq.owner_id
    pieces: list[Piece] = [await ensure_piece(session, seq, run, drafter, now)]
    for _ in found[1:]:
        extra = Piece(id=uuid.uuid4(), kind=seq.piece_kind, title="", channel=seq.channel, program=seq.program, body="", status="draft", author_id=drafter, owner_id=drafter, approver_id=seq.approver_id,
                      created_by_id=seq.owner_id, created_at=now, updated_at=now)  # fmt: skip
        session.add(extra)
        pieces.append(extra)
    await session.flush()
    who, where = stage_gate.drafted_by(studio, LABEL)  # the stub says so: no Studio call
    for number, (piece, draft) in enumerate(zip(pieces, found, strict=False), start=1):
        suffix = f" (draft {number})" if len(found) > 1 else ""
        piece.title = v2_inputs.land(run, studio, piece, draft["title"] or f"{seq.name} ({run.period_start.isoformat()}){suffix}")[:300]
        piece.body, piece.updated_at = draft["body"], now
        piece.status, piece.owner_id = "draft", drafter  # author first, for every kind: nothing goes to an approver until the author sends it for review
        said = f"{author_first.DRAFT_COMMENT}{who} {where}. " + (f"{checker.short_line({'check': draft['check']})} See the Checker panel. " if draft["check"] and checker.short_line({"check": draft["check"]}) else "") + (f"Warning: {draft['warning']}. " if draft.get("warning") else "") + author_first.READ_FIRST
        session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=said.strip(), created_at=now))
        session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=f"The agent's original draft, kept here if you replace it:\n\n{draft['body']}", created_at=now))
        checker.apply(piece, checked if number == 1 else None, now, replaced=True)  # the check is about the first draft; a replaced body never keeps an older verdict
    if notes:
        run.notes = (f"{run.notes}\n\n" if run.notes else "") + f"Research notes (agent): {notes}"
    run.agent_piece_ids = [str(p.id) for p in pieces]
    await backlog_theme.adopt(session, seq, run, now)
    await backlog_theme.link_piece(session, run, now)  # B3: the idea this run took records its piece now, not at the next daily sweep
    run.agent_state = "drafted"
    await agent_silent.check_after_draft(session, studio, pieces[0], run, now)  # a real v2 draft has no check of its own: the template's Check step starts once, behind the same gates and cap
    if step is not None:  # a retry after a failure: the Draft task the failure made for a person is no longer needed once the agent's draft has landed
        await session.execute(update(tasks).where(tasks.c.system_key == service.task_key(run.id, step.id), tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))
    await service.close_pipeline_done(session, run, steps, now)  # S1: and the theme task, which the agent already used
    run.agent_message = f"Drafted by {who}: {len(pieces)} piece{'s' if len(pieces) != 1 else ''} in Review and send, with its author to read and send for review. Nothing is posted or sent."


async def start_package(session: AsyncSession, piece: Piece, now: datetime) -> None:
    """When a piece the pipeline drafted is approved, make the second call (package) with the approver set. A failure to queue never blocks the approval."""
    found = (await session.scalars(select(Run).where(Run.piece_id == piece.id, or_(Run.agent_state == "drafted", Run.agent_state.is_(None))))).all()  # drafted by the agent, or written by hand ("Write it myself": no agent state); a package already queued or made is never started twice
    run = next((r for r in found if r.agent_state == "drafted" or not r.package), None)
    if run is None:
        return await agent_silent.no_run(session, piece, now)
    by_hand = run.agent_state is None  # a hand-written piece: only a NEW-FLOW run may be packaged, never through the old pipeline branch below (no paid call for an old-flow sequence where a person drafted)
    seq, step = (tpl := await run_template.of_run(session, run)).seq, agent_step(tpl.steps)
    if seq is None or step is None or step.agent != "pipeline":
        return await stage_gate.skipped(session, run, piece, now, "this run has no agent Draft step to package from.", when=not by_hand) and None
    if await stage_gate.package_new_flow(session, seq, run, piece, now, PIPELINE_SLOT) or await stage_gate.skipped(session, run, piece, now, "this channel is not on the new flow, so a hand-written piece is not packaged by a paid call.", when=by_hand):  # a new-flow run: the stub packages locally, a real agent only through its own slot, none = the guard's text
        return
    if (why := await unavailable(session, "pipeline")) is not None:
        run.agent_message = f"Approved. Not packaged: {why.split(',')[0].lower()}."
        return
    slot = await session.get(StudioJobSlotRecord, PIPELINE_SLOT)
    studio = _queue(session, run, agent="pipeline", stage="package", now=now, extra={"piece_id": str(piece.id)}, slot=slot)  # type: ignore[arg-type]
    run.agent_state, run.agent_run_id = "package_queued", studio.id
    run.agent_message = "Approved. The pipeline is packaging it in Studio. Nothing is posted or sent."


async def finish_package(session: AsyncSession, studio: StudioRunRecord, *, status: str, output: Any, error: str | None, now: datetime, run: Run, partial: bool = False) -> None:
    piece = await session.get(Piece, run.piece_id) if run.piece_id else None
    parsed = pipeline.answer(output) if status == "succeeded" else None
    if status == "succeeded" and parsed is not None and pipeline.failure(parsed) is not None:
        status, error = "failed", pipeline.failure(parsed)
    elif status == "succeeded" and partial:
        status, error = "failed", error or "the pipeline only partly finished"
    packaged = pipeline.package_of(parsed) if parsed is not None and ("package" in parsed or "status" in parsed) else (output if isinstance(output, dict) and output and not pipeline.is_envelope(output) else None)  # a raw Studio envelope is never the package (C10)
    if status == "succeeded" and packaged:
        run.package, run.agent_state = packaged, "packaged"
        run.agent_message = "Packaged by the content pipeline after approval. The package is kept here; nothing is posted or sent."
        said = "The content pipeline packaged this piece after approval. Nothing was posted or sent."
    else:
        run.agent_state = "package_failed"
        error = error or ""
        if (more := pipeline.package_reasons(parsed)) and more not in error:
            error = f"{error.rstrip('.')}: {more}" if error else more  # the Publisher's own words (a blocked reason, its open questions) when Studio sent them inside the package
        run.agent_message = f"The approved piece could not be packaged ({(error or 'Studio sent back nothing').rstrip('.')}). It is still approved and ready to post by hand."
        said = run.agent_message
    if piece is not None:
        session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=said, created_at=now))


async def finish(session: AsyncSession, studio: StudioRunRecord, *, status: str, output: Any, error: str | None, now: datetime, partial: bool = False) -> None:
    """Take in what Studio answered, once (the run is stamped), into pieces in Review and send; a failure is shown in words and leaves a task for a person."""
    studio.status, studio.ended_at, studio.error = status, now, error
    if studio.ingested_at is not None:
        return
    studio.ingested_at = now
    run = await session.get(Run, _run_of(studio)) if _run_of(studio) else None
    seq = await seq_of(session, run)
    if run is not None and seq is None and run.sequence_id is None:  # a paid answer for a slot whose channel has no template: shown, never discarded
        run.agent_state, run.agent_message = agent_gate.STATE, f"Needs attention: {NO_TEMPLATE} The answer came back but there is nothing to land it in. Nothing was retried or spent."
        return
    if run is None or seq is None:
        return
    if (studio.request or {}).get("stage") == "research":  # the slot's research: a keyword set, themes and sources for the Plan (never a piece)
        from gtm.modules.content_plan import research_agent  # lazy: content_plan imports this package

        return await research_agent.finish(session, studio, status=status, output=output, error=error, now=now)
    if (studio.request or {}).get("stage") == "recheck":
        from gtm.modules.content_sequences import recheck  # lazy: recheck imports this module

        await recheck.finish_recheck(session, studio, status=status, output=output, error=error, now=now, partial=partial)
        return
    if (studio.request or {}).get("stage") == "package":
        await finish_package(session, studio, status=status, output=output, error=error, now=now, run=run, partial=partial)
    else:
        await finish_draft(session, studio, status=status, output=output, error=error, now=now, run=run, seq=seq, partial=partial)


def task_note(step: Step) -> str | None:
    return "Agent drafting is switched off, so this Draft step is for a person to write." if step.kind == "agent" and step.agent else None



async def recheck_before_review(session: AsyncSession, piece: Piece, now: datetime) -> None:
    """Send for review: the Checker reads an edited draft once more (see recheck)."""
    from gtm.modules.content_sequences import recheck  # lazy: recheck imports this module

    await recheck.before_review(session, piece, now)
