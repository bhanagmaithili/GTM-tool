"""Phase 1, T1: Workflows, the Channels page and a channel's setup. Marketing admins only; the registry covers all 52 channels; the setup is checked; nothing is sent, posted or scheduled."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select, text

from gtm.modules.marketing_plan import channel_types, seed, setup_spec
from gtm.modules.marketing_plan.models import ChannelRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/marketing/workflows"
PLAN = json.loads((Path(__file__).resolve().parents[2] / "gtm/modules/marketing_plan/plan.json").read_text())


def _names():
    return [c["name"] for m in PLAN["motions"] for c in m["channels"]]


async def _loaded(db_session):
    await seed.apply(db_session, dry_run=False)


async def _channel(db_session, prefix):
    return (await db_session.scalars(select(ChannelRecord).where(ChannelRecord.name.like(f"{prefix}%")))).first()


def test_the_registry_covers_all_52_plan_channels_once_with_a_known_category_and_type():
    names = _names()
    assert len(names) == 52
    found = [channel_types.entry_of(n) for n in names]
    assert all(found) and len({e.match for e in found}) == 52  # every channel resolves, no two to the same row
    assert {e.category for e in found} == set(channel_types.CATEGORIES)
    counts: dict[str, int] = {}
    for e in found:
        counts[e.type] = counts.get(e.type, 0) + 1
    assert counts == {"piece": 10, "ai_answers": 1, "community_answer": 2, "listing": 2, "audit": 1, "paid_campaign": 4, "account_play": 7, "event_lane": 6, "event_stage": 2, "customer_program": 6, "target_list": 6, "project": 4, "signal_feed": 1}


def test_every_types_sections_have_fields_or_are_built_from_other_records_and_the_defaults_come_from_the_spec():
    editable = [t.key for t in channel_types.TYPES if t.editable]
    assert editable == ["piece", "ai_answers", "community_answer", "audit", "project"]  # the audit type is editable since the Phase 2 pilot; a project runs the template with people steps (Rakesh: all 14 Content channels run through the new flow)
    for t in channel_types.TYPES:
        assert all(s in {"Identity", "Result goals", "People", "Notifications", "Workflow steps", "Output goal and schedule", "Content template", "Destination and publishing", "Research inputs", "AI-answers tracking", "Communities",
                         "Listing", "Audit", "Campaign", "Account play", "Event lane", "Customer program", "Target list", "Project", "Signal feed"} for s in t.sections)
        if t.editable:
            assert all(s in setup_spec.SECTIONS or s in ("Result goals", "Workflow steps") for s in t.sections)
    piece = channel_types.BY_KEY["piece"]
    assert piece.steps == ("Research", "Topic and brief", "Draft", "Author review", "Approval", "Publish")
    # People are never pre-filled: no default names anywhere in the spec
    assert all(f.default is None for f in (*setup_spec.PEOPLE, *setup_spec.DESTINATION) if f.kind in ("person", "people"))


async def test_only_marketing_admins_see_workflows_and_everyone_else_gets_a_403_on_every_route(api, db_session):
    await _loaded(db_session)
    channel = await _channel(db_session, "Blog articles")
    _, ceo = await _person(db_session, "ceo")
    _, raghav = await _person(db_session, "marketing_head", grant=True)  # a marketing admin by a personal grant
    _, harika = await _person(db_session, "marketing")
    _, plain_head = await _person(db_session, "marketing_head")
    ae = {**bearer(token_for(await make_user(db_session, role="ae"), "ae")), "X-Workspace": "marketing"}
    sdr = {**bearer(token_for(await make_user(db_session, role="sdr"), "sdr")), "X-Workspace": "marketing"}
    admin = {**bearer(token_for(await make_user(db_session, role="admin"), "admin")), "X-Workspace": "marketing"}  # an admin role is not enough: the capability is granted by name
    partner = {**bearer(token_for(await make_user(db_session, role="ceo"), "ceo")), "X-Workspace": "partner"}  # even the CEO, in the Partnerships workspace
    routes = [("GET", "/channels"), ("GET", "/channel-types"), ("GET", f"/channels/{channel.id}"), ("PUT", f"/channels/{channel.id}/setup"), ("PUT", f"/channels/{channel.id}/new-flow")]
    for who in (ceo, raghav):
        assert (await api.get(f"{BASE}/channels", headers=who)).status_code == 200
        assert (await api.get(f"{BASE}/channel-types", headers=who)).status_code == 200
        assert (await api.get(f"{BASE}/channels/{channel.id}", headers=who)).status_code == 200
    assert (await api.put(f"{BASE}/channels/{channel.id}/new-flow", json={"on": True}, headers=raghav)).status_code == 403  # switching a channel on is the CEO's act
    assert (await api.put(f"{BASE}/channels/{channel.id}/new-flow", json={"on": True}, headers=ceo)).status_code == 200
    for who in (harika, plain_head, ae, sdr, admin, partner):
        for method, path in routes:
            body = {"on": True} if "new-flow" in path else {}
            response = await api.request(method, f"{BASE}{path}", headers=who, json=body if method == "PUT" else None)
            assert response.status_code == 403, (method, path, response.status_code)
    assert (await api.get(f"{BASE}/channels")).status_code in (401, 403)  # no sign-in at all


async def test_the_channels_page_lists_all_52_with_category_type_motions_it_feeds_and_the_status_in_four_words(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    page = (await api.get(f"{BASE}/channels", headers=ceo)).json()
    rows = page["channels"]
    assert len(rows) == 52 and all(r["category"] and r["type_label"] and r["feeds"] and r["fit"] for r in rows)
    assert page["categories"] == list(channel_types.CATEGORIES) and [s["value"] for s in page["statuses"]] == ["active", "paused", "draft", "parked"]
    by = {r["name"].split(" (")[0]: r for r in rows}
    assert by["Blog articles"]["category"] == "Content" and by["Blog articles"]["type_key"] == "piece" and by["Blog articles"]["feeds"] == ["Be found"] and by["Blog articles"]["editable"] is True
    assert by["Technical SEO and site fixes"]["type_key"] == "audit" and by["Technical SEO and site fixes"]["editable"] is True  # Phase 2 pilot
    assert by["Events"]["feeds"] == ["Be there"] and by["Events"]["motion_key"] == "events" or by["Events"]["motion_key"] == "be-there"
    statuses = {r["status"] for r in rows}
    assert statuses <= {"active", "paused", "draft", "parked"}
    assert all(r["new_flow"] is False for r in rows)  # the new flow is off everywhere by default
    types = (await api.get(f"{BASE}/channel-types", headers=ceo)).json()
    assert len(types) == 13 and sum(t["channels"] for t in types) == 52


async def test_a_get_writes_nothing(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Blog articles")
    before = await db_session.scalar(text("SELECT count(*) FROM mp_trail"))
    await api.get(f"{BASE}/channels", headers=ceo)
    await api.get(f"{BASE}/channels/{channel.id}", headers=ceo)
    await db_session.rollback()
    assert await db_session.scalar(text("SELECT count(*) FROM mp_trail")) == before
    assert (await _channel(db_session, "Blog articles")).setup == {}


async def test_saving_the_setup_of_a_piece_channel_checks_every_choice_and_reuses_the_target_output(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}/setup"
    out = {"Output goal and schedule": {"units": "3", "period": "week", "publish_days": ["Mon", "Thu"], "starts_on": "2026-12-01", "skip_holidays": True}}
    detail = (await api.put(url, json={"sections": out, "owner_user_id": str(harika)}, headers=ceo)).json()
    assert detail["channel"]["target_label"] == "3 per week" and detail["channel"]["owner"]["name"] == "Harika"
    values = next(s for s in detail["sections"] if s["name"] == "Output goal and schedule")["values"]
    assert values["units"] == "3" and values["period"] == "week" and values["publish_days"] == ["Mon", "Thu"] and values["starts_on"] == "2026-12-01"
    row = await _channel(db_session, "Blog articles")
    await db_session.refresh(row)
    assert (row.target_count, row.target_per) == (3, "week")  # the Target output the sequences follow: no second copy
    for bad, why in (({"Output goal and schedule": {"units": "7"}}, "Units per period"), ({"Output goal and schedule": {"period": "fortnightly"}}, "Period"), ({"Output goal and schedule": {"starts_on": "next week"}}, "Starts on"),
                     ({"Content template": {"editor": "markdown"}}, "Editor"), ({"Content template": {"nonsense": "x"}}, "no field called"), ({"Research inputs": {"min_impressions": "10"}}, "Minimum impressions"),
                     ({"Identity": {"what_for": "x" * 201}}, "What it is for"), ({"Communities": {"where": ["Reddit"]}}, "no such section")):
        refused = await api.put(url, json={"sections": bad}, headers=ceo)
        assert refused.status_code == 422 and why in refused.text, (bad, refused.text)
    assert (await api.put(url, json={"sections": {"Output goal and schedule": {"period": "year", "units": "2"}}}, headers=ceo)).status_code == 200  # a longer period is a real choice now
    quarter = (await api.put(url, json={"sections": {"Output goal and schedule": {"period": "quarter", "units": "1"}}}, headers=ceo)).json()
    assert quarter["channel"]["target_label"] == "1 per quarter"


async def test_the_two_automatic_publish_modes_are_greyed_and_refused(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Newsletter")
    detail = (await api.get(f"{BASE}/channels/{channel.id}", headers=ceo)).json()
    mode = next(f for s in detail["sections"] if s["name"] == "Destination and publishing" for f in s["fields"] if f["key"] == "publish_mode")
    assert {o["value"]: o["disabled"] for o in mode["options"]} == {"draft": False, "hand_off": False, "schedule": True, "auto": True}
    for automatic in ("schedule", "auto"):
        refused = await api.put(f"{BASE}/channels/{channel.id}/setup", json={"sections": {"Destination and publishing": {"publish_mode": automatic}}}, headers=ceo)
        assert refused.status_code == 422 and "publishing API" in refused.text
    ok = await api.put(f"{BASE}/channels/{channel.id}/setup", json={"sections": {"Destination and publishing": {"destination": "Brevo", "publish_mode": "draft"}}}, headers=ceo)
    assert ok.status_code == 200


async def test_other_kinds_of_channel_are_shown_read_only_and_refuse_a_save(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "LinkedIn ads")
    detail = (await api.get(f"{BASE}/channels/{channel.id}", headers=ceo)).json()
    assert detail["channel"]["editable"] is False and detail["type"]["key"] == "paid_campaign"
    assert all(s["editable"] is False and "Phase 2/3" in (s["note"] or "") for s in detail["sections"])
    refused = await api.put(f"{BASE}/channels/{channel.id}/setup", json={"sections": {"Notifications": {"digest": "daily"}}}, headers=ceo)
    assert refused.status_code == 422 and "Phase 2/3" in refused.text
    assert (await api.put(f"{BASE}/channels/{channel.id}/new-flow", json={"on": True}, headers=ceo)).status_code == 422


async def test_the_status_is_the_channels_one_stored_state_and_paused_is_a_flagged_park(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    raghav, _ = await _person(db_session, "marketing_head", name="Raghav")
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}/setup"
    # Active needs the required fields: the refusal lists them in plain words
    refused = await api.put(url, json={"status": "active"}, headers=ceo)
    assert refused.status_code == 422 and "Still to fill in" in refused.text and "Starts on" in refused.text and "Voice" not in refused.text  # the channel's defaults (voice, piece type, destination) count as filled in
    full = {"Output goal and schedule": {"units": "2", "period": "week", "starts_on": "2026-12-01"}, "People": {"approvers": [str(raghav)]},
            "Content template": {"piece_type": "article", "editor": "rich", "voice": "beacon"}, "Destination and publishing": {"destination": "Framer", "publish_mode": "draft"}}
    active = (await api.put(url, json={"status": "active", "owner_user_id": str(harika), "sections": full}, headers=ceo)).json()
    assert active["channel"]["status"] == "active" and active["missing_required"] == [] and active["channel"]["approver"]["name"] == "Raghav"
    paused = (await api.put(url, json={"status": "paused"}, headers=ceo)).json()["channel"]
    assert paused["status"] == "paused" and "no new slots" in paused["status_reason"]
    row = await _channel(db_session, "Blog articles")
    await db_session.refresh(row)
    assert row.state == "parked"  # no second status: the stored state is the existing one
    assert (await api.put(url, json={"status": "parked"}, headers=ceo)).status_code == 422  # parking needs a reason
    parked = (await api.put(url, json={"status": "parked", "status_reason": "Budget"}, headers=ceo)).json()["channel"]
    assert parked["status"] == "parked" and parked["status_reason"] == "Budget"
    draft = (await api.put(url, json={"status": "draft"}, headers=ceo)).json()["channel"]
    assert draft["status"] == "draft"
    assert (await api.put(url, json={"status": "somewhere"}, headers=ceo)).status_code == 422


async def test_the_step_template_is_checked_and_a_send_back_goes_to_an_earlier_step(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}/setup"
    default = (await api.get(f"{BASE}/channels/{channel.id}", headers=ceo)).json()
    assert default["steps_are_default"] is True and [s["name"] for s in default["steps"]] == ["Research", "Topic and brief", "Draft", "Author review", "Approval", "Publish"]
    assert "template for the channel's steps" in default["steps_note"]
    steps = [{"name": "Research", "kind": "agent", "who": "agent_person", "agent": "research"}, {"name": "Draft", "kind": "agent", "who": "agent", "agent": "draft", "on": True},
             {"name": "Approval", "kind": "approval", "who": "person", "send_back_to": 2, "rounds": "3", "resubmitted": "back", "comment_required": True}, {"name": "Share with employees", "kind": "person", "on": False}]
    saved = (await api.put(url, json={"steps": steps}, headers=ceo)).json()
    assert saved["steps_are_default"] is False and [s["name"] for s in saved["steps"]] == ["Research", "Draft", "Approval", "Share with employees"] and saved["steps"][3]["on"] is False
    for bad in ([{"name": "A", "send_back_to": 1}], [{"name": ""}], [{"name": "A", "kind": "robot"}], [{"name": "A", "rounds": "9"}], [{"name": f"S{n}"} for n in range(21)]):
        assert (await api.put(url, json={"steps": bad}, headers=ceo)).status_code == 422


async def test_the_new_flow_flag_is_off_by_default_stores_only_itself_and_starts_nothing(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Blog articles")
    runs_before = await db_session.scalar(text("SELECT count(*) FROM content_sequence_runs"))
    pieces_before = await db_session.scalar(text("SELECT count(*) FROM content_pieces"))
    on = (await api.put(f"{BASE}/channels/{channel.id}/new-flow", json={"on": True}, headers=ceo)).json()
    assert on["channel"]["new_flow"] is True
    off = (await api.put(f"{BASE}/channels/{channel.id}/new-flow", json={"on": False}, headers=ceo)).json()
    assert off["channel"]["new_flow"] is False
    assert await db_session.scalar(text("SELECT count(*) FROM content_sequence_runs")) == runs_before and await db_session.scalar(text("SELECT count(*) FROM content_pieces")) == pieces_before
    log = (await db_session.execute(text("SELECT text FROM mp_log WHERE text LIKE '%new flow%' ORDER BY at"))).scalars().all()
    _, raghav = await _person(db_session, "marketing_head", grant=True)
    assert (await api.put(f"{BASE}/channels/{channel.id}/new-flow", json={"on": True}, headers=raghav)).status_code == 403
    assert (await api.get(f"{BASE}/channels/{channel.id}", headers=raghav)).json()["channel"]["new_flow"] is False  # the flag is still returned to him, just not changeable
    assert len(log) == 2 and "the old screens work as before" in log[0]


async def test_an_unknown_person_is_refused_and_nobody_is_pre_filled(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Blog articles")
    detail = (await api.get(f"{BASE}/channels/{channel.id}", headers=ceo)).json()
    people = next(s for s in detail["sections"] if s["name"] == "People")
    assert people["values"].get("researcher") is None and people["values"].get("backup") is None and people["values"].get("escalate_to") is None  # no default names
    import uuid

    assert (await api.put(f"{BASE}/channels/{channel.id}/setup", json={"sections": {"People": {"approvers": [str(uuid.uuid4())]}}}, headers=ceo)).status_code == 404
    assert (await api.put(f"{BASE}/channels/{channel.id}/setup", json={"sections": {"People": {"researcher": "not-a-person"}}}, headers=ceo)).status_code == 422


async def test_a_default_the_page_shows_is_stored_on_save_and_never_listed_as_still_to_fill_in(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}"
    before = (await api.get(url, headers=ceo)).json()
    fields = {f["key"]: f for s in before["sections"] for f in s["fields"]}
    assert fields["editor"]["default"] == "rich"  # the page shows the Editor as Rich text
    assert fields["units"]["default"] is None and fields["period"]["default"] is None  # the output goal is never shown as picked: it starts real slots
    missing = " ".join(before["missing_required"])
    assert "Editor" not in missing and "Units per period" in missing and "Period" in missing  # the list matches what Save stores
    await api.put(f"{url}/setup", json={"sections": {"Identity": {"what_for": "Articles"}}}, headers=ceo)  # an untouched save
    after = (await api.get(url, headers=ceo)).json()
    content = next(s for s in after["sections"] if s["name"] == "Content template")
    assert content["values"]["editor"] == "rich"  # the default was stored
    assert "Units per period" in " ".join(after["missing_required"])  # still to be chosen by a person


async def test_category_and_motions_default_from_the_registry_can_be_overridden_and_are_audited_and_the_detail_says_who_changed_it_last(api, db_session):
    await _loaded(db_session)
    raghav_id, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}"
    first = (await api.get(url, headers=raghav)).json()
    ident = first["identity"]
    assert ident["category"] == "Content" and ident["category_default"] == "Content" and ident["overridden"] is False and ident["motions"] == ident["motions_default"] == ["Be found"]
    assert len(ident["category_options"]) == 7 and ident["motion_options"] == ["Be found", "Be there", "ABM", "Advocacy"]
    assert first["last_changed_by"] is None and first["last_changed_at"] is None  # nothing recorded yet
    done = (await api.put(f"{url}/setup", json={"identity": {"category": "Organic and AEO", "motions": ["Advocacy", "Be found"]}}, headers=raghav))
    assert done.status_code == 200, done.text
    after = done.json()
    assert after["identity"]["category"] == "Organic and AEO" and after["identity"]["category_default"] == "Content" and after["identity"]["motions"] == ["Be found", "Advocacy"] and after["identity"]["overridden"] is True
    assert after["channel"]["category"] == "Organic and AEO" and after["channel"]["feeds"] == ["Be found", "Advocacy"]  # the list and the Channel types page follow the override
    assert after["last_changed_by"]["id"] == str(raghav_id) and after["last_changed_at"]
    assert await db_session.scalar(text("SELECT count(*) FROM mp_trail WHERE field IN ('category', 'motions')")) == 2
    for bad in ({"category": "Not a category"}, {"motions": ["Be found", "Nonsense"]}):
        assert (await api.put(f"{url}/setup", json={"identity": bad}, headers=raghav)).status_code == 422, bad
    back = (await api.put(f"{url}/setup", json={"identity": {"category": "", "motions": []}}, headers=raghav)).json()["identity"]
    assert back["category"] == "Content" and back["motions"] == ["Be found"] and back["overridden"] is False


async def test_the_rows_carry_the_spec_name_and_the_detail_the_next_slot_and_the_last_problem(api, db_session):
    import uuid as _uuid
    from datetime import timedelta

    from gtm.modules.content_sequences.models import ContentRunRecord as Run
    from gtm.modules.content_sequences.models import ContentSequenceRecord as Seq
    from gtm.platform.types import utc_now_naive

    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Blog articles")
    channel.name = "Blog articles (6 sequences)"  # the plan's own wording
    await db_session.flush()
    listed = (await api.get(f"{BASE}/channels", headers=ceo)).json()["channels"]
    row = next(c for c in listed if c["id"] == str(channel.id))
    assert row["name"] == "Blog articles (6 sequences)" and row["display_name"] == "Blog articles"
    url = f"{BASE}/channels/{channel.id}"
    empty = (await api.get(url, headers=ceo)).json()
    assert empty["next_slot_on"] is None and empty["last_problem"] is None
    today = utc_now_naive().date()
    seq = Seq(id=_uuid.uuid4(), name="Blog", channel="Blog articles", piece_kind="article", rhythm="weekly", start_date=today, status="approved")
    other = Seq(id=_uuid.uuid4(), name="Other", channel="Newsletter", piece_kind="article", rhythm="weekly", start_date=today, status="approved")
    db_session.add_all([seq, other])
    await db_session.flush()
    db_session.add_all([Run(sequence_id=seq.id, period_start=today, slot_state="in_queue", publish_on=today + timedelta(days=9)), Run(sequence_id=seq.id, period_start=today - timedelta(days=7), slot_state="to_plan", publish_on=today + timedelta(days=3)),
                        Run(sequence_id=seq.id, period_start=today - timedelta(days=14), slot_state="to_plan", publish_on=today - timedelta(days=2)),  # already past
                        Run(sequence_id=seq.id, period_start=today - timedelta(days=21), agent_state="needs_attention", agent_message="The answer was cut off at 3,000 characters."),
                        Run(sequence_id=other.id, period_start=today, slot_state="to_plan", publish_on=today + timedelta(days=1), agent_state="needs_attention", agent_message="Another channel's problem.")])
    await db_session.flush()
    got = (await api.get(url, headers=ceo)).json()
    assert got["next_slot_on"] == str(today + timedelta(days=3))  # the earliest upcoming slot of THIS channel
    assert got["last_problem"] == "The answer was cut off at 3,000 characters."


async def test_fields_nothing_reads_yet_are_flagged_inactive_and_the_working_ones_are_not(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Blog articles")
    detail = (await api.get(f"{BASE}/channels/{channel.id}", headers=ceo)).json()
    flags = {(s["name"], f["key"]): f["inactive"] for s in detail["sections"] for f in s["fields"]}
    for key in (("Content template", "default_cta"), ("Destination and publishing", "publish_mode"), ("Identity", "what_for")):
        assert flags[key] is True, key
    assert ("People", "backup") not in flags and ("People", "escalate_to") not in flags and ("Notifications", "digest") not in flags  # fields nothing reads are hidden, not tagged (22 Nov audit)
    for key in (("Content template", "voice"), ("Content template", "piece_type"), ("Content template", "byline"), ("Content template", "cta_link"), ("Content template", "max_length"), ("Content template", "editor"), ("Content template", "required_fields"), ("Content template", "internal_links"), ("Content template", "sources_required"), ("Content template", "framer_collection"), ("People", "approvers"), ("Output goal and schedule", "units")):
        assert flags[key] is False, key
    assert ("Content template", "checker") not in flags  # derived from the Review step now, not a setting
    assert all(isinstance(v, bool) for v in flags.values())


async def test_tell_when_posted_shows_raghav_as_the_default_only_when_he_is_the_one_match(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}"

    async def tell():
        return next(s for s in (await api.get(url, headers=ceo)).json()["sections"] if s["name"] == "Destination and publishing")["values"].get("tell_posted")

    assert await tell() is None
    raghav_id, _ = await _person(db_session, "marketing_head", grant=True, name="Raghav Kumar")
    assert await tell() == [str(raghav_id)]


async def test_channel_defaults_voice_piece_type_and_destination_are_shown_saved_with_the_first_save_and_never_over_a_saved_value(api, db_session):
    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")

    async def detail(prefix):
        channel = await _channel(db_session, prefix)
        return channel, (await api.get(f"{BASE}/channels/{channel.id}", headers=ceo)).json()

    def default(d, section, key):
        return next(f for s in d["sections"] if s["name"] == section for f in s["fields"] if f["key"] == key)["default"]

    blog, d = await detail("Blog articles")
    assert [default(d, "Content template", k) for k in ("voice", "piece_type")] == ["beacon", "article"]
    assert [default(d, "Destination and publishing", k) for k in ("destination", "publish_mode")] == ["Framer", "draft"]
    gaps = " ".join(d["recommended_gaps"])
    assert not any(w in gaps for w in ("Voice", "Piece type", "Destination", "Publish mode")) and "Starts on" in gaps  # filled in by the defaults; the output goal's own gap is the gate's, not listed here
    assert not any(m.startswith(("People:", "Output goal and schedule: Units", "Output goal and schedule: Period")) for m in d["recommended_gaps"])
    await api.put(f"{BASE}/channels/{blog.id}/setup", json={"sections": {"Content template": {"voice": "founder"}}}, headers=ceo)
    await api.put(f"{BASE}/channels/{blog.id}/setup", json={"sections": {"Identity": {"what_for": "Articles"}}}, headers=ceo)  # a later save must not overwrite it
    saved = (await api.get(f"{BASE}/channels/{blog.id}", headers=ceo)).json()
    values = {s["name"]: s["values"] for s in saved["sections"]}
    assert values["Content template"]["voice"] == "founder" and values["Content template"]["piece_type"] == "article"  # stored with the first save
    assert values["Destination and publishing"]["destination"] == "Framer" and values["Destination and publishing"]["publish_mode"] == "draft"
    _, kit = await detail("Employee share kit")
    assert [default(kit, "Destination and publishing", k) for k in ("destination", "publish_mode")] == ["Internal chat space", "hand_off"]  # never an automatic mode
    assert default(kit, "Content template", "piece_type") == "social_post"
    _, demo = await detail("Prebuilt demo videos")
    assert default(demo, "Destination and publishing", "destination") is None  # no default for a channel the spec does not decide: a person chooses
    assert "Destination and publishing: Destination" in demo["recommended_gaps"]
    assert "Destination and publishing: Destination" not in (await api.get(f"{BASE}/channels", headers=ceo)).text  # the list's template_gaps (what Approve needs) never carries it
