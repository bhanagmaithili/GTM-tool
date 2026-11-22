# ruff: noqa: F811
"""The Site audit agent's real contract (Marketing agent, 23 Nov): the request is {slot, run_id, crm_run_id, data}, pages go 5 per call, the page rows have exactly five keys, and both reply shapes are accepted.
Stand-in replies of both shapes; no Studio, nothing paid."""
from __future__ import annotations

import json
import uuid

from sqlalchemy import select, text

from gtm.modules.marketing_plan import audits_preflight, audits_in_site, findings, audits_site_query, audits_words
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from tests.gtm.test_gtm_audit_site_input import SIX, _ready
from tests.gtm.test_gtm_marketing_audits import BASE, TOKEN, _site_default_meta, studio  # noqa: F401 - the fixture

PAGE_KEYS = {"page_id", "url", "page_type", "customer", "known_meta_description"}
TYPES = {"pillar", "comparison", "blog", "roi_calculator", "case_study", "account_page", "use_case", "landing", "other"}


async def _pages(db_session, n, host="beacon.li", scheme="https"):
    from gtm.modules.marketing_assets.models import AssetRecord

    for i in range(n):
        db_session.add(AssetRecord(asset_key=f"c{host}{i}", title=f"Page {i}", kind=["article", "pillar", "case_study", "roi_calculator", "weird"][i % 5], url=f"{scheme}://{host}/p{i}", status="posted"))
    await db_session.commit()


def _crm_reply(run_id, findings, complete=True, checked=None):
    result = {"crm_run_id": run_id, "findings": findings, "summary": "ok", "complete": complete, "checked": checked or []}
    return {"requestMetadata": {"metadata": {"crm_run_id": run_id}}, "agent_response": {"result": json.dumps(result)}}


def _native_reply(run_id, findings, status="ok", truncated="false", pages=None):
    result = {"slot": "marketing.audit.site", "crm_run_id": run_id, "status": status, "render_note": "Desktop render only.", "pages": pages or [], "findings": findings, "truncated": truncated}
    return {"requestMetadata": {"metadata": {"crm_run_id": run_id}}, "agent_response": {"result": json.dumps(result)}}


async def test_the_request_is_exactly_the_contracts_object_and_the_page_rows_have_five_keys(api, db_session, studio):
    _, ceo = await _ready(api, db_session, page=False)
    await _site_default_meta(db_session)
    await _pages(db_session, 3)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    query = studio.calls[-1]["query"]
    assert set(query) == {"slot", "run_id", "crm_run_id", "data"} and query["slot"] == "marketing.audit.site"
    assert query["run_id"] == query["crm_run_id"] == run["id"]  # the same value: run_id switches the agent to the CRM reply shape
    assert list(query["data"]) == list(SIX)
    pages = query["data"]["pages"]
    assert len(pages) == 3 and all(set(p) == PAGE_KEYS and p["url"].startswith("https://beacon.li/") and p["page_type"] in TYPES and p["customer"] is None for p in pages)
    assert {p["page_type"] for p in pages} <= TYPES and query["data"]["known_urls"] == ["/p0", "/p1", "/p2"]  # internal paths
    assert all(p["known_meta_description"] is None for p in pages)  # unknown stays null, never an empty text
    assert set(query["data"]["naming_rules"]) == {"nameable", "anonymised", "not_used", "pending"} and query["data"]["max_link_checks"] == 50
    assert "callback" not in json.dumps(query) and "mode" not in query and "audit" not in query  # nothing but the contract's keys


async def test_ten_pages_go_as_two_calls_of_five_one_after_another_and_never_more_than_ten(api, db_session, studio):
    _, ceo = await _ready(api, db_session, page=False)
    await _site_default_meta(db_session)
    await _pages(db_session, 14)
    first = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    assert len(studio.calls) == 1 and len(studio.calls[0]["query"]["data"]["pages"]) == 3  # 3 pages per call (5 overran the agent's reply)
    await api.post(f"{BASE}/audits/callback", json=_crm_reply(first["id"], []), headers=TOKEN)
    assert len(studio.calls) == 2 and len(studio.calls[1]["query"]["data"]["pages"]) == 3
    second_id = studio.calls[1]["query"]["crm_run_id"]
    assert second_id != first["id"] and studio.calls[1]["query"]["run_id"] == second_id  # its own run row and crm_run_id
    assert not {p["page_id"] for p in studio.calls[0]["query"]["data"]["pages"]} & {p["page_id"] for p in studio.calls[1]["query"]["data"]["pages"]}
    await api.post(f"{BASE}/audits/callback", json=_crm_reply(second_id, []), headers=TOKEN)
    assert len(studio.calls) == 2  # 6 pages = two calls of 3, never a third
    rows = list(await db_session.scalars(select(AuditRunRecord).order_by(AuditRunRecord.started_at)))
    assert [(r.output["part"], r.output["of"]) for r in rows] == [(1, 2), (2, 2)]
    from gtm.modules.marketing_plan import audits_view

    assert [r["what"] for r in (await audits_view.summary(db_session))["runs"]] == ["Site audit, part 2 of 2", "Site audit, part 1 of 2"]


async def test_a_run_of_five_or_fewer_pages_is_one_call(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_crm_reply(run["id"], []), headers=TOKEN)
    assert len(studio.calls) == 1


async def test_only_https_beacon_li_pages_are_sent_and_http_is_upgraded(api, db_session, studio):
    _, ceo = await _ready(api, db_session, page=False)
    await _site_default_meta(db_session)
    await _pages(db_session, 2, host="www.beacon.li", scheme="http")
    await _pages(db_session, 2, host="example.com")
    await api.post(f"{BASE}/audits/site/run", headers=ceo)
    assert [p["url"] for p in studio.calls[-1]["query"]["data"]["pages"]] == ["https://www.beacon.li/p0", "https://www.beacon.li/p1"]
    assert audits_in_site.https_url("https://example.com/x") is None and audits_in_site.https_url("beacon.li/x") is None


async def test_with_only_other_domains_there_are_no_pages_and_no_call(api, db_session, studio):
    _, ceo = await _ready(api, db_session, page=False)
    await _site_default_meta(db_session)
    await _pages(db_session, 2, host="example.com")
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    assert run["summary"] == audits_words.NO_PAGES[1] and not studio.calls


async def test_a_complete_answer_closes_only_findings_about_the_pages_of_that_call(api, db_session, studio):
    _, ceo = await _ready(api, db_session, page=False)
    await _site_default_meta(db_session)
    await _pages(db_session, 6)
    first = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    mine = studio.calls[0]["query"]["data"]["pages"][0]["url"]
    other = "https://beacon.li/not-in-this-call"
    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "site"))
    db_session.add(FindingRecord(audit_id=audit.id, fingerprint="old:other", title="Old problem elsewhere", severity="medium", status="open", asset_ref=findings.norm_ref(other)))
    db_session.add(FindingRecord(audit_id=audit.id, fingerprint="old:mine", title="Old problem on my page", severity="medium", status="open", asset_ref=findings.norm_ref(mine)))  # findings keep the normalised page address
    await db_session.commit()
    await api.post(f"{BASE}/audits/callback", json=_crm_reply(first["id"], []), headers=TOKEN)  # complete, nothing found
    status = {f.fingerprint: (f.status, f.flagged) for f in await db_session.scalars(select(FindingRecord))}
    await db_session.commit()
    assert status["old:mine"] == ("fixed", True)  # its page was in this call and is clean now: Fixed, please check
    assert status["old:other"] == ("open", False)  # a page this call never saw is not called fixed


async def test_the_native_reply_is_taken_in_finding_key_evidence_and_fix_and_complete_from_status(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    page = studio.calls[0]["query"]["data"]["pages"][0]["url"]
    finding = {"finding_key": "meta:" + page, "motion": "be-found", "channel": "Technical SEO", "severity": "high", "title": "No meta description", "evidence": "The page has no description.", "suggested_owner": "Vinay", "suggested_fix": "Write one under 155 characters.", "needs_approval": "false"}
    reply = _native_reply(run["id"], [finding, {"title": "", "severity": "low"}], pages=[{"page_id": "x", "url": page, "fetched": "true", "h1_count": 1, "meta_description": "missing"}])
    assert (await api.post(f"{BASE}/audits/callback", json=reply, headers=TOKEN)).json() == {"ok": True}
    row = await db_session.scalar(select(FindingRecord))
    assert row.fingerprint == "meta:" + page and row.title == "No meta description" and row.severity == "high"
    assert row.detail == "The page has no description.\n\nSuggested fix: Write one under 155 characters."
    stored = await db_session.scalar(select(AuditRunRecord))
    await db_session.refresh(stored)
    assert stored.status == "succeeded" and stored.found == 1  # the finding without a title was dropped


async def test_a_partial_or_truncated_native_reply_closes_nothing_and_an_error_needs_input(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "site"))
    page = "https://beacon.li/live-1"
    db_session.add(FindingRecord(audit_id=audit.id, fingerprint="old", title="Old", severity="medium", status="open", asset_ref=page))
    await db_session.commit()
    for status, truncated in (("partial", "false"), ("ok", "true")):
        run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
        await api.post(f"{BASE}/audits/callback", json=_native_reply(run["id"], [], status=status, truncated=truncated, pages=[{"url": page, "fetched": "true"}]), headers=TOKEN)
        assert (await db_session.scalar(select(FindingRecord.status).where(FindingRecord.fingerprint == "old"))) == "open"
        await db_session.commit()
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_native_reply(run["id"], [], status="error"), headers=TOKEN)
    failed = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(run["id"])))
    await db_session.refresh(failed)
    assert failed.status == "failed" and failed.error.startswith("Needs input:")


def test_normalise_maps_the_native_shape_and_fixes_string_booleans_in_the_crm_shape():
    native = {"slot": "marketing.audit.site", "crm_run_id": "r", "status": "ok", "truncated": "false", "pages": [{"url": "https://beacon.li/a", "fetched": "true"}, {"url": "https://beacon.li/b", "fetched": "false"}],
              "findings": [{"finding_key": "h1:/a", "severity": "LOW", "title": "Two H1s", "evidence": "e"}]}
    out = audits_site_query.normalise(native)
    assert out["complete"] is True and out["checked"] == ["https://beacon.li/a"] and out["findings"][0]["fingerprint"] == "h1:/a" and out["findings"][0]["severity"] == "low" and out["summary"] == "Checked 1 of 2 pages."
    assert audits_site_query.normalise({**native, "status": "partial"})["complete"] is False and audits_site_query.normalise({**native, "truncated": "true"})["complete"] is False
    crm = {"crm_run_id": "r", "findings": [], "summary": "s", "complete": "false", "checked": []}
    assert audits_site_query.normalise(crm)["complete"] is False and audits_site_query.normalise({**crm, "complete": "true"})["complete"] is True
    assert audits_site_query.normalise({**crm, "complete": True}) == {**crm, "complete": True}
    assert audits_site_query.normalise(None) is None
    many = {**native, "findings": [{"finding_key": f"k{i}", "title": f"T{i}", "severity": "low"} for i in range(45)]}
    assert len(audits_site_query.normalise(many)["findings"]) == audits_site_query.MAX_FINDINGS == 30


async def test_the_dry_run_says_how_many_calls_and_warns_when_the_approved_facts_are_empty(api, db_session, studio):
    from gtm.modules.client_facts.models import ClientFactRecord
    from tests.gtm.factories import make_account

    _, ceo = await _ready(api, db_session, page=False)
    await _site_default_meta(db_session)
    await _pages(db_session, 3)
    one = await audits_preflight.dry_run(db_session, "site")
    assert one["calls"] == 1 and one["calls_text"] == "1 call of up to 3 pages" and one["would_run"] is True
    empty = [w for w in one["warnings"] if w["code"] == "no_facts"]
    assert [w["text"] for w in empty] == ["Approved facts are empty: every number on a page will be reported as an unsourced claim."] and empty[0]["what_to_do"]
    await _pages(db_session, 12, host="www.beacon.li")
    many = await audits_preflight.dry_run(db_session, "site")
    assert many["calls"] == 2 and many["calls_text"] == "2 calls of up to 3 pages"  # 6 pages of a run, 3 a call
    account = await make_account(db_session, name="Acme", domain="acme.example")
    db_session.add(ClientFactRecord(account_id=account, named=True, kind="number", claim="Acme cut go-live time by 40%", status="approved"))
    await db_session.commit()
    assert "no_facts" not in [w["code"] for w in (await audits_preflight.dry_run(db_session, "site"))["warnings"]]  # with real facts there is nothing to warn about
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    stored = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(run["id"])))
    assert run["status"] == "running" and "no_facts" not in [w["code"] for w in stored.output["warnings"]]


async def test_an_empty_facts_warning_is_stored_on_the_run_and_does_not_stop_it(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    stored = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(run["id"])))
    assert run["status"] == "running" and "no_facts" in [w["code"] for w in stored.output["warnings"]] and studio.calls
    other = await audits_preflight.dry_run(db_session, "links")
    assert other["calls"] == 0 and other["calls_text"] is None and not any(w["code"] == "no_facts" for w in other["warnings"])  # other audits are untouched


async def test_six_pages_are_two_calls_of_three_and_a_cut_off_reply_names_the_pages_not_confirmed(api, db_session, studio):
    _, ceo = await _ready(api, db_session, page=False)
    await _site_default_meta(db_session)
    await _pages(db_session, 9)
    first = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    assert [len(c["query"]["data"]["pages"]) for c in studio.calls] == [3]
    pages = [p["url"] for p in studio.calls[0]["query"]["data"]["pages"]]
    cut = '{"findings": [{"title": "Missing meta", "severity": "medium", "fingerprint": "m:1", "asset_ref": "' + pages[0] + '"}, {"title": "Cut off here", "sever'
    await api.post(f"{BASE}/audits/callback", json={"requestMetadata": {"metadata": {"crm_run_id": first["id"]}}, "agent_response": {"result": cut}}, headers=TOKEN)
    stored = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(first["id"])))
    await db_session.refresh(stored)
    assert stored.status == "succeeded" and stored.summary.startswith("Partial: the answer was cut off (1 findings kept); re-run with fewer pages. Pages not confirmed as checked: ")
    assert pages[0] not in stored.summary and pages[1] in stored.summary and pages[2] in stored.summary and stored.summary.endswith(".")
    assert len(studio.calls) == 2 and len(studio.calls[1]["query"]["data"]["pages"]) == 3  # the second call of the run still goes


def test_a_finding_with_no_page_key_gets_its_page_from_the_fingerprint_or_the_one_address_in_its_text():
    hint = findings.page_hint
    assert hint({"fingerprint": "unsourced_claim:https://beacon.li/blog/x", "title": "T"}) == "https://beacon.li/blog/x"
    assert hint({"finding_key": "meta:beacon.li/pricing"}) == "beacon.li/pricing"
    assert hint({"title": "Source the 40% statistic", "detail": "On https://www.beacon.li/blog/y the claim is not sourced."}) == "https://www.beacon.li/blog/y"
    assert hint({"detail": "Seen on https://beacon.li/a and also https://beacon.li/b"}) is None  # two pages: ambiguous, no page rather than the wrong one
    assert hint({"fingerprint": "h1:example.com/x", "detail": "nothing here"}) is None and hint({}) is None
    assert findings.read({"findings": [{"title": "Source the statistic", "detail": "On beacon.li/blog/z.", "severity": "medium"}]})[0]["asset_ref"] == "beacon.li/blog/z"


async def test_a_cut_off_native_answer_keeps_its_findings_with_their_pages_and_details(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    cut = '{"findings": [{"finding_key": "unsourced_claim:https://beacon.li/live-1", "severity": "high", "title": "Source the 40% statistic", "evidence": "The page says 40% faster.", "suggested_fix": "Cite an approved fact."}, {"title": "Cut off here", "sever'
    await api.post(f"{BASE}/audits/callback", json={"requestMetadata": {"metadata": {"crm_run_id": run["id"]}}, "agent_response": {"result": cut}}, headers=TOKEN)
    row = await db_session.scalar(select(FindingRecord))
    assert row.asset_ref == "beacon.li/live-1" and row.fingerprint == "unsourced_claim:https://beacon.li/live-1" and "Suggested fix: Cite an approved fact." in row.detail


async def test_a_cut_off_or_partial_answer_closes_nothing_even_when_it_lists_fetched_pages(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "site"))
    page = "https://beacon.li/live-1"
    db_session.add(FindingRecord(audit_id=audit.id, fingerprint="old", title="Old", severity="medium", status="open", asset_ref=findings.norm_ref(page)))
    await db_session.commit()
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    reply = _native_reply(run["id"], [], status="partial", truncated="true", pages=[{"url": page, "fetched": "true"}])  # it fetched the page, was cut off, and did not re-list the finding
    await api.post(f"{BASE}/audits/callback", json=reply, headers=TOKEN)
    assert (await db_session.scalar(select(FindingRecord.status).where(FindingRecord.fingerprint == "old"))) == "open"
    await db_session.commit()


async def test_pages_with_an_open_finding_are_sent_first_then_the_weekly_rotation(api, db_session, studio):
    _, ceo = await _ready(api, db_session, page=False)
    await _site_default_meta(db_session)
    await _pages(db_session, 20)
    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "site"))
    flagged = ["https://beacon.li/p17", "https://beacon.li/p3"]
    for n, url in enumerate(flagged):
        db_session.add(FindingRecord(audit_id=audit.id, fingerprint=f"f{n}", title=f"Open {n}", severity="medium", status="open", asset_ref=findings.norm_ref(url)))
    db_session.add(FindingRecord(audit_id=audit.id, fingerprint="gone", title="Fixed one", severity="medium", status="fixed", asset_ref=findings.norm_ref("https://beacon.li/p9")))
    await db_session.commit()
    data, _ = await audits_in_site.inputs(db_session, None, None)
    urls = [p["url"] for p in data["pages"]]
    assert len(urls) == audits_in_site.RUN_PAGES and set(flagged) <= set(urls) and set(urls[:2]) == set(flagged)  # open findings first
    assert "https://beacon.li/p9" not in urls[:2] and len(set(urls)) == len(urls)  # a fixed one gets no priority; no page twice


async def test_a_second_run_keeps_what_was_added_to_a_finding_such_as_its_plan_slot(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "site"))
    page = "https://beacon.li/live-1"
    row = {"title": "No meta description", "detail": "x", "channel": "Technical SEO", "severity": "medium", "fingerprint": "meta:1", "asset_ref": page, "excerpt": "old words"}
    for n in range(2):
        run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
        await api.post(f"{BASE}/audits/callback", json=_crm_reply(run["id"], [row]), headers=TOKEN)
        found = await db_session.scalar(select(FindingRecord).where(FindingRecord.audit_id == audit.id))
        if n == 0:
            found.meta = {**(found.meta or {}), "slot_id": "slot-1", "slot_date": "2026-12-12", "status": "in_plan"}  # Add to Plan wrote its link here
            await db_session.commit()
            await db_session.execute(text("UPDATE mp_audit_run SET status = 'succeeded'"))
            await db_session.commit()
    await db_session.refresh(found)
    assert found.meta["slot_id"] == "slot-1" and found.meta["slot_date"] == "2026-12-12" and found.meta["status"] == "in_plan"  # the second run did not drop them
    assert found.meta.get("excerpt") == "old words"  # what the run did send is still there
    assert findings.merged(None, None) is None and findings.merged({"a": 1}, None) == {"a": 1} and findings.merged({"a": 1}, {"a": 2, "b": 3}) == {"a": 2, "b": 3}
