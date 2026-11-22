# ruff: noqa: F811
"""Phase 2 pilot, hand C: why the site audit said "input not provided", the dry run that uses the same gate as the real run, "Show findings at least", Run now, and the refusal lines of mock screen 6 stored on the run.

Every refusal is checked as the person sees it: the API response text or the run's stored line, never only a status."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.marketing_plan import audits_in_site, audits_preflight, audits_run, audits_setting, audits_words, findings
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_audits import BASE, TOKEN, _answer, _live_page, _plan, _show_findings_at_least, _site_default_meta, studio  # noqa: F401 - the fixture
from tests.gtm.test_gtm_marketing_control import _person

SIX = ("pages", "site_default_meta", "naming_rules", "approved_facts", "known_urls", "max_link_checks")


async def _ready(api, db_session, *, page=True, meta=True):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    if page:
        await _live_page(db_session)  # also saves site_default_meta
    if not meta:
        from gtm.modules.sourcing.settings import load

        row = await load(db_session)
        row.intent = {k: v for k, v in (row.intent or {}).items() if k != "site_default_meta"}
        await db_session.commit()
    return owner, ceo


async def test_the_site_audit_is_always_sent_all_six_keys_even_when_a_list_is_empty(api, db_session, studio):
    """The cause, replayed: the run dropped every empty value and never sent site_default_meta, so the agent said 'not provided' for the lot."""
    _, ceo = await _ready(api, db_session)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    assert run["status"] == "running"
    sent = studio.calls[-1]["query"]["data"]
    assert all(k in sent for k in SIX), [k for k in SIX if k not in sent]
    assert sent["approved_facts"] == [] and sent["max_link_checks"] == 50 and sent["site_default_meta"].startswith("Beacon.li")  # no approved facts yet: sent as [], not dropped
    assert sent["naming_rules"] == {"nameable": [], "anonymised": [], "not_used": [], "pending": []}
    assert sent["known_urls"] == ["/live-1"] and [p["url"] for p in sent["pages"]] == ["https://beacon.li/live-1"]


async def test_a_missing_site_default_meta_is_needs_input_before_any_paid_call_in_the_mocks_words(api, db_session, studio):
    _, ceo = await _ready(api, db_session, meta=False)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    assert not studio.calls  # no paid run
    assert run["status"] == "failed" and run["error"] == "Needs input: the site default meta description was not provided. The preflight shows what was sent. No paid run was made."
    stored = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(run["id"])))
    assert audits_words.describe(stored)["code"] == "needs_input" and set(stored.output["sent"]["keys"]) == set(SIX) - {"site_default_meta"} | {"site_default_meta"}
    assert stored.output["sent"]["keys"]["site_default_meta"] == 4  # 'null': the key is shown, the value is not


async def test_the_home_pages_recorded_description_is_used_when_no_default_was_saved(api, db_session, studio):
    from gtm.modules.content.models import ContentPieceRecord as Piece
    from gtm.modules.marketing_assets.models import AssetRecord

    _, ceo = await _ready(api, db_session, page=False, meta=False)
    db_session.add(AssetRecord(asset_key="home", title="Home", kind="page", url="https://beacon.li/", status="posted"))
    db_session.add(Piece(id=uuid.uuid4(), kind="page", title="Home", status="posted", live_url="https://beacon.li/", publish_meta_description="The home page's own description."))
    await db_session.commit()
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    assert run["status"] == "running" and studio.calls[-1]["query"]["data"]["site_default_meta"] == "The home page's own description."


@pytest.mark.parametrize("state", ["off", "audit_off", "no_pages", "needs_input", "ok", "busy"])
async def test_the_dry_run_and_the_real_run_use_the_same_gate(api, db_session, studio, state):
    """A test that proves it: for each state, the dry run says what the real run then does, in the same words."""
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    if state != "off":
        await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    if state == "audit_off":
        await api.patch(f"{BASE}/audits/site", json={"enabled": False}, headers=ceo)
    if state in ("needs_input", "ok", "busy"):
        await _live_page(db_session)
    if state == "needs_input":
        from gtm.modules.sourcing.settings import load

        row = await load(db_session)
        row.intent = {k: v for k, v in (row.intent or {}).items() if k != "site_default_meta"}
        await db_session.commit()
    if state == "busy":
        assert (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()["status"] == "running"
    preview = await audits_preflight.dry_run(db_session, "site")
    calls = len(studio.calls)
    posted = await api.post(f"{BASE}/audits/site/run", headers=ceo)
    if preview["would_run"]:
        assert posted.status_code == 202 and posted.json()["status"] == "running" and len(studio.calls) == calls + 1 and preview["refusal"] is None
        assert set(preview["keys"]) >= set(SIX) and preview["total_chars"] == sum(preview["keys"].values())
    elif state in ("off", "audit_off", "busy"):
        assert posted.status_code == 422 and posted.json()["detail"] == preview["refusal"]["text"] and len(studio.calls) == calls
    else:  # the run is saved with the refusal; nothing is sent
        run = posted.json()
        assert len(studio.calls) == calls and (run["error"] or run["summary"]) == preview["refusal"]["text"]
    expected = {"off": audits_words.OFF[1], "audit_off": audits_words.AUDIT_OFF[1], "no_pages": audits_words.NO_PAGES[1], "busy": audits_words.BUSY[1]}
    if state in expected:
        assert preview["refusal"]["text"] == expected[state] and preview["refusal"]["what_to_do"]
    if state == "needs_input":
        assert preview["missing"] == ["site_default_meta"] and preview["refusal"]["code"] == "needs_input"


async def test_the_dry_run_lists_key_names_and_sizes_and_never_a_value(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    preview = await audits_preflight.dry_run(db_session, "site")
    assert preview["would_run"] is True and set(SIX) <= set(preview["keys"]) and "callback" not in preview["keys"]
    assert preview["keys"]["max_link_checks"] == 2 and preview["keys"]["approved_facts"] == 2  # '50' and '[]'
    blob = json.dumps(preview)
    assert "https://beacon.li/live-1" not in blob and "Beacon.li: AI implementation" not in blob
    assert not studio.calls and (await db_session.scalar(text("SELECT count(*) FROM mp_audit_run"))) == 0  # nothing made, nothing sent


async def test_a_run_records_what_it_was_sent_and_keeps_it_beside_the_answer(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], []), headers=TOKEN)
    stored = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(run["id"])))
    await db_session.refresh(stored)
    assert set(stored.output["sent"]["keys"]) >= set(SIX) and stored.output["sent"]["total_chars"] > 0 and "findings" in stored.output


async def test_without_search_console_the_run_goes_with_the_warning_and_pages_follow_the_weight_when_it_is_there(api, db_session, studio, monkeypatch):
    from gtm.modules.marketing_assets.models import AssetRecord

    _, ceo = await _ready(api, db_session, page=False)
    await _site_default_meta(db_session)
    for n in range(8):
        db_session.add(AssetRecord(asset_key=f"w{n}", title=f"Page {n}", kind="blog", url=f"https://beacon.li/w{n}", status="posted"))
    await db_session.commit()
    warned = await audits_preflight.dry_run(db_session, "site")
    assert warned["would_run"] is True and [w["text"] for w in warned["warnings"]] == [audits_words.NO_SEARCH_CONSOLE[1], audits_words.NO_FACTS[1]]

    async def weights(session):
        return {"https://beacon.li/w6": 900, "https://beacon.li/w2": 500, "https://beacon.li/w4": 100}

    monkeypatch.setattr(audits_in_site, "weights", weights)
    monkeypatch.setattr(audits_in_site.utc_now_naive, "__call__", None, raising=False) if False else None
    data, _ = await audits_in_site.inputs(db_session, None, None)
    ordered = data["known_urls"]
    assert ordered[:3] == ["/w6", "/w2", "/w4"]  # heaviest first
    assert [w["code"] for w in (await audits_preflight.dry_run(db_session, "site"))["warnings"]] == ["no_facts"]  # Search Console has weights now; the facts are still empty
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    stored = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(run["id"])))
    assert [w["code"] for w in stored.output["warnings"]] == ["no_facts"]


async def test_the_warning_is_stored_on_the_run_when_search_console_is_missing(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    stored = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(run["id"])))
    assert [w["text"] for w in stored.output["warnings"]] == [audits_words.NO_SEARCH_CONSOLE[1], audits_words.NO_FACTS[1]] and stored.status == "running"


async def test_no_answer_in_30_minutes_is_the_mocks_line_for_the_site_audit_and_unchanged_for_the_others(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    await db_session.execute(text("UPDATE mp_audit_run SET started_at = :t"), {"t": utc_now_naive() - timedelta(minutes=31)})
    await db_session.commit()
    assert await audits_run.expire(db_session) == 1
    stored = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(run["id"])))
    assert stored.error == audits_words.NO_ANSWER[1] == "The audit did not finish: no answer from Studio after 30 minutes. It will try again on the next run."
    assert audits_words.describe(stored)["code"] == "no_answer" and audits_words.describe(stored)["what_to_do"] == "Run now, or wait."


async def test_run_now_is_a_409_with_the_exact_words_and_a_run_when_allowed(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    with pytest.raises(Conflict) as off:
        await audits_run.run_now(db_session, "site", owner)
    assert off.value.detail == "Audit not run: audits are switched off. A marketing admin turns them on."
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await _live_page(db_session)
    run = await audits_run.run_now(db_session, "site", owner)
    assert run.status == "running" and len(studio.calls) == 1
    with pytest.raises(Conflict) as busy:
        await audits_run.run_now(db_session, "site", owner)
    assert busy.value.detail == "This audit is already running."


async def _site_finding_run(api, db_session, ceo, rows):
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], rows), headers=TOKEN)
    await db_session.commit()
    return run


ROWS = [{"title": "The page returns an error for crawlers", "detail": "x", "channel": "Technical SEO and site fixes", "severity": "high", "fingerprint": "s:h", "asset_ref": "https://beacon.li/live-1"},
        {"title": "Title longer than 60 characters", "detail": "x", "channel": "Technical SEO and site fixes", "severity": "medium", "fingerprint": "s:m", "asset_ref": "https://beacon.li/live-1"},
        {"title": "No meta description", "detail": "x", "channel": "Technical SEO and site fixes", "severity": "low", "fingerprint": "s:l", "asset_ref": "https://beacon.li/live-1"}]


async def test_show_findings_at_least_medium_keeps_a_low_finding_makes_no_task_and_counts_it_hidden(api, db_session, studio):
    _, ceo = await _ready(api, db_session)
    await _show_findings_at_least(db_session, "medium")
    await _site_finding_run(api, db_session, ceo, ROWS)
    rows = {f.fingerprint: f for f in await db_session.scalars(select(FindingRecord))}
    assert set(rows) == {"s:h", "s:m", "s:l"} and rows["s:h"].task_id and rows["s:m"].task_id  # all three kept
    assert rows["s:l"].task_id is None and rows["s:l"].meta == {findings.HIDDEN: True} and rows["s:h"].meta is None
    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "site"))
    count, level = await findings.hidden_count(db_session, audit)
    assert (count, level) == (1, "medium") and audits_words.hidden(count, level) == 'a finding is hidden'.replace("a finding is hidden", '1 finding is hidden by "Show findings at least: Medium".')
    assert audits_words.hidden(2, "medium") == '2 findings are hidden by "Show findings at least: Medium".'


async def test_the_default_is_medium_and_high_hides_medium_too_and_lowering_it_gives_the_next_run_its_task(api, db_session, studio):
    _, ceo = await _ready(api, db_session)  # no Audit section saved: the default, Medium
    await _site_finding_run(api, db_session, ceo, ROWS)
    low = await db_session.scalar(select(FindingRecord).where(FindingRecord.fingerprint == "s:l"))
    assert low.task_id is None and (low.meta or {}).get(findings.HIDDEN) is True
    channel = (await db_session.scalars(select(audits_setting.ChannelRecord))).first() if False else None  # noqa: F841
    await _show_findings_at_least(db_session, "high")
    await db_session.execute(text("UPDATE mp_audit_run SET status = 'succeeded'"))
    await db_session.commit()
    await _site_finding_run(api, db_session, ceo, ROWS)
    mid = await db_session.scalar(select(FindingRecord).where(FindingRecord.fingerprint == "s:m"))
    await db_session.refresh(mid)
    assert (mid.meta or {}).get(findings.HIDDEN) is True and mid.task_id is not None  # its earlier task stays: nothing already made is taken back
    await db_session.execute(text("UPDATE mp_channel SET setup = jsonb_set(setup, '{sections,Audit,min_severity}', '\"low\"')"))
    await db_session.execute(text("UPDATE mp_audit_run SET status = 'succeeded'"))
    await db_session.commit()
    await _site_finding_run(api, db_session, ceo, ROWS)
    await db_session.refresh(low)
    assert low.task_id is not None and not (low.meta or {}).get(findings.HIDDEN)  # shown at Low: the task is made on the next run


async def test_fix_it_makes_one_task_for_the_fix_owner_and_a_hidden_finding_becomes_visible(api, db_session, studio):
    owner, ceo = await _ready(api, db_session)
    fixer, _ = await _person(db_session, "marketing_head")
    await _show_findings_at_least(db_session, "medium", fix_owner=fixer)
    await _site_finding_run(api, db_session, ceo, ROWS)
    rows = {f.fingerprint: f for f in await db_session.scalars(select(FindingRecord))}
    assert (await db_session.scalar(text("SELECT assigned_to_id FROM tasks WHERE id = :i"), {"i": rows["s:h"].task_id})) == fixer  # the channel's Fix owner gets the task
    made = await findings.ensure_task(db_session, rows["s:l"], owner)
    assert made == rows["s:l"].task_id and not (rows["s:l"].meta or {}).get(findings.HIDDEN)
    assert await findings.ensure_task(db_session, rows["s:l"], owner) == made  # one task, never a second


async def test_a_fix_with_nobody_to_give_it_to_is_refused_in_the_mocks_words(api, db_session, studio, monkeypatch):
    owner, ceo = await _ready(api, db_session)
    await _site_finding_run(api, db_session, ceo, ROWS[:1])
    finding = await db_session.scalar(select(FindingRecord))
    finding.task_id = None
    await db_session.commit()

    async def nobody(*args, **kwargs):
        return None

    monkeypatch.setattr(findings, "_owner", nobody)
    with pytest.raises(Conflict) as why:
        await findings.ensure_task(db_session, finding, owner)
    assert why.value.detail == "No task made: the channel has no fix owner. Set one under Audit in the channel setup." and finding.task_id is None


def test_the_needs_input_and_other_words_are_the_mocks():
    assert audits_words.needs_input(["naming_rules"])[1] == "Needs input: naming rules were not provided. The preflight shows what was sent. No paid run was made."
    assert audits_words.needs_input(["pages", "naming_rules"])[1].startswith("Needs input: the pages and naming rules were not provided.")
    assert audits_words.needs_input(["pages", "naming_rules", "known_urls"])[1].startswith("Needs input: the pages, naming rules and known URLs were not provided.")
    assert audits_words.NO_PAGES[1] == "Audit not run: the site map has no pages. Nothing was sent to Studio and nothing was spent."
    assert audits_words.NO_SEARCH_CONSOLE[1] == "Audit ran without Search Console: pages are not ordered by weight. Connect it in Connections."
    assert audits_words.no_findings(118, "24 Nov") == "No findings: 118 pages checked on 24 Nov, nothing wrong."


async def test_the_other_audits_are_untouched_by_the_threshold_and_the_site_words(api, db_session, studio):
    owner, ceo = await _ready(api, db_session)
    await api.patch(f"{BASE}/audits/website_sanity", json={"agent_id": "san1", "enabled": True}, headers=ceo)
    audit = await db_session.scalar(select(AuditRecord).where(AuditRecord.key == "claims_site"))
    assert (await audits_setting.read(db_session, audit)).min_severity == "low"  # not governed by the Technical SEO threshold
    off = await api.post(f"{BASE}/audits/links/run", headers=ceo)
    assert off.status_code in (202, 422) and "Audit not run" not in off.text  # a non-site audit keeps its own wording


async def test_an_ai_answers_answer_is_normalised_by_hand_bs_reader_before_findings_are_taken_in(api, db_session, studio, monkeypatch):
    """B's hook: audits_in_ai_answers.normalise_output(out) gives each gap its fingerprint; a build without that module leaves the answer as it is."""
    import sys
    import types

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    fake = types.ModuleType("gtm.modules.marketing_plan.audits_in_ai_answers")
    fake.inputs = lambda *a, **k: _fake_inputs()
    fake.normalise_output = lambda out: {**out, "findings": [{**f, "fingerprint": f"{f['prompt']}|{f['engine']}"} for f in out["findings"]]}
    monkeypatch.setitem(sys.modules, "gtm.modules.marketing_plan.audits_in_ai_answers", fake)
    await api.patch(f"{BASE}/audits/ai_answers", json={"enabled": True}, headers=ceo)
    run = (await api.post(f"{BASE}/audits/ai_answers/run", headers=ceo)).json()
    assert run["status"] == "running"
    rows = [{"title": "Gap", "detail": "x", "channel": "AI answers (AEO)", "severity": "medium", "prompt": "best psa tool", "engine": "ChatGPT"}]
    await api.post(f"{BASE}/audits/callback", json=_answer(run["id"], rows), headers=TOKEN)
    assert (await db_session.scalar(select(FindingRecord.fingerprint))) is not None
    assert "best psa tool|ChatGPT" in (await db_session.scalar(select(FindingRecord.fingerprint)))


async def _fake_inputs():
    return {"run_date": "2026-11-23", "items": [{"prompt": "p"}], "beacon_domains": ["beacon.li"]}, None


async def test_a_marketing_admin_saves_the_site_default_meta_once_and_a_non_admin_is_refused(api, db_session, studio):
    owner, ceo = await _person(db_session, "ceo")
    _, rep = await _person(db_session, "sdr")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    assert (await api.get(f"{BASE}/audits/site-default-meta", headers=ceo)).json() == {"text": ""}
    assert (await api.put(f"{BASE}/audits/site-default-meta", json={"text": "x"}, headers=rep)).status_code in (401, 403)
    assert (await api.get(f"{BASE}/audits/site-default-meta", headers=rep)).status_code in (401, 403)
    saved = await api.put(f"{BASE}/audits/site-default-meta", json={"text": "  Beacon.li:   AI implementation\nautomation.  "}, headers=ceo)
    assert saved.status_code == 200 and saved.json() == {"text": "Beacon.li: AI implementation automation."}
    from gtm.modules.sourcing.settings import load

    intent = (await load(db_session)).intent
    assert intent["site_default_meta"] == "Beacon.li: AI implementation automation."
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await _live_page(db_session)  # saves its own text; clear it, then use the API's
    await api.put(f"{BASE}/audits/site-default-meta", json={"text": "From the admin route."}, headers=ceo)
    run = (await api.post(f"{BASE}/audits/site/run", headers=ceo)).json()
    assert run["status"] == "running" and studio.calls[-1]["query"]["data"]["site_default_meta"] == "From the admin route."
    assert (await api.put(f"{BASE}/audits/site-default-meta", json={"text": ""}, headers=ceo)).json() == {"text": ""}
    assert "site_default_meta" not in (await load(db_session)).intent  # cleared; no other settings key was touched
