"""X1-b / B15-3: LinkedIn lead forms on the tool connections engine. Four fields (two secret), Test connection in plain words, a dry run that keeps nothing, TWO switches (the tool's own and
'Pull LinkedIn lead form leads'), a response added once whether it came by pull or by the CSV upload, one broken form not stopping the others, all broken = a plain failure, and the real client only
reading. A fake stands in for LinkedIn: nothing here reaches it."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select

from gtm.integrations.brevo import ToolError
from gtm.integrations.linkedin_leads import LinkedInLeads
from gtm.modules.intake import automation, linkedin_csv
from gtm.modules.intake.linkedin_pull import FakeClient, FormInfo, FormResponse
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tool_sync import linkedin_leads_cursor as cursor_mod
from gtm.modules.tool_sync import registry, service
from tests.gtm.test_gtm_marketing_control import _person, _plan

BASE = "/api/v2/marketing/tools"
TODAY = date(2026, 11, 17)


def _fake(broken: set[str] | None = None, fail: str | None = None):
    forms = [FormInfo(id="f1", name="Demo form", campaign="Q4 Demo"), FormInfo(id="f2", name="Guide form", campaign="Q4 Guide")]
    responses = {
        "f1": [FormResponse(id="r1", submitted_at="2026-11-16", answers={"Email": "a@acme-li.test", "First name": "Ann", "Company": "Acme Li", "Budget": "50k"})],
        "f2": [FormResponse(id="r2", submitted_at="2026-11-16", answers={"Email": "b@beta-li.test", "First name": "Bo", "Company": "Beta Li"})],
    }
    client = FakeClient(forms, responses, broken)
    if fail:
        async def refused():
            raise ToolError(fail, access=True)

        client.forms = refused
    return client


@pytest.fixture
def sealed(monkeypatch):
    seal = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: seal)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: seal)


def _use(monkeypatch, fake):
    monkeypatch.setitem(registry.SPECS, "linkedin_leads", replace(registry.SPECS["linkedin_leads"], make_client=lambda values: fake))


async def _admin(db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    return h


async def _save(api, h):
    values = {"client_id": "cid-1", "client_secret": "SECRETLI9", "refresh_token": "REFRESHLI9", "ad_account_id": "515605957"}
    return await api.put(f"{BASE}/linkedin_leads/values", json={"values": values}, headers=h)


async def _pull_on(db_session):
    cfg = await automation.load(db_session)
    cfg.linkedin_pull_on = True
    await cursor_mod.write(db_session, datetime(2026, 11, 1, tzinfo=UTC))  # a start point before the fake responses: a real run reads from it
    await db_session.commit()


async def _count(db_session):
    return await db_session.scalar(select(func.count()).select_from(Lead).where(Lead.channel.like("linkedin_ads:%")))


async def test_the_secrets_are_sealed_and_the_switch_needs_all_four_fields(api, db_session, sealed):
    h = await _admin(db_session)
    item = next(i for i in (await api.get(BASE, headers=h)).json()["items"] if i["tool"] == "linkedin_leads")
    assert item["enabled"] is False and item["ready"] is False and [f["secret"] for f in item["fields"]] == [False, True, True, False, False, False]  # the fifth is the optional API version, the sixth the optional name every card carries
    assert "csv" in item["csv_fallback"].lower()
    await api.put(f"{BASE}/linkedin_leads/values", json={"values": {"client_id": "cid-1"}}, headers=h)
    assert (await api.put(f"{BASE}/linkedin_leads/switch", json={"enabled": True}, headers=h)).status_code == 422
    saved = await _save(api, h)
    assert saved.json()["ready"] is True and "SECRETLI9" not in saved.text and "REFRESHLI9" not in (await api.get(BASE, headers=h)).text
    row = await service.row_of(db_session, "linkedin_leads")
    assert "SECRETLI9" not in row.secrets and "REFRESHLI9" not in row.secrets and row.enabled is False


async def test_test_connection_says_what_is_wrong_in_plain_words(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _save(api, h)
    _use(monkeypatch, _fake())
    assert (await api.post(f"{BASE}/linkedin_leads/test", headers=h)).json() == {"ok": True, "message": "working: 2 lead forms found"}
    _use(monkeypatch, _fake(fail="LinkedIn refused the request. Check that the app has Lead Sync API access."))
    refused = (await api.post(f"{BASE}/linkedin_leads/test", headers=h)).json()
    assert refused["ok"] is False and "Lead Sync" in refused["message"]


async def test_only_an_admin_can_reach_it(api, db_session, sealed):
    await _admin(db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        _, rep = await _person(db_session, role)
        assert (await api.get(BASE, headers=rep)).status_code == 403
        assert (await api.post(f"{BASE}/linkedin_leads/dry-run", headers=rep)).status_code == 403


async def test_a_dry_run_shows_the_leads_that_would_come_in_and_keeps_nothing(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _save(api, h)
    await _pull_on(db_session)
    _use(monkeypatch, _fake())
    dry = (await api.post(f"{BASE}/linkedin_leads/dry-run", headers=h)).json()
    assert dry["numbers"]["leads_new"] == 2 and dry["numbers"]["forms"] == 2 and dry["numbers"]["responses"] == 2 and dry["numbers"]["forms_failed"] == 0
    assert await _count(db_session) == 0 and await db_session.scalar(select(func.count()).select_from(MetricValueRecord)) == 0


async def test_off_means_nothing_is_called_and_nothing_added(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _save(api, h)
    fake = _fake()
    _use(monkeypatch, fake)
    assert await service.run_tool(db_session, registry.SPECS["linkedin_leads"], TODAY) == "off"  # the tool's own switch is off: no run at all
    assert (await api.post(f"{BASE}/linkedin_leads/refresh", headers=h)).status_code == 422
    await api.put(f"{BASE}/linkedin_leads/switch", json={"enabled": True}, headers=h)  # the pull switch is still off
    dry = (await api.post(f"{BASE}/linkedin_leads/dry-run", headers=h)).json()
    assert dry["numbers"]["pull_switch_off"] == 1.0 and dry["numbers"]["leads_new"] == 2.0  # a dry run still checks the responses (read only): 2 would become leads once the switch is on
    assert "Switch off" in " ".join(dry["notes"]) and "2 would become leads" in " ".join(dry["notes"])
    assert await _count(db_session) == 0
    assert await service.run_tool(db_session, registry.SPECS["linkedin_leads"], TODAY) == "ok" and await _count(db_session) == 0


async def test_leads_come_in_with_form_and_campaign_once_and_never_again_after_a_csv_of_the_same_response(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _save(api, h)
    await api.put(f"{BASE}/linkedin_leads/switch", json={"enabled": True}, headers=h)
    await _pull_on(db_session)
    _use(monkeypatch, _fake())
    assert await service.run_tool(db_session, registry.SPECS["linkedin_leads"], TODAY) == "ok"
    leads = {lead.form: lead for lead in (await db_session.scalars(select(Lead).where(Lead.channel.like("linkedin_ads:%")))).all()}
    assert set(leads) == {"Demo form", "Guide form"} and leads["Demo form"].attribution["campaign"] == "Q4 Demo" and leads["Demo form"].raw["form_answers"]["Budget"] == "50k"
    assert leads["Guide form"].status == "pending"  # in the inbox for the usual flow
    assert await service.run_tool(db_session, registry.SPECS["linkedin_leads"], date(2026, 11, 18)) == "ok" and await _count(db_session) == 2  # a second run adds nothing
    same = await linkedin_csv.ingest(db_session, None, ["Lead ID", "Created time", "Email", "First name", "Company"], [{"Lead ID": "r1", "Created time": "2026-11-16", "Email": "a@acme-li.test", "First name": "Ann", "Company": "Acme Li"}], "Demo form")
    assert same.added == 0 and same.duplicates == 1  # the CSV of a response the pull already added


async def test_one_broken_form_does_not_stop_the_other_and_all_broken_fails_in_plain_words(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _save(api, h)
    await api.put(f"{BASE}/linkedin_leads/switch", json={"enabled": True}, headers=h)
    await _pull_on(db_session)
    _use(monkeypatch, _fake(broken={"f1"}))
    dry = (await api.post(f"{BASE}/linkedin_leads/dry-run", headers=h)).json()
    assert dry["numbers"]["leads_new"] == 1 and dry["numbers"]["forms_failed"] == 1
    assert await service.run_tool(db_session, registry.SPECS["linkedin_leads"], TODAY) == "ok" and await _count(db_session) == 1
    _use(monkeypatch, _fake(broken={"f1", "f2"}))
    assert await service.run_tool(db_session, registry.SPECS["linkedin_leads"], date(2026, 11, 20)) == "failed"
    view = (await api.get(BASE, headers=h)).json()["items"]
    shown = next(i for i in view if i["tool"] == "linkedin_leads")
    assert "lead forms could not be read" in str(shown["recent"][0]["error"]) and await _count(db_session) == 1


async def test_the_real_client_signs_in_with_the_keys_and_then_only_reads(monkeypatch):
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        if request.url.host == "www.linkedin.com":
            return httpx.Response(200, json={"access_token": "tok"})
        assert request.headers["authorization"] == "Bearer tok"
        if request.url.path.endswith("/leadForms"):
            return httpx.Response(200, json={"elements": [{"id": 7, "name": "Demo form", "campaignName": "Q4 Demo"}]})
        return httpx.Response(200, json={"elements": [
            {"id": "r1", "versionedLeadGenFormUrn": "urn:li:versionedLeadGenForm:(urn:li:leadGenForm:7,1)", "submittedAt": 1_794_700_800_000, "formResponse": {"answers": [{"questionLabel": "Email", "answerDetails": {"textQuestionAnswer": {"answer": "a@acme-li.test"}}}]}},
            {"id": "r9", "versionedLeadGenFormUrn": "urn:li:versionedLeadGenForm:(urn:li:leadGenForm:8,1)", "submittedAt": 1_794_700_800_000, "formResponse": {"answers": []}},
        ]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = LinkedInLeads("cid", "secret", "refresh", "515605957", http)
        forms = await client.forms()
        got = await client.responses("7", None)
    assert [(f.id, f.name, f.campaign) for f in forms] == [("7", "Demo form", "Q4 Demo")]
    assert [(r.id, r.answers) for r in got] == [("r1", {"Email": "a@acme-li.test"})]  # the other form's response is left out
    assert {m for m, p in seen if "accessToken" not in p} == {"GET"}


async def test_the_real_client_says_what_the_lead_forms_need_when_refused():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"access_token": "t"}) if r.url.host == "www.linkedin.com" else httpx.Response(403, json={}))) as http:
        with pytest.raises(ToolError) as error:
            await LinkedInLeads("cid", "secret", "refresh", "515605957", http).forms()
    assert "Lead Sync" in str(error.value) and "Advertising API" not in str(error.value) and error.value.access is True
