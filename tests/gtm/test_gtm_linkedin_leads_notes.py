"""The lead forms card says what it found, in plain words; the dry run can look 1, 7 or 30 days back and counts even while the switch is off; test leads are never added."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from gtm.modules.intake import automation, linkedin_pull
from gtm.modules.intake.linkedin_pull import FakeClient, FormInfo, FormResponse
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.tool_sync import linkedin_leads_spec as spec_mod
from gtm.modules.tool_sync import linkedin_leads_cursor as cursor_mod
from gtm.modules.tool_sync import pull_window, service
from gtm.platform.errors import Unprocessable

SINCE = datetime(2026, 11, 13, tzinfo=UTC)


def _client():
    forms = [FormInfo(id=f"f{i}", name=f"Form {i}", campaign="C") for i in range(1, 8)]
    resp = {f"f{i}": [FormResponse(id=f"r{i}{j}", submitted_at="2026-11-16", answers={"Email": f"p{i}{j}@notes-{i}.test", "First name": "P", "Company": f"Notes {i}"}) for j in range(i)] for i in range(1, 8)}
    resp["f1"].append(FormResponse(id="t1", answers={"Email": "test@notes.test"}, test=True))
    return FakeClient(forms, resp)


async def test_switch_off_dry_run_counts_and_says_so_and_adds_nothing(db_session):
    token = pull_window.IS_DRY.set(True)
    try:
        got = await spec_mod._pull(db_session, _client(), SINCE.date())
    finally:
        pull_window.IS_DRY.reset(token)
    text = " ".join(got["notes"])
    assert "since 13 Nov 2026 00:00 UTC" in text and "No start point is set yet" in text and "Switch off: 'Pull LinkedIn lead form leads'" in text
    assert "7 lead forms read, 28 responses in that time: 28 would become leads" in text and "0 refused" in text and "1 test lead" in text
    assert "and 2 more forms" in text and text.count(" response") >= 5
    assert (await db_session.scalars(select(Lead).where(Lead.channel.like("linkedin_ads:%")))).all() == []


async def test_real_run_with_the_switch_off_reads_nothing(db_session):
    await cursor_mod.write(db_session, datetime(2026, 11, 1, tzinfo=UTC))
    got = await spec_mod._pull(db_session, _client(), SINCE.date())
    assert got["pull_switch_off"] == 1 and "a run adds nothing" in " ".join(got["notes"]) and "forms" not in got


async def test_on_says_new_versus_already_in_the_inbox_and_skips_tests(db_session):
    cfg = await automation.load(db_session)
    cfg.linkedin_pull_on = True
    await cursor_mod.write(db_session, datetime(2026, 11, 1, tzinfo=UTC))
    await db_session.commit()
    first = await spec_mod._pull(db_session, _client(), SINCE.date())
    assert first["leads_new"] == 28 and "28 became leads" in " ".join(first["notes"])
    await db_session.commit()
    again = await spec_mod._pull(db_session, _client(), SINCE.date())
    assert again["leads_new"] == 0 and "0 became leads, 28 already in the inbox (including any uploaded from the lead form CSV)" in " ".join(again["notes"])
    assert (await db_session.scalars(select(Lead).where(Lead.email == "test@notes.test"))).all() == []


def test_dry_period_only_accepts_the_offered_windows():
    today = datetime.now(UTC).date()
    spec = service.spec_of("linkedin_leads")
    assert pull_window.dry_period(spec, today, None, today - timedelta(days=1)) == today - timedelta(days=1)
    assert pull_window.dry_period(spec, today, 30, today) == today - timedelta(days=30)
    with pytest.raises(Unprocessable):
        pull_window.dry_period(spec, today, 5, today)
    assert pull_window.dry_period(service.spec_of("linkedin_ads"), today, 30, today - timedelta(days=1)) == today - timedelta(days=1)


def test_recorded_notes_stay_apart_from_the_numbers():
    kept = pull_window.kept({"leads_new": 2.0, "forms": 3.0, "written": 1.0}, ["Looks at x."])
    assert kept == {"leads_new": 2.0, "forms": 3.0, "notes": ["Looks at x."]}
    assert pull_window.run_fields(kept) == {"counts": {"leads_new": 2.0, "forms": 3.0}, "notes": ["Looks at x."]}
    assert pull_window.run_fields(None) == {"counts": {}, "notes": []}


# ---- the real client: answers keyed by question id, the form's own definition, and every page ----

import httpx  # noqa: E402

from gtm.integrations.linkedin_leads import LinkedInLeads  # noqa: E402

FORM_ID = 6755260984438374400


def _definition():
    q = lambda i, field, text: {"questionId": i, "predefinedField": field, "question": {"localized": {"en_US": text}}, "questionDetails": {"textQuestionDetails": {}}}  # noqa: E731
    return {"id": FORM_ID, "name": "BigBook", "content": {"questions": [
        q(10548, "FIRST_NAME", "First Name"), q(10540, "LAST_NAME", "Last Name"), q(9244, "EMAIL", "Email Address"), q(9252, "JOB_TITLE", "Job title"), q(9236, "COMPANY_NAME", "Company name"),
        {"questionId": 77, "label": "Team size", "question": {"localized": {"en_US": "How big is your team?"}}, "questionDetails": {"multipleChoiceQuestionDetails": {"options": [{"id": 1, "text": {"localized": {"en_US": "1-10"}}}, {"id": 2, "text": {"localized": {"en_US": "11-50"}}}]}}},
    ]}}


def _response(n: int, *, email: bool = True, test: bool = False, bare: bool = False):
    answers = [{"questionId": 10548, "answerDetails": {"textQuestionAnswer": {"answer": f"Ann{n}"}}}, {"questionId": 10540, "answerDetails": {"textQuestionAnswer": {"answer": "Lee"}}},
               {"questionId": 9236, "answerDetails": {"textQuestionAnswer": {"answer": f"Qid Co {n}"}}}, {"questionId": 9252, "answerDetails": {"textQuestionAnswer": {"answer": "VP"}}},
               {"questionId": 77, "answerDetails": {"multipleChoiceAnswer": {"options": [2]}}}]
    if bare:
        answers = [answers[3]]  # only a job title
    elif email:
        answers.append({"questionId": 9244, "answerDetails": {"textQuestionAnswer": {"answer": f"ann{n}@qid-{n}.test"}}})
    return {"id": f"resp-{n}", "versionedLeadGenFormUrn": f"urn:li:versionedLeadGenForm:(urn:li:leadGenForm:{FORM_ID},1)", "submittedAt": int(datetime(2026, 11, 19, tzinfo=UTC).timestamp() * 1000), "testLead": test, "formResponse": {"answers": answers}}


def _linkedin(pages: dict[int, list], total: int | None, calls: list[str]):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.linkedin.com":
            return httpx.Response(200, json={"access_token": "tok"})
        calls.append(str(request.url.path) + "?" + str(request.url.query.decode()))
        if request.url.path.endswith("/leadForms"):
            return httpx.Response(200, json={"elements": [_definition()] if request.url.params["start"] == "0" else []})
        start = int(request.url.params["start"])
        return httpx.Response(200, json={"elements": pages.get(start, []), "paging": {"start": start, "count": 10, **({"total": total} if total else {})}})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_a_response_keyed_by_question_ids_becomes_a_lead_with_email_names_company_and_title(db_session):
    cfg = await automation.load(db_session)
    cfg.linkedin_pull_on = True
    await cursor_mod.write(db_session, datetime(2026, 11, 1, tzinfo=UTC))
    await db_session.commit()
    calls: list[str] = []
    async with _linkedin({0: [_response(1)]}, 1, calls) as http:
        client = LinkedInLeads("cid", "secret", "refresh", "515605957", http)
        result = await linkedin_pull.pull(db_session, client, SINCE, isolate=True)
    assert result.added == 1 and result.forms[0].bad == 0
    lead = (await db_session.scalars(select(Lead).where(Lead.email == "ann1@qid-1.test"))).one()
    assert (lead.first_name, lead.last_name, lead.company_name, lead.title) == ("Ann1", "Lee", "Qid Co 1", "VP")
    assert lead.raw["form_answers"]["Team size"] == "11-50"  # the option id became its text


async def test_every_page_is_read_once_for_all_forms_and_a_response_without_an_email_is_refused_with_the_reason(db_session):
    calls: list[str] = []
    pages = {0: [_response(n) for n in range(1, 11)], 10: [_response(11), _response(12, bare=True), _response(13, test=True)]}
    async with _linkedin(pages, 13, calls) as http:
        client = LinkedInLeads("cid", "secret", "refresh", "515605957", http)
        token = pull_window.IS_DRY.set(True)
        try:
            got = await spec_mod._pull(db_session, client, SINCE.date())
        finally:
            pull_window.IS_DRY.reset(token)
    text = " ".join(got["notes"])
    assert "1 lead form read, 12 responses in that time: 11 would become leads, 0 already in the inbox" in text
    assert "1 refused (A lead needs an email, or a name and a company" in text
    assert got["leads_new"] == 11 and got["leads_bad"] == 1
    assert "1 test lead" in text
    assert sum("leadFormResponses" in c for c in calls) == 2  # two pages, however many forms
    assert (await db_session.scalars(select(Lead).where(Lead.email.like("%@qid-%")))).all() == []  # a dry run adds nothing


async def test_a_run_stops_at_the_cap_and_says_so(db_session, monkeypatch):
    from gtm.integrations import linkedin_leads

    monkeypatch.setattr(linkedin_leads, "MAX_RESPONSES", 10)
    calls: list[str] = []
    async with _linkedin({0: [_response(n) for n in range(1, 11)], 10: [_response(n) for n in range(11, 21)]}, 20, calls) as http:
        client = LinkedInLeads("cid", "secret", "refresh", "515605957", http)
        await client.forms()
        assert len(await client.responses(str(FORM_ID), None)) == 10 and client.truncated is True


# ---- the only company-like question is a website ----

from gtm.integrations.linkedin_form_questions import questions_of  # noqa: E402


def test_a_custom_website_or_domain_question_gets_the_website_header():
    form = {"content": {"questions": [{"questionId": 1, "label": "Company website"}, {"questionId": 2, "question": {"localized": {"en_US": "What is your company URL?"}}}, {"questionId": 3, "label": "Budget"}]}}
    headers = {q: v.header for q, v in questions_of(form).items()}
    assert headers["1"] == "Company website" and headers["2"].endswith("(2)") is False and headers["3"] == "Budget"


async def test_a_lead_whose_only_company_answer_is_a_website_gets_the_site_as_its_domain(db_session):
    cfg = await automation.load(db_session)
    cfg.linkedin_pull_on = True
    await cursor_mod.write(db_session, datetime(2026, 11, 1, tzinfo=UTC))
    await db_session.commit()
    definition = {"id": 55, "name": "Site form", "content": {"questions": [
        {"questionId": 1, "predefinedField": "FIRST_NAME"}, {"questionId": 2, "predefinedField": "LAST_NAME"}, {"questionId": 3, "predefinedField": "EMAIL"}, {"questionId": 4, "label": "Company website", "question": {"localized": {"en_US": "Company website"}}}]}}
    response = {"id": "web-1", "versionedLeadGenFormUrn": "urn:li:versionedLeadGenForm:(urn:li:leadGenForm:55,1)", "submittedAt": int(datetime(2026, 11, 19, tzinfo=UTC).timestamp() * 1000), "formResponse": {"answers": [
        {"questionId": 1, "answerDetails": {"textQuestionAnswer": {"answer": "Wen"}}}, {"questionId": 2, "answerDetails": {"textQuestionAnswer": {"answer": "Yu"}}},
        {"questionId": 3, "answerDetails": {"textQuestionAnswer": {"answer": "wen.yu@gmail.com"}}}, {"questionId": 4, "answerDetails": {"textQuestionAnswer": {"answer": "https://www.siteco-web.test/about"}}}]}}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.linkedin.com":
            return httpx.Response(200, json={"access_token": "tok"})
        if request.url.path.endswith("/leadForms"):
            return httpx.Response(200, json={"elements": [definition] if request.url.params["start"] == "0" else []})
        return httpx.Response(200, json={"elements": [response] if request.url.params["start"] == "0" else []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        got = await linkedin_pull.pull(db_session, LinkedInLeads("cid", "secret", "refresh", "515605957", http), SINCE, isolate=True)
    assert got.added == 1
    lead = (await db_session.scalars(select(Lead).where(Lead.email == "wen.yu@gmail.com"))).one()
    assert lead.domain == "siteco-web.test"  # a personal email, so the website is the only way to the account
    assert "Company website" not in (lead.raw.get("form_answers") or {})  # read as the website, not kept as an unmapped answer


# ---- the start point: a real run never imports anything submitted before it ----

NOW = datetime.now(UTC)


def _dated(n: int, when: datetime):
    r = _response(n)
    r["submittedAt"] = int(when.timestamp() * 1000)
    return r


async def _real(db_session, pages):
    calls: list[str] = []
    async with _linkedin(pages, None, calls) as http:
        client = LinkedInLeads("cid", "secret", "refresh", "515605957", http)
        return await spec_mod._pull(db_session, client, (NOW - timedelta(days=1)).date())


async def test_the_first_real_run_sets_the_start_point_and_imports_nothing(db_session):
    cfg = await automation.load(db_session)
    cfg.linkedin_pull_on = True
    await db_session.commit()
    assert await cursor_mod.read(db_session) is None
    before = datetime.now(UTC)
    got = await _real(db_session, {0: [_dated(1, NOW - timedelta(days=3)), _dated(2, NOW)]})
    assert got["leads_new"] == 0 and "First run" in " ".join(got["notes"])
    start = await cursor_mod.read(db_session)
    assert start is not None and before <= start <= datetime.now(UTC)  # set to the moment of the run itself (NOW is fixed when the file is loaded, minutes earlier in a whole-suite run)
    assert (await db_session.scalars(select(Lead).where(Lead.email.like("%@qid-%")))).all() == []


async def test_with_a_start_point_of_today_last_weeks_responses_are_not_imported_and_the_point_moves(db_session):
    cfg = await automation.load(db_session)
    cfg.linkedin_pull_on = True
    start = NOW - timedelta(hours=2)
    await cursor_mod.write(db_session, start)
    await db_session.commit()
    got = await _real(db_session, {0: [_dated(1, NOW - timedelta(days=7)), _dated(2, NOW - timedelta(days=1)), _dated(3, NOW - timedelta(minutes=30))]})
    assert got["leads_new"] == 1 and got["responses"] == 1  # only the one submitted after the start point (an hour of overlap is allowed, a day is not)
    assert [e for (e,) in (await db_session.execute(select(Lead.email).where(Lead.email.like("%@qid-%")))).all()] == ["ann3@qid-3.test"]
    assert (await cursor_mod.read(db_session)) > start  # moved forward, after a read that worked
    assert "Nothing older is ever imported" in " ".join(got["notes"])


async def test_a_dry_run_or_a_switch_off_run_leaves_the_start_point_alone_and_a_dry_run_says_what_a_real_run_does(db_session):
    start = NOW - timedelta(hours=5)
    await cursor_mod.write(db_session, start)
    await db_session.commit()
    token = pull_window.IS_DRY.set(True)
    try:
        got = await _real(db_session, {0: [_dated(1, NOW)]})
    finally:
        pull_window.IS_DRY.reset(token)
    assert f"A real run only imports responses from {start:%d %b %Y %H:%M} UTC on" in " ".join(got["notes"])
    await _real(db_session, {0: [_dated(1, NOW)]})  # a real run with the pull switch off
    assert await cursor_mod.read(db_session) == start


async def test_the_card_gets_the_start_point_from_the_tools_settings(db_session):
    assert (await service.view(db_session, service.spec_of("linkedin_leads"))).pull_since is None
    await cursor_mod.write(db_session, datetime(2026, 11, 20, 19, 30, tzinfo=UTC))
    assert (await service.view(db_session, service.spec_of("linkedin_leads"))).pull_since == datetime(2026, 11, 20, 19, 30, tzinfo=UTC)
    assert pull_window.start_point({"pull_since": "not a time"}) is None and pull_window.start_point(None) is None
