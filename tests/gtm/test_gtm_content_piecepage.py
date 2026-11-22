"""Phase 1 track F: the piece page's door. Closed by default; open only for a channel on the new flow and for Raghav's role or named people; marketing only."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_publish_page import _on, _setup

URL = "/api/v2/content-publish"
MARKETING = {workspace.HEADER: "marketing"}


async def test_closed_by_default_then_open_for_named_people(api, db_session):
    s = await _setup(api, db_session)
    door = f"{URL}/{s['pid']}/page"
    assert (await api.get(door, headers=s["harikas"])).json() == {"open": False, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}
    assert (await api.get(door, headers=s["raghavs"])).json() == {"open": False, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}  # no channel is on yet
    await _on(api, s, db=db_session)
    assert (await api.get(door, headers=s["harikas"])).json() == {"open": True, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}
    assert (await api.get(door, headers=s["raghavs"])).json() == {"open": True, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}
    assert (await api.get(door, headers=s["admins"])).json() == {"open": True, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}


async def test_not_named_or_not_marketing_stays_closed(api, db_session):
    s = await _setup(api, db_session)
    await _on(api, s, db=db_session)
    door = f"{URL}/{s['pid']}/page"
    assert (await api.get(door, headers=s["others"])).json() == {"open": True, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}  # anyone on the Marketing menu may open it (read only)

    ae = await make_user(db_session, role="ae")
    assert (await api.get(door, headers=bearer(token_for(ae, "ae"))) ).status_code == 403


async def test_a_channel_that_is_off_stays_closed(api, db_session):
    s = await _setup(api, db_session, channel="Newsletter")
    await _on(api, s, channel="LinkedIn company page", db=db_session)  # a different channel is on
    assert (await api.get(f"{URL}/{s['pid']}/page", headers=s["harikas"])).json() == {"open": False, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}


async def test_pieces_list_is_by_channel_flag_and_role(api, db_session):
    s = await _setup(api, db_session)
    assert (await api.get(f"{URL}/pieces", headers=s["others"])).json() == {"rows": [], "channels": []}  # anyone on the Marketing menu opens it (read only); no channel is on yet
    assert (await api.get(f"{URL}/pieces", headers=s["harikas"])).json() == {"rows": [], "channels": []}
    assert (await api.get(f"{URL}/pieces", headers=s["raghavs"])).json() == {"rows": [], "channels": []}  # no channel is on yet
    await _on(api, s, db=db_session)
    body = (await api.get(f"{URL}/pieces", headers=s["harikas"])).json()
    assert [r["title"] for r in body["rows"]] == ["Encore launch post"]
    assert body["rows"][0]["status"] == "approved" and body["channels"] == ["LinkedIn company page"]
    assert (await api.get(f"{URL}/pieces?status=draft", headers=s["harikas"])).json()["rows"] == []
    assert len((await api.get(f"{URL}/pieces?status=approved&channel=LinkedIn company page", headers=s["raghavs"])).json()["rows"]) == 1
    assert (await api.get(f"{URL}/pieces?channel=Blog articles", headers=s["raghavs"])).json()["rows"] == []
    ae = await make_user(db_session, role="ae")
    assert (await api.get(f"{URL}/pieces", headers=bearer(token_for(ae, "ae")))).status_code == 403


async def test_pieces_open_to_the_people_the_menu_shows_them_to(api, db_session):
    from gtm.modules.content_plan import access as plan

    s = await _setup(api, db_session)
    await _on(api, s, db=db_session)  # Harika and Vinay are named for Publish
    ceo = await make_user(db_session, role="ceo")
    ceos = {**bearer(token_for(ceo, "ceo")), **MARKETING}
    planner = await make_user(db_session, role="marketing")
    researcher = await make_user(db_session, role="marketing")
    for u in (planner, researcher):
        await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": u})
    await plan.save_people(db_session, {"planners": [planner], "researchers": [researcher]})
    plans = {**bearer(token_for(planner, "marketing")), **MARKETING}
    researchers = {**bearer(token_for(researcher, "marketing")), **MARKETING}
    door, lst = f"{URL}/{s['pid']}/page", f"{URL}/pieces"
    for who in ("raghavs", "harikas", "vinays"):  # Raghav, and Publish-named
        assert (await api.get(lst, headers=s[who])).status_code == 200
    for headers in (ceos, plans, researchers):  # CEO, named planner, named researcher
        assert (await api.get(lst, headers=headers)).status_code == 200
        assert [r["title"] for r in (await api.get(lst, headers=headers)).json()["rows"]] == ["Encore launch post"]
        assert (await api.get(door, headers=headers)).json() == {"open": True, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}
    assert (await api.get(lst, headers=s["others"])).status_code == 200  # plain Marketing: read only, open to everyone on the menu
    assert (await api.get(door, headers=s["others"])).json() == {"open": True, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}
    ae = await make_user(db_session, role="ae")
    assert (await api.get(lst, headers=bearer(token_for(ae, "ae")))).status_code == 403  # a rep


async def test_the_channel_filter_runs_before_the_limit(api, db_session):
    s = await _setup(api, db_session)
    await _on(api, s, db=db_session)
    body = (await api.get(f"{URL}/pieces?channel=LinkedIn company page", headers=s["raghavs"])).json()
    assert len(body["rows"]) == 1 and body["channels"] == ["LinkedIn company page"]


async def test_the_door_carries_needs_attention_with_the_reason(api, db_session):
    from datetime import date

    from gtm.modules.content_sequences import agent_gate
    from gtm.modules.content_sequences.models import ContentRunRecord, ContentSequenceRecord

    s = await _setup(api, db_session)
    await _on(api, s, db=db_session)
    door = f"{URL}/{s['pid']}/page"
    assert (await api.get(door, headers=s["harikas"])).json() == {"open": True, "is_test": False, "steps": [], "needs_attention": None, "agent_note": None, "package": None}
    seq = ContentSequenceRecord(name="Weekly post", channel="LinkedIn company page", status="approved", piece_kind="post", start_date=date(2026, 11, 16))
    db_session.add(seq)
    await db_session.flush()
    db_session.add(ContentRunRecord(sequence_id=seq.id, period_start=date(2026, 11, 16), piece_id=s["pid"], agent_state=agent_gate.STATE, agent_message="Needs attention: Studio sent back no draft text. Nothing was retried or spent. A Draft task was made for a person; Draft now tries again."))
    await db_session.commit()
    assert (await api.get(door, headers=s["harikas"])).json()["needs_attention"] == "Studio sent back no draft text. Nothing was retried or spent. A Draft task was made for a person."
    assert (await api.get(door, headers=s["others"])).json()["needs_attention"] == "Studio sent back no draft text. Nothing was retried or spent. A Draft task was made for a person."  # everyone on the menu reads the same
