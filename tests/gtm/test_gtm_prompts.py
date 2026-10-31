"""Settings → Prompts: how the team's text gets written, and it reaching whatever writes it, Studio or Zippy."""
from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

from gtm.modules.assistant import prompt as assistant_prompt
from gtm.modules.outreach import drafter
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prompts import service
from gtm.modules.prompts.schemas import PromptChange
from gtm.modules.prompts.vocabulary import EMAIL_NEW, EMAIL_REPLY, LINKEDIN_CONNECT, LINKEDIN_MESSAGE, PROMPTS, SIGNAL_TOUCH, VOICE
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sourcing import runs
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio
from tests.gtm.test_gtm_outreach import drafter_scene, soon

_d = OutreachDraftRecord


async def actor_of(session, role: str = "admin") -> Actor:
    user = await make_user(session, role=role, name="Ada Rep", email=f"ada.{uuid.uuid4().hex[:6]}@beacon.li")
    return Actor(user_id=user, email="ada@beacon.li", name="Ada Rep", role=role)


def change(instructions: str = "Sound like a person", samples: list[str] | None = None) -> PromptChange:
    return PromptChange(instructions=instructions, samples=samples or [])


async def test_every_prompt_starts_from_its_default_and_keeps_what_someone_writes(db_session):
    admin = await actor_of(db_session)
    first = await service.overview(db_session, admin)
    assert [view.key for view in first.prompts] == list(PROMPTS) and first.can_edit is True and not any(view.edited for view in first.prompts)
    assert all(view.instructions == PROMPTS[view.key].default and view.samples == [] for view in first.prompts)

    saved = await service.save(db_session, admin, LINKEDIN_CONNECT, change("  Sound like a person  ", ["Hi Dana", "   ", " Hello Sam "]), utc_now_naive())
    view = next(item for item in saved.prompts if item.key == LINKEDIN_CONNECT)
    assert view.instructions == "Sound like a person" and view.samples == ["Hi Dana", "Hello Sam"] and view.edited and view.updated_by.name == "Ada Rep" and view.updated_at is not None
    assert view.default_instructions == PROMPTS[LINKEDIN_CONNECT].default
    assert not next(item for item in saved.prompts if item.key == VOICE).edited

    again = await service.save(db_session, admin, LINKEDIN_CONNECT, change("Warmer"), utc_now_naive())
    assert next(item for item in again.prompts if item.key == LINKEDIN_CONNECT).samples == []

    back = await service.reset(db_session, admin, LINKEDIN_CONNECT)
    restored = next(item for item in back.prompts if item.key == LINKEDIN_CONNECT)
    assert restored.instructions == PROMPTS[LINKEDIN_CONNECT].default and not restored.edited and restored.updated_by is None
    await service.reset(db_session, admin, LINKEDIN_CONNECT)


async def test_only_someone_who_manages_sequences_changes_prompts(db_session):
    rep = await actor_of(db_session, role="sdr")
    assert (await service.overview(db_session, rep)).can_edit is False
    with pytest.raises(Forbidden):
        await service.save(db_session, rep, VOICE, change(), utc_now_naive())
    with pytest.raises(Forbidden):
        await service.reset(db_session, rep, VOICE)


async def test_a_prompt_has_to_say_something_and_exist(db_session):
    admin = await actor_of(db_session)
    with pytest.raises(NotFound):
        await service.save(db_session, admin, "fax_cover", change(), utc_now_naive())
    with pytest.raises(Unprocessable, match="reset"):
        await service.save(db_session, admin, VOICE, change("   "), utc_now_naive())
    with pytest.raises(Unprocessable, match="under"):
        await service.save(db_session, admin, EMAIL_NEW, change("Fine", ["x" * 2001]), utc_now_naive())


async def test_the_api_serves_prompts_and_refuses_too_many_samples(api, db_session):
    headers = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    assert (await api.get("/api/v2/prompts", headers=headers)).json()["max_samples"] == 5
    saved = await api.put(f"/api/v2/prompts/{EMAIL_NEW}", json={"instructions": "Short", "samples": ["One"]}, headers=headers)
    assert saved.status_code == 200 and next(item for item in saved.json()["prompts"] if item["key"] == EMAIL_NEW)["samples"] == ["One"]
    assert (await api.put(f"/api/v2/prompts/{EMAIL_NEW}", json={"instructions": "Short", "samples": ["x"] * 6}, headers=headers)).status_code == 422
    assert (await api.delete(f"/api/v2/prompts/{EMAIL_NEW}", headers=headers)).status_code == 200


@pytest.mark.parametrize(
    ("fields", "key"),
    [
        ({"channel": "email", "thread": "new"}, EMAIL_NEW),
        ({"channel": "email", "thread": "reply"}, EMAIL_REPLY),
        ({"channel": "linkedin_connect", "thread": None}, LINKEDIN_CONNECT),
        ({"channel": "linkedin_message", "thread": None}, LINKEDIN_MESSAGE),
        ({"channel": "linkedin_message", "thread": None, "run_id": None}, SIGNAL_TOUCH),
    ],
)
def test_each_draft_follows_the_prompt_for_its_kind(fields: dict[str, Any], key: str):
    assert drafter.prompt_key(_d(**{"run_id": uuid.uuid4(), **fields})) == key


async def test_studio_gets_the_teams_prompt_with_every_draft(db_session, monkeypatch):
    studio = FakeStudio()
    _rep, _contact, draft = await drafter_scene(db_session)
    admin = await actor_of(db_session)
    await service.save(db_session, admin, VOICE, change("Sound like a neighbour"), utc_now_naive())
    await service.save(db_session, admin, EMAIL_NEW, change("Keep it to 50 words", ["Hi Dana, saw your talk."]), utc_now_naive())
    enrollment = await db_session.get(EnrollmentRecord, draft.enrollment_id)
    sequence = await db_session.get(SequenceRecord, enrollment.sequence_id)
    sequence.settings = {**(sequence.settings or {}), "general_prompt": "These are all ex-customers"}
    await db_session.commit()

    monkeypatch.setattr(runs, "schedule_allowed", lambda: True)
    assert await drafter.plan(db_session, soon(), allowed=True) == 1
    await runs.tick(db_session, studio, soon())
    item = json.loads(studio.started[-1][1]["data"])["items"][0]
    brief = item["team_prompt"]
    assert item["prompt_key"] == EMAIL_NEW and "general_prompt" not in item
    assert brief.index("Sound like a neighbour") < brief.index("Keep it to 50 words") < brief.index("Hi Dana, saw your talk.") < brief.index("These are all ex-customers")
    assert "don't copy" in brief


def test_a_blank_campaign_prompt_adds_nothing():
    voice, kind = service.Prompt("Voice"), service.Prompt("Kind", ["Sample"])
    assert service.compose(voice, kind, template="  ").count("\n\n") == service.compose(voice, kind).count("\n\n")
    assert "Sample" in service.compose(voice, kind) and "Example 1" in service.compose(voice, kind)
    assert service.compose(voice, service.Prompt("Kind")) == "Voice\n\nKind"


async def test_zippy_works_from_the_same_prompts(db_session):
    admin = await actor_of(db_session)
    await service.save(db_session, admin, VOICE, change("Sound like a neighbour"), utc_now_naive())
    await service.save(db_session, admin, LINKEDIN_CONNECT, change("Mention their last post", ["Loved your post on onboarding."]), utc_now_naive())
    guide = await service.writing_guide(db_session)
    assert "Sound like a neighbour" in guide and "Mention their last post" in guide and "Loved your post on onboarding." in guide and PROMPTS[EMAIL_NEW].default in guide
    assert PROMPTS[SIGNAL_TOUCH].default not in guide

    blocks = assistant_prompt.system(None, "Team notes", None, guide)
    assert len(blocks) == 2 and blocks[-1]["cache_control"]["type"] == "ephemeral" and "Team notes" in blocks[-1]["text"] and "Sound like a neighbour" in blocks[-1]["text"]
    alone = assistant_prompt.system(None, None, None, guide)
    assert len(alone) == 2 and alone[-1]["text"].startswith("How this team writes")
    assert len(assistant_prompt.system(None, None, None)) == 1
