"""Content > Research (M-2.8): a keyword set per planned slot from the stored Search Console rows; the named researcher approves it. Marketing only; nothing is run, posted or sent."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import select, text

from gtm.modules.content_plan import research
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.google_sync.models import SearchQueryRow
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
BASE = "/api/v2/content-plan"
CHANNEL = "Blog articles"


async def _person(session, role, *, admin=False, header=MARKETING):
    user = await make_user(session, role=role)
    if role in ("marketing", "marketing_head"):
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    if admin:
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_admin', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **header}


async def _team(session):
    """Raghav (marketing admin by name), the CEO, Vinay (named researcher), Harika (named planner), and people who are neither."""
    raghav = await _person(session, "marketing_head", admin=True)
    ceo = await _person(session, "ceo")
    vinay = await _person(session, "marketing")
    harika = await _person(session, "marketing")
    other = await _person(session, "marketing")
    return raghav, ceo, vinay, harika, other


async def _name(api, raghav, vinay, harika):
    done = await api.put(f"{BASE}/people", headers=raghav[1], json={"researchers": [str(vinay[0])], "planners": [str(harika[0])]})
    assert done.status_code == 200, done.text


async def switch_flow(session, channel, on=True):
    """The channel's own new-flow switch (mp_channel.new_flow, set from Workflows > Channels): off for every channel until someone turns it on."""
    row = await session.scalar(select(ChannelRecord).where(ChannelRecord.name == channel))
    if row is None:
        motion = await session.scalar(select(MotionRecord).where(MotionRecord.key == "be-found"))
        if motion is None:
            motion = MotionRecord(key="be-found", letter="A", name="Be found", program_value="be-found")
            session.add(motion)
            await session.flush()
        row = ChannelRecord(motion_id=motion.id, name=channel, state="on_track")
        session.add(row)
    row.new_flow = on
    await session.flush()
    return row


async def _slot(session, *, channel=CHANNEL, slot_state="in_queue", publish_on=None, theme=None, on=True, api=None, raghav=None):
    seq = Sequence(id=uuid.uuid4(), name=f"{channel} sequence", channel=channel, start_date=date(2026, 12, 1), status="approved")
    session.add(seq)
    await session.flush()
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=publish_on or date(2026, 12, 7), publish_on=publish_on or date(2026, 12, 7), slot_state=slot_state, theme=theme)
    session.add(run)
    await session.flush()
    await switch_flow(session, channel, on)
    return run


def _rows(session, rows, *, weeks_ago=1):
    week = utc_now_naive().date() - timedelta(weeks=weeks_ago)
    for i, (query, impressions, clicks) in enumerate(rows):
        session.add(SearchQueryRow(id=uuid.uuid4(), week_start=week, page_key=f"/p{i}", query=query, impressions=impressions, clicks=clicks))


async def test_the_new_flow_is_off_by_default_and_a_slot_on_an_off_channel_is_not_listed_or_touched(api, db_session):
    raghav, *_ = await _team(db_session)
    run = await _slot(db_session, on=False)
    assert (await api.get(f"{BASE}/research", headers=raghav[1])).json() == {"items": [], "channels": []}
    refused = await api.post(f"{BASE}/research/{run.id}/suggest", headers=raghav[1], json={})
    assert refused.status_code == 409 and "off" in refused.text


async def test_suggestions_come_from_stored_queries_by_impressions_and_respect_the_options(api, db_session):
    raghav, *_ = await _team(db_session)
    run = await _slot(db_session, api=api, raghav=raghav, theme="Professional services billing")
    _rows(db_session, [("professional services billing software", 900, 40), ("psa billing", 600, 20), ("billing tips", 120, 3), ("tiny query", 10, 0), ("unrelated thing", 5000, 90)])
    _rows(db_session, [("professional services billing software", 100, 5)], weeks_ago=30)  # older than twelve weeks: not counted
    await db_session.commit()
    got = await api.post(f"{BASE}/research/{run.id}/suggest", headers=raghav[1], json={"min_impressions": 100, "suggestions": 3})
    assert got.status_code == 200, got.text
    words = [k["keyword"] for k in got.json()["research"]["keywords"]]
    assert words == ["professional services billing software", "psa billing", "billing tips"]  # the slot's theme narrows the queries; 'unrelated thing' is left out
    first = got.json()["research"]["keywords"][0]
    assert first["impressions"] == 900 and first["clicks"] == 40 and first["source"] == "search_console"
    higher = await api.post(f"{BASE}/research/{run.id}/suggest", headers=raghav[1], json={"min_impressions": 500, "suggestions": 5})
    assert [k["keyword"] for k in higher.json()["research"]["keywords"]] == ["professional services billing software", "psa billing"]
    assert (await api.post(f"{BASE}/research/{run.id}/suggest", headers=raghav[1], json={"min_impressions": 77})).status_code == 422
    assert (await api.post(f"{BASE}/research/{run.id}/suggest", headers=raghav[1], json={"suggestions": 4})).status_code == 422


async def test_the_service_takes_the_date_it_is_given(db_session):
    _rows(db_session, [("billing automation", 400, 10)], weeks_ago=2)
    await db_session.flush()
    today = utc_now_naive().date()
    assert [k.keyword for k in await research.suggest_keywords(db_session, today, min_impressions=100, count=5, topic=None)] == ["billing automation"]
    later = today + timedelta(weeks=20)  # twelve weeks later the same rows are too old
    assert await research.suggest_keywords(db_session, later, min_impressions=100, count=5, topic=None) == []


async def test_the_researcher_edits_approves_and_an_edit_puts_it_back_for_approval(api, db_session):
    team = await _team(db_session)
    raghav, _ceo, vinay, harika, _other = team
    await _name(api, raghav, vinay, harika)
    run = await _slot(db_session, api=api, raghav=raghav)
    _rows(db_session, [("billing software", 300, 12), ("invoice automation", 250, 9)])
    await db_session.commit()
    await api.post(f"{BASE}/research/{run.id}/suggest", headers=vinay[1], json={})
    edited = await api.put(f"{BASE}/research/{run.id}/keywords", headers=vinay[1], json={"keywords": [{"keyword": "billing software"}, {"keyword": "PSA   billing"}, {"keyword": "billing software"}]})
    keywords = edited.json()["research"]["keywords"]
    assert [k["keyword"] for k in keywords] == ["billing software", "PSA billing"] and keywords[0]["impressions"] == 300 and keywords[1]["source"] == "hand" and keywords[1]["impressions"] == 0
    approved = await api.post(f"{BASE}/research/{run.id}/approve", headers=vinay[1])
    assert approved.status_code == 200 and approved.json()["research"]["state"] == "approved" and approved.json()["research"]["approved_at"] is not None
    assert approved.json()["research"]["approved_by_name"]
    assert (await api.post(f"{BASE}/research/{run.id}/suggest", headers=vinay[1], json={})).status_code == 409  # approved: reject first
    back = await api.put(f"{BASE}/research/{run.id}/keywords", headers=vinay[1], json={"keywords": [{"keyword": "billing software"}]})
    assert back.json()["research"]["state"] == "suggested" and back.json()["research"]["approved_at"] is None
    rejected = await api.post(f"{BASE}/research/{run.id}/reject", headers=raghav[1])
    assert rejected.json()["research"]["state"] == "rejected"
    assert (await api.post(f"{BASE}/research/{run.id}/approve", headers=vinay[1])).status_code == 409  # only a suggested set can be approved
    assert (await api.put(f"{BASE}/research/{run.id}/keywords", headers=vinay[1], json={"keywords": []})).status_code == 422
    many = [{"keyword": f"keyword {i}"} for i in range(21)]
    assert (await api.put(f"{BASE}/research/{run.id}/keywords", headers=vinay[1], json={"keywords": many})).status_code == 422


async def test_a_run_the_runner_made_is_not_a_slot_and_research_never_touches_it(api, db_session):
    raghav, *_ = await _team(db_session)
    run = await _slot(db_session, slot_state=None, api=api, raghav=raghav)
    refused = await api.post(f"{BASE}/research/{run.id}/suggest", headers=raghav[1], json={})
    assert refused.status_code == 409 and "not a planned slot" in refused.text
    assert (await api.post(f"{BASE}/research/{uuid.uuid4()}/suggest", headers=raghav[1], json={})).status_code == 404
    assert (await api.get(f"{BASE}/research", headers=raghav[1])).json()["items"] == []


async def test_the_list_filters_by_channel_and_state(api, db_session):
    raghav, *_ = await _team(db_session)
    blog = await _slot(db_session, api=api, raghav=raghav, publish_on=date(2026, 12, 9))
    news = await _slot(db_session, channel="Newsletter", api=api, raghav=raghav, publish_on=date(2026, 12, 8))
    _rows(db_session, [("blog topic", 300, 1)])
    await db_session.commit()
    await api.post(f"{BASE}/research/{blog.id}/suggest", headers=raghav[1], json={})
    everything = (await api.get(f"{BASE}/research", headers=raghav[1])).json()
    assert [i["run_id"] for i in everything["items"]] == [str(news.id), str(blog.id)] and everything["channels"] == ["Blog articles", "Newsletter"]
    assert [i["run_id"] for i in (await api.get(f"{BASE}/research?channel=newsletter", headers=raghav[1])).json()["items"]] == [str(news.id)]
    assert [i["run_id"] for i in (await api.get(f"{BASE}/research?state=none", headers=raghav[1])).json()["items"]] == [str(news.id)]
    assert [i["run_id"] for i in (await api.get(f"{BASE}/research?state=suggested", headers=raghav[1])).json()["items"]] == [str(blog.id)]
    assert (await api.get(f"{BASE}/research?state=bogus", headers=raghav[1])).status_code == 422


async def test_who_may_open_what(api, db_session):
    team = await _team(db_session)
    raghav, ceo, vinay, harika, other = team
    await _name(api, raghav, vinay, harika)
    run = await _slot(db_session, api=api, raghav=raghav)
    ae, sdr = await _person(db_session, "ae"), await _person(db_session, "sdr")
    partner_ae = await _person(db_session, "ae", header={workspace.HEADER: "partner"})
    finance, agency = await _person(db_session, "finance"), await _person(db_session, "agency")
    research_routes = [("get", f"{BASE}/research", None), ("post", f"{BASE}/research/{run.id}/suggest", {}), ("put", f"{BASE}/research/{run.id}/keywords", {"keywords": [{"keyword": "x"}]}),
                       ("post", f"{BASE}/research/{run.id}/approve", None), ("post", f"{BASE}/research/{run.id}/reject", None)]
    admin_routes = [("get", f"{BASE}/people", None), ("put", f"{BASE}/people", {})]

    async def call(who, method, url, body):
        return (await getattr(api, method)(url, headers=who[1], **({"json": body} if body is not None else {}))).status_code

    for who in (harika, other, ae, sdr, partner_ae, finance, agency):  # nobody outside the named researcher and the admins WRITES in Research; outside Marketing nobody even opens it
        for method, url, body in research_routes:
            if method == "get" and who in (harika, other):
                assert await call(who, method, url, body) == 200  # the Marketing menu opens it read only
                continue
            assert await call(who, method, url, body) == 403, (method, url)
    for who in (vinay, harika, other, ae, sdr, partner_ae, finance, agency):  # only a marketing admin names people or switches a channel
        for method, url, body in admin_routes:
            assert await call(who, method, url, body) == 403, (method, url)
    for who in (raghav, ceo, vinay):
        assert await call(who, "get", f"{BASE}/research", None) == 200
    assert await call(ceo, "get", f"{BASE}/people", None) == 200
    assert (await api.get(f"{BASE}/access", headers=vinay[1])).json() == {"admin": False, "research": True, "plan": False}
    assert (await api.get(f"{BASE}/access", headers=harika[1])).json() == {"admin": False, "research": False, "plan": True}  # /access still says who may WRITE
    assert (await api.get(f"{BASE}/access", headers=raghav[1])).json() == {"admin": True, "research": True, "plan": True}
    assert (await api.get(f"{BASE}/access", headers=ae[1])).status_code == 403  # a sales rep is not let into the Marketing workspace at all
    assert (await api.get(f"{BASE}/access", headers=other[1])).json() == {"admin": False, "research": False, "plan": False}
    no_workspace = {**raghav[1], workspace.HEADER: "sales"}
    assert (await api.get(f"{BASE}/research", headers=no_workspace)).status_code == 403  # Content is in the Marketing workspace


async def test_naming_people_needs_active_users_and_seeds_nobody(api, db_session):
    raghav, *_ = await _team(db_session)
    assert (await api.get(f"{BASE}/people", headers=raghav[1])).json() == {"researchers": [], "planners": [], "names": {}}  # nothing is seeded
    gone = await make_user(db_session, role="marketing", is_active=False)
    assert (await api.put(f"{BASE}/people", headers=raghav[1], json={"researchers": [str(gone)]})).status_code == 422
    assert (await api.put(f"{BASE}/people", headers=raghav[1], json={"planners": [str(uuid.uuid4())]})).status_code == 422


async def test_research_starts_no_agent_run_no_piece_and_no_task(api, db_session):
    team = await _team(db_session)
    raghav, _ceo, vinay, harika, _other = team
    await _name(api, raghav, vinay, harika)
    run = await _slot(db_session, api=api, raghav=raghav)
    _rows(db_session, [("billing software", 300, 12)])
    await db_session.commit()

    async def counts():
        return [(await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for t in ("studio_run_log", "content_pieces", "content_sequence_runs")] + [(await db_session.execute(text("SELECT count(*) FROM tasks WHERE source = 'content_sequence'"))).scalar()]

    before = await counts()
    await api.post(f"{BASE}/research/{run.id}/suggest", headers=vinay[1], json={})
    await api.post(f"{BASE}/research/{run.id}/approve", headers=vinay[1])
    assert await counts() == before
    fresh = await db_session.get(Run, run.id)
    await db_session.refresh(fresh)
    assert fresh.agent_state is None and fresh.piece_id is None


async def test_the_new_columns_are_nullable_so_an_old_run_is_unchanged(db_session):
    rows = (await db_session.execute(text("SELECT column_name, is_nullable, column_default FROM information_schema.columns WHERE table_name = 'content_sequence_runs' AND column_name IN ('slot_state', 'publish_on', 'brief')"))).all()
    assert {r[0] for r in rows} == {"slot_state", "publish_on", "brief"} and all(r[1] == "YES" and r[2] is None for r in rows)
    seq = Sequence(id=uuid.uuid4(), name="old", channel="x", start_date=date(2026, 11, 1))
    db_session.add(seq)
    await db_session.flush()
    old = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 2))
    db_session.add(old)
    await db_session.flush()
    assert old.slot_state is None and old.publish_on is None and old.brief is None
