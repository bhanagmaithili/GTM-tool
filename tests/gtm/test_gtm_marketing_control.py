"""The Marketing Control panel (CP1a): marketing admins only, by capability; the plan read from its rows and the Marketing tasks, counts by period."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URLS = ("/api/v2/marketing/control/overview", "/api/v2/marketing/control/motions/be-found")


async def _person(session, role, grant=False, name=None):
    user = await make_user(session, role=role, **({"name": name} if name else {}))
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    if grant:
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_admin', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _task(session, owner, title, due, status="open", program="be-found", channel="Blog articles"):
    now = utc_now_naive()
    tid = uuid.uuid4()
    await session.execute(text(
        "INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, due_at, assigned_to_id, created_by_id, action_payload, created_at, updated_at, workspace) "
        "VALUES (:id, 'marketing', :id, 'manual', :t, :s, 'medium', 'manual', :due, :o, :o, CAST(:p AS jsonb), :n, :n, 'marketing')"),
        {"id": tid, "t": title, "s": status, "due": due, "o": owner, "p": '{"program": "%s", "channel": "%s"}' % (program, channel), "n": now})


async def _plan(session, lead):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", purpose="Buyers find us.", goal="Double clicks.", lead_user_ids=[str(lead)], sort_order=1)
    other = MotionRecord(key="events", letter=None, name="Events", sort_order=5)
    session.add_all([motion, other])
    await session.flush()
    session.add_all([ChannelRecord(motion_id=motion.id, name="Blog articles", owner_user_id=lead, works_in="review_send", state="on_track", approver_note="Harika"),
                     ChannelRecord(motion_id=motion.id, name="Reddit", state="parked", state_reason="budget"), ChannelRecord(motion_id=other.id, name="Webinars", state="planned")])
    await session.commit()


async def test_only_marketing_admins_open_the_panel_and_nobody_else_does(api, db_session):
    ceo, ceo_h = await _person(db_session, "ceo")
    _, raghav_h = await _person(db_session, "marketing_head", grant=True)
    others = [await _person(db_session, role) for role in ("marketing_head", "marketing", "admin", "sales_head", "superadmin", "ae", "sdr")]
    for url in URLS:
        for headers in (ceo_h, raghav_h):
            assert (await api.get(url, headers=headers)).status_code in (200, 404), url
        for _, headers in others:
            assert (await api.get(url, headers=headers)).status_code == 403, url
    sales = bearer(token_for(ceo, "ceo"))
    assert (await api.get(URLS[0], headers=sales)).status_code == 403  # Marketing workspace only
    me = (await api.get("/api/v2/me", headers=others[2][1])).json()
    assert "marketing_admin" not in me["capabilities"]  # another admin role does not carry it
    assert "marketing_admin" in (await api.get("/api/v2/me", headers=ceo_h)).json()["capabilities"]


async def test_overview_counts_the_period_and_names_whats_overdue_or_waiting(api, db_session):
    ceo, headers = await _person(db_session, "ceo", name="Rakesh")
    owner, _ = await _person(db_session, "marketing", name="Harika")
    await _plan(db_session, owner)
    now = utc_now_naive()
    monday = (now - timedelta(days=now.weekday())).replace(hour=12, minute=0, second=0, microsecond=0)
    monday = max(monday, now.replace(day=1, hour=12, minute=0, second=0, microsecond=0))  # period=month is the calendar month: on the 1st to 6th, this week's Monday can be last month's
    await _task(db_session, owner, "Late post", monday - timedelta(days=1) if now.weekday() else monday - timedelta(days=1))
    await _task(db_session, owner, "Done post", monday + timedelta(minutes=1), status="completed")
    await _task(db_session, owner, "Next week", monday + timedelta(days=8))
    await _task(db_session, owner, "Not ours", monday, program="nothing")
    await db_session.commit()

    month = (await api.get(URLS[0] + "?period=month", headers=headers)).json()
    assert month["plan_loaded"] and [m["key"] for m in month["motions"]] == ["be-found", "events"]
    assert "Late post" in [i["title"] for i in month["overdue"]] and all(i["overdue"] is True for i in month["overdue"])  # X-11: "Not ours" (unknown program) is overdue too once past its time
    assert month["load"][0]["owner"]["name"] == "Harika" and month["load"][0]["open"] == 3
    assert {c["name"]: c["group"] for c in month["channels"]} == {"Blog articles": "running", "Reddit": "parked", "Webinars": "planned"}
    week = (await api.get(URLS[0] + "?period=week", headers=headers)).json()
    blog = next(c for c in week["channels"] if c["name"] == "Blog articles")
    assert blog["works_in_status"] == "needs_build" and blog["counts"]["done"] == 1 and blog["counts"]["due"] + blog["counts"]["overdue"] <= 2
    assert (await api.get(URLS[0] + "?period=year", headers=headers)).status_code == 422


async def test_a_motion_page_has_its_header_channels_and_items_and_an_unknown_motion_is_404(api, db_session):
    _, headers = await _person(db_session, "ceo")
    owner, _ = await _person(db_session, "marketing", name="Harika")
    await _plan(db_session, owner)
    await _task(db_session, owner, "Write post", utc_now_naive() + timedelta(days=1))
    page = (await api.get(URLS[1], headers=headers)).json()
    assert page["header"]["name"] == "Be found" and page["header"]["leads"][0]["name"] == "Harika" and page["header"]["verdict"] is None
    assert [c["name"] for c in page["channels"]] == ["Blog articles", "Reddit"] and [i["title"] for i in page["items"]] == ["Write post"]
    assert page["items"][0]["channel"] == "Blog articles" and page["owners"][0]["name"] == "Harika"
    assert (await api.get("/api/v2/marketing/control/motions/nope", headers=headers)).status_code == 404


async def test_before_the_plan_is_loaded_the_overview_says_so(api, db_session):
    _, headers = await _person(db_session, "ceo")
    page = (await api.get(URLS[0], headers=headers)).json()
    assert page["plan_loaded"] is False and page["motions"] == [] and page["channels"] == []


async def test_the_plan_loads_from_its_file_once_with_people_mapped_and_roles_kept_as_notes(db_session):
    from sqlalchemy import func, select

    from gtm.modules.marketing_plan import seed

    harika = await make_user(db_session, role="marketing", name="Harika Rao")
    await make_user(db_session, role="marketing_head", name="Raghav K")
    preview = await seed.apply(db_session, dry_run=True)
    assert preview["channels to create"] == 52 and preview["motions to create"] == 5
    assert (await db_session.scalar(select(func.count()).select_from(ChannelRecord))) == 0  # a dry run writes nothing
    first = await seed.apply(db_session, dry_run=False)
    assert first["channels to create"] == 52
    again = await seed.apply(db_session, dry_run=False)
    assert again.get("channels to create", 0) == 0 and again["channels already there"] == 52
    row = (await db_session.execute(select(ChannelRecord).where(ChannelRecord.name == "Pillar pages (5)"))).scalar_one()
    assert row.owner_user_id == harika and row.owner_note == "Harika writes, Vinay checks" and row.state == "blocked" and row.state_reason == "client numbers"
    assert row.works_in == "review_send" and row.approver_note is None
    none = (await db_session.execute(select(ChannelRecord).where(ChannelRecord.name == "AI answers (AEO)"))).scalar_one()
    assert none.approver_user_id is None and none.approver_note == "None" and none.works_in == "outside"
    assert (await db_session.scalar(select(MotionRecord.verdict).where(MotionRecord.key == "be-found"))) is None  # verdicts are never seeded


def test_the_plan_file_ships_inside_the_package_so_the_image_has_it():
    from gtm.modules.marketing_plan import seed

    assert seed.PLAN_FILE.is_file() and seed.PLAN_FILE.parent.name == "marketing_plan" and "docs" not in seed.PLAN_FILE.parts  # the image leaves docs/ out
