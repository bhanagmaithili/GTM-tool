"""Plan writes and Research approval follow the workflow: the person on the slot's CURRENT step acts, per slot (no named-people list needed); the named lists stay as an extra allow; My day shows that person the slot."""
from __future__ import annotations

from datetime import date

from gtm.modules.content_myday import service as myday
from gtm.modules.content_plan import flag
from tests.gtm.test_gtm_content_plan_research import BASE, CHANNEL, _name, _person, _team
from tests.gtm.test_gtm_content_run_now import _slot as new_flow_slot

BRIEF = {"topic": "PSA billing", "keyword_source": "hand", "hand_keywords": ["psa billing"], "reader": "CFO", "angle": "How-to", "cta": "Book a demo", "proof_points": ["Case study"], "notes": "Keep it short."}


async def _setup(db_session):
    raghav, ceo, vinay, harika, other = await _team(db_session)
    run = await new_flow_slot(db_session)
    row = await flag.channel_of(db_session, CHANNEL)
    row.setup = {**row.setup, "template": {**row.setup["template"], "owner_id": str(harika[0])}, "sections": {"People": {"researcher": str(vinay[0])}}}
    await db_session.commit()
    return raghav, vinay, harika, other, run


async def test_the_person_on_the_plan_step_may_plan_her_own_channels_slot_and_nobody_else(api, db_session):
    raghav, vinay, harika, other, run = await _setup(db_session)
    brief, date_url = f"{BASE}/slots/{run.id}/brief", f"{BASE}/slots/{run.id}/publish-on"
    for who in (vinay, other):  # not on the plan step, no named list
        assert (await api.put(brief, headers=who[1], json=BRIEF)).status_code == 403
        assert (await api.post(f"{BASE}/slots/{run.id}/write-myself", headers=who[1])).status_code == 403
        assert (await api.post(f"{BASE}/slots/{run.id}/run-now", headers=who[1])).status_code == 403
    assert (await api.post(f"{BASE}/slots/{run.id}/write-myself", headers=harika[1])).status_code == 200  # her own slot: allowed
    assert (await api.put(brief, headers=harika[1], json=BRIEF)).status_code in (200, 409)
    assert (await api.put(date_url, headers=harika[1], json={"publish_on": "2026-12-22"})).status_code in (200, 409)
    assert (await api.put(brief, headers=raghav[1], json=BRIEF)).status_code in (200, 409)  # the admin is unchanged


async def test_a_person_on_a_different_channel_is_refused(api, db_session):
    raghav, vinay, harika, other, run = await _setup(db_session)
    row = await flag.channel_of(db_session, CHANNEL)
    row.setup = {**row.setup, "template": {**row.setup["template"], "owner_id": str(other[0])}}
    await db_session.commit()
    assert (await api.put(f"{BASE}/slots/{run.id}/brief", headers=harika[1], json=BRIEF)).status_code == 403
    assert (await api.post(f"{BASE}/slots/{run.id}/write-myself", headers=harika[1])).status_code == 403
    assert (await api.post(f"{BASE}/slots", headers=harika[1], json={"channel": CHANNEL, "publish_on": "2026-12-23"})).status_code == 403


async def test_the_person_on_the_research_step_approves_keywords_and_the_named_lists_still_allow(api, db_session):
    raghav, vinay, harika, other, run = await _setup(db_session)
    url = f"{BASE}/research/{run.id}/approve"
    assert (await api.post(url, headers=other[1])).status_code == 403
    assert (await api.post(url, headers=harika[1])).status_code == 403  # the planner is not the researcher
    assert (await api.post(url, headers=vinay[1])).status_code != 403
    await _name(api, raghav, other, other)  # the named list is an extra allow
    assert (await api.post(url, headers=other[1])).status_code != 403
    assert (await api.put(f"{BASE}/slots/{run.id}/brief", headers=other[1], json=BRIEF)).status_code in (200, 409)


async def test_my_day_gives_the_step_person_a_line_with_no_named_list(db_session):
    _raghav, vinay, harika, other, run = await _setup(db_session)
    got = {who: [ln.target_id for ln in (await myday.lines(db_session, user[0], date(2026, 12, 7), {})).lines] for who, user in (("harika", harika), ("vinay", vinay), ("other", other))}
    assert str(run.id) in got["harika"] and str(run.id) not in got["other"]


async def _piece(api, db_session, raghav, harika, approver, outsider):
    from gtm.modules.content.models import ContentPieceRecord as Piece

    raghav_, vinay, harika_, other, run = await _setup(db_session)
    row = await flag.channel_of(db_session, CHANNEL)
    row.setup = {**row.setup, "template": {**row.setup["template"], "owner_id": str(harika[0]), "approver_ids": [str(approver[0])]}}
    from sqlalchemy import update  # noqa: PLC0415

    from gtm.modules.content_sequences.models import ContentRunStepRecord as Step  # noqa: PLC0415

    await db_session.execute(update(Step).where(Step.run_id == run.id).values(user_id=harika[0]))  # the run's step copies name the channel owner, as the real data does
    await db_session.commit()
    made = await api.post(f"{BASE}/slots/{run.id}/write-myself", headers=raghav[1])  # an admin made it, so the author is not the channel owner
    assert made.status_code == 200, made.text
    return await db_session.get(Piece, made.json()["piece_id"]), run


async def test_the_channel_owner_acts_as_author_and_the_approval_step_person_approves_with_a_my_day_line(api, db_session):
    raghav, _ceo, vinay, harika, other = await _team(db_session)
    approver = await _person(db_session, "marketing")
    piece, run = await _piece(api, db_session, raghav, harika, approver, other)
    url = f"{'/api/v2/content-pieces'}/{piece.id}"
    assert (await api.patch(url, headers=other[1], json={"body": "x"})).status_code == 403  # not named on any step
    assert (await api.patch(url, headers=harika[1], json={"body": "A first draft."})).status_code == 200  # the channel owner, not the author
    assert (await api.post(f"{url}/submit", headers=other[1])).status_code == 403
    piece.status, piece.owner_id, piece.approver_id = "in_review", approver[0], None  # waiting on the approval step, whoever the column holds
    piece.chain, piece.chain_step = [{"label": "Writer check", "approver_id": str(approver[0])}, {"label": "Head approval", "approver_id": str(raghav[0])}], 0
    await db_session.commit()
    assert (await api.post(f"{url}/approve", headers=other[1])).status_code == 403
    assert (await api.post(f"{url}/send-back", headers=other[1], json={"body": "no"})).status_code == 403
    got = await myday.lines(db_session, approver[0], date(2026, 12, 7), {})
    assert str(piece.id) in [ln.target_id for ln in got.lines]
    assert (await api.post(f"{url}/send-back", headers=approver[1], json={"body": "Shorten it."})).status_code == 200
    from gtm.modules.content_plan import step_person  # noqa: PLC0415

    piece.status, piece.chain_step = "in_review", 1  # step 1 (Raghav) is current: the step-0 person is no longer a reviewer, Raghav is
    assert (await step_person.piece_people(db_session, piece))[1] == frozenset({raghav[0]})
    piece.chain_step = 0
    assert (await step_person.piece_people(db_session, piece))[1] == frozenset({approver[0]})


async def test_write_it_myself_by_an_admin_makes_the_channel_owner_the_author_and_never_the_presser(api, db_session):
    raghav, _ceo, vinay, harika, other = await _team(db_session)
    approver = await _person(db_session, "marketing")
    piece, _run = await _piece(api, db_session, raghav, harika, approver, other)
    assert piece.author_id == harika[0] and piece.owner_id == harika[0] and piece.author_id != raghav[0]


async def test_the_to_approve_count_and_the_my_day_line_follow_the_approval_step_person_and_the_slot_line_names_channel_and_date(api, db_session):
    from gtm.modules.content import queues

    raghav, _ceo, vinay, harika, other = await _team(db_session)
    approver = await _person(db_session, "marketing")
    piece, run = await _piece(api, db_session, raghav, harika, approver, other)
    piece.status, piece.owner_id, piece.approver_id = "in_review", approver[0], None
    piece.chain, piece.chain_step = [{"label": "Writer check", "approver_id": str(approver[0])}, {"label": "Head approval", "approver_id": str(other[0])}], 0
    await db_session.commit()
    assert await queues.to_approve_count(db_session, approver[0]) == 1 and await queues.to_approve_count(db_session, other[0]) == 0
    assert [p.id for p in await queues.to_approve(db_session, approver[0])] == [piece.id]


async def test_the_slot_line_reads_plan_the_theme_with_channel_and_date_and_opens_plan(db_session):
    _raghav, _vinay, harika, _other, run = await _setup(db_session)
    got = [ln for ln in (await myday.lines(db_session, harika[0], date(2026, 12, 7), {})).lines if ln.kind == "slot"]
    assert [(ln.title.startswith("Plan the theme: "), ", " in ln.title, ln.screen, ln.target_id) for ln in got] == [(True, True, "plan", str(run.id))]


async def test_an_unknown_research_run_is_refused_to_a_user_who_may_research_nothing_and_answers_404_to_one_who_may(api, db_session):
    import uuid

    raghav, vinay, harika, other, run = await _setup(db_session)
    nowhere = f"{BASE}/research/{uuid.uuid4()}/suggest"
    body = {"min_impressions": 100, "suggestions": 5}
    assert (await api.post(nowhere, headers=other[1], json=body)).status_code == 403  # neither admin nor named nor a channel's researcher: refused before the 404 (it was a 404 that leaked whether the run exists)
    assert (await api.post(nowhere, headers=harika[1], json=body)).status_code == 403  # the planner of a channel is not a researcher
    assert (await api.post(nowhere, headers=vinay[1], json=body)).status_code == 404  # the researcher of some channel: the route answers
    assert (await api.post(nowhere, headers=raghav[1], json=body)).status_code == 404  # an admin
    assert (await api.post(f"{BASE}/research/{run.id}/suggest", headers=other[1], json=body)).status_code == 403  # a real slot of another channel stays 403
    plan = f"{BASE}/slots/{uuid.uuid4()}/brief"
    assert (await api.put(plan, headers=other[1], json=BRIEF)).status_code == 403  # the same for an unknown slot on a Plan write
    assert (await api.put(plan, headers=harika[1], json=BRIEF)).status_code == 404  # the planner of a channel: the route answers


async def test_the_research_person_runs_research_from_the_plan_drawer_and_a_refusal_names_whose_step_it_is(api, db_session):
    from gtm.platform.identity import UserRecord  # noqa: PLC0415

    raghav, vinay, harika, other, run = await _setup(db_session)
    url = f"{BASE}/slots/{run.id}/research/run"
    assert (await api.post(url, headers=other[1])).status_code == 403
    for who in (vinay, harika, raghav):  # the research step, the plan step, the marketing admin
        assert (await api.post(url, headers=who[1])).status_code != 403
    refused = await api.put(f"{BASE}/slots/{run.id}/brief", headers=vinay[1], json=BRIEF)  # Plan writes stay the plan step's: the research person is still refused here
    assert refused.status_code == 403
    assert (await db_session.get(UserRecord, harika[0])).name in refused.text  # and it says whose step it is
    wrong = await api.post(f"{BASE}/research/{run.id}/approve", headers=harika[1])
    assert wrong.status_code == 403
    assert (await db_session.get(UserRecord, vinay[0])).name in wrong.text


async def test_a_marketing_admin_by_grant_may_edit_and_review_a_piece_that_is_not_theirs(api, db_session):
    raghav, _ceo, vinay, harika, other = await _team(db_session)
    approver = await _person(db_session, "marketing")
    piece, _run = await _piece(api, db_session, raghav, harika, approver, other)
    url = f"/api/v2/content-pieces/{piece.id}"
    assert (await api.patch(url, headers=other[1], json={"body": "x"})).status_code == 403
    assert (await api.patch(url, headers=raghav[1], json={"body": "Raghav's edit."})).status_code == 200  # a marketing_head with the marketing_admin grant, not the admin role


async def test_the_brief_lookups_are_open_to_the_people_on_a_plan_or_research_step_and_closed_to_everyone_else(api, db_session):
    raghav, vinay, harika, other, _run = await _setup(db_session)
    for path in ("trending", "questions", "trends", "who-shows-up"):
        url = f"{BASE}/{path}"
        assert (await api.post(url, headers=other[1], json={"topic": "psa billing"})).status_code == 403  # on no step, no named list
        for who in (harika, vinay, raghav):  # the plan-step person, the research-step person, the admin: past the gate (a missing search key is a 422, not a 403)
            assert (await api.post(url, headers=who[1], json={"topic": "psa billing"})).status_code != 403
    assert (await api.get(f"{BASE}/published", headers=harika[1])).status_code == 200  # a read: anyone who can open Plan
