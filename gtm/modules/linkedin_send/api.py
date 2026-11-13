"""Settings → Watchtower, My day's nudge and the prospect page. Watchtower's own routes are under /api/v1."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Response, status

from gtm.modules.linkedin_send import card, catch_up, health, intake_export, loop, settings as send_settings, suggestions, typed, views
from gtm.modules.linkedin_send.loop_schemas import Expectation, ExpectationAcked, ExpectationCreate, ExpectationState
from gtm.modules.linkedin_send.schemas import SendForContact, SendForMe, SendLimits, SendOverview, SendRepChange, SendTyped, SentTyped, WatchtowerCard
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/linkedin-send", tags=["linkedin-send"])


def _require_set_up(actor: Actor) -> None:
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up LinkedIn sending isn't part of your role.")


async def _overview(session: DbSession, actor: Actor) -> SendOverview:
    return await views.overview(session, can_edit=actor.can("manage_sourcing"), now=utc_now_naive())


@router.get("/catch-up", response_model=catch_up.LinkedinCatchUp)
async def get_linkedin_catch_up(session: DbSession, actor: CurrentActor) -> catch_up.LinkedinCatchUp:
    """What the rep's Watchtower 0.3.9 has read so far: counts and times only, no message text and no unmatched people."""
    return await catch_up.status(session, actor.user_id, utc_now_naive())


@router.get("/catch-up/open", response_model=catch_up.OpenSteps)
async def get_linkedin_catch_up_open(session: DbSession, actor: CurrentActor) -> catch_up.OpenSteps:
    """The rep's LinkedIn steps Watchtower hasn't confirmed: marked sent, opened, or approved and not yet sent."""
    return await catch_up.open_steps(session, actor.user_id)


@router.post("/catch-up/{step_id}/mark-sent", status_code=status.HTTP_204_NO_CONTENT)
async def mark_linkedin_catch_up_sent(step_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """The rep says they sent it: done on their word and logged as such, and the campaign moves on."""
    await catch_up.mark_sent(session, actor.user_id, step_id, actor.name, utc_now_naive())


@router.post("/catch-up/{step_id}/redo", status_code=status.HTTP_204_NO_CONTENT)
async def redo_linkedin_catch_up(step_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """Put the step back as it was before Mark sent or Open link."""
    await catch_up.redo(session, actor.user_id, step_id, utc_now_naive())


@router.get("/suggestions", response_model=suggestions.Suggestions)
async def get_linkedin_suggestions(session: DbSession, actor: CurrentActor) -> suggestions.Suggestions:
    """"Is this them?": the rep's own pending suggestions, by the CRM person's name and company and what was seen. Each carries what Watchtower read (kept only while the question is open) and the CRM person."""
    return await suggestions.pending(session, actor.user_id)


@router.post("/suggestions/{suggestion_id}/answer", status_code=status.HTTP_204_NO_CONTENT)
async def answer_linkedin_suggestion(suggestion_id: uuid.UUID, body: suggestions.SuggestionAnswer, session: DbSession, actor: CurrentActor) -> None:
    """Yes saves the address and settles the step the read proves; No is final for that pair. A rep can answer only their own."""
    await suggestions.answer(session, actor.user_id, suggestion_id, body.answer, utc_now_naive())


@router.get("/settings", response_model=SendOverview)
async def get_linkedin_send_settings(session: DbSession, actor: CurrentActor) -> SendOverview:
    _require_set_up(actor)
    return await _overview(session, actor)


@router.put("/settings", response_model=SendOverview)
async def save_linkedin_send_settings(body: SendLimits, session: DbSession, actor: CurrentActor) -> SendOverview:
    """The kill switch and the limits. Turning it off stops every rep at their next poll."""
    _require_set_up(actor)
    now = utc_now_naive()
    row = await send_settings.row_of(session)
    before = send_settings.limits_in(row.settings)
    change = send_settings.checked(body.model_dump())
    if any(before.get(key) != change.get(key) for key in send_settings.DOWNLOAD_KEYS):
        # Who last changed what reps download, and when (spec 42.4).
        change |= {"download_saved_by": str(actor.user_id), "download_saved_at": now.isoformat()}
    row.settings = {**(row.settings or {}), **change}
    row.updated_by_id, row.updated_at = actor.user_id, now
    await session.commit()
    return await _overview(session, actor)


@router.patch("/people/{user_id}", response_model=SendOverview)
async def save_linkedin_send_person(user_id: uuid.UUID, body: SendRepChange, session: DbSession, actor: CurrentActor) -> SendOverview:
    _require_set_up(actor)
    await views.save_rep(session, user_id, body.enabled, body.mode, utc_now_naive(), timezone_set=body.timezone_set, sets_zone="timezone_set" in body.model_fields_set)
    return await _overview(session, actor)


@router.post("/people/{user_id}/resume", response_model=SendOverview)
async def resume_linkedin_send_person(user_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SendOverview:
    """End a pause early, once someone has looked at what LinkedIn said."""
    _require_set_up(actor)
    await health.resume(session, user_id, utc_now_naive(), by=actor.name or "an admin")
    await session.commit()
    return await _overview(session, actor)


@router.get("/me", response_model=SendForMe)
async def get_my_linkedin_send(session: DbSession, actor: CurrentActor) -> SendForMe:
    return await views.for_me(session, actor.user_id, utc_now_naive())


@router.get("/card", response_model=WatchtowerCard)
async def get_my_watchtower_card(session: DbSession, actor: CurrentActor) -> WatchtowerCard:
    """For anyone, on Settings → Connections."""
    return await card.card_for(session, actor.user_id, utc_now_naive())


@router.post("/download-trouble", status_code=204)
async def report_watchtower_download_trouble(session: DbSession, actor: CurrentActor) -> None:
    """The download didn't start. Admins get one bell per file."""
    await card.download_trouble(session, actor.user_id, utc_now_naive())


@router.get("/contacts/{contact_id}", response_model=SendForContact)
async def get_contact_linkedin_send(contact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SendForContact:
    return await views.for_contact(session, contact_id)


@router.post("/contacts/{contact_id}/send", response_model=SentTyped)
async def send_typed_linkedin(contact_id: uuid.UUID, body: SendTyped, session: DbSession, actor: CurrentActor) -> SentTyped:
    """Watchtower sends these words from the rep's own LinkedIn, in their working hours and inside their limits."""
    item = await typed.send(session, actor.user_id, contact_id, body.kind, body.text, utc_now_naive())
    await session.commit()
    return SentTyped(id=item.id, note=typed.WAITING)


@router.get("/intake-log/export", include_in_schema=False)
async def export_intake_log(session: DbSession, actor: CurrentActor, date_from: date, date_to: date, rep_id: uuid.UUID | None = None) -> Response:
    """Admins only: what Watchtower posted and what the CRM made of each row, live and archived, as a CSV. At most 62 days, one rep or all."""
    _require_set_up(actor)
    body = await intake_export.build(session, rep_id, date_from, date_to)
    return Response(body, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="watchtower-intake-{date_from}-{date_to}.csv"'})


@router.post("/expectations", response_model=Expectation)
async def make_linkedin_expectation(body: ExpectationCreate, session: DbSession, actor: CurrentActor) -> Expectation:
    """The closed loop: the page is about to hand this LinkedIn step to the rep and tells Watchtower. The rep's own open step only; the live expectation if there is one."""
    return await loop.create(session, actor.user_id, body.draft_id, utc_now_naive())


@router.post("/expectations/{expectation_id}/sent", status_code=status.HTTP_204_NO_CONTENT)
async def linkedin_expectation_sent(expectation_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    """The page posted the message to the extension."""
    await loop.posted(session, actor.user_id, expectation_id, utc_now_naive())


@router.post("/expectations/{expectation_id}/acked", response_model=ExpectationState)
async def linkedin_expectation_acked(expectation_id: uuid.UUID, body: ExpectationAcked, session: DbSession, actor: CurrentActor) -> ExpectationState:
    """The extension answered the page within 2 seconds."""
    return await loop.acked(session, actor.user_id, expectation_id, body, utc_now_naive())


@router.post("/expectations/{expectation_id}/unreachable", response_model=ExpectationState)
async def linkedin_expectation_unreachable(expectation_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ExpectationState:
    """No answer from the extension in 2 seconds: the step still settles by Watchtower's other reads."""
    return await loop.unreachable(session, actor.user_id, expectation_id, utc_now_naive())
