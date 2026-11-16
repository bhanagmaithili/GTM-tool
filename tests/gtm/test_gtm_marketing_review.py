"""G9 Learn: the weekly and monthly channel review: grouped by channel owner, read-only, guarded sections say so, notes and action items by hand."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import text

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord, TileRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person

URL = "/api/v2/marketing/review"


async def _world(db):
    admin, headers = await _person(db, "marketing_head", grant=True, name="Raghav")
    owner, owner_headers = await _person(db, "marketing", name="Harika")
    motion = MotionRecord(key="be-found", letter="A", name="Be found", lead_user_ids=[], sort_order=1, program_value="be-found")
    db.add(motion)
    await db.flush()
    owned = ChannelRecord(motion_id=motion.id, name="Blog articles", state="on_track", owner_user_id=owner)
    orphan = ChannelRecord(motion_id=motion.id, name="Podcast", state="planned")
    db.add_all([owned, orphan, TileRecord(motion_id=motion.id, label="Clicks", target=400, value=100, value_as_of=utc_now_naive())])
    await db.flush()
    return admin, headers, owner, owner_headers, motion, owned


async def _backlog_table(db) -> bool:
    return bool(await db.scalar(text("select to_regclass('public.marketing_backlog_items') is not null")))


async def _make_backlog_table(db) -> None:
    """X-8's table when this base lacks it: only the columns the review reads (on a base that has it, this does nothing)."""
    await db.execute(text(
        "create table if not exists marketing_backlog_items (id uuid primary key, channel_id uuid not null, title varchar(300) not null default 'x', dedupe_key varchar(300) not null default 'x', "
        "status varchar(12) not null default 'suggested', source varchar(10) not null default 'person', accepted_at timestamp, created_at timestamp not null default now(), updated_at timestamp not null default now())"
    ))


async def _item(db, channel_id, *, status="suggested", source="agent", accepted_at=None, created_at=None, updated_at=None) -> None:
    now = utc_now_naive()
    await db.execute(text(
        "insert into marketing_backlog_items (id, channel_id, title, dedupe_key, status, source, accepted_at, created_at, updated_at) values (gen_random_uuid(), :c, :t, :t, :s, :src, :a, :cr, :up)"
    ), {"c": channel_id, "t": f"idea {uuid.uuid4()}", "s": status, "src": source, "a": accepted_at, "cr": created_at or now, "up": updated_at or now})


async def test_the_review_groups_channels_by_owner_and_shows_results_against_target(api, db_session):
    _, headers, owner, _, _, _ = await _world(db_session)
    now = utc_now_naive()
    db_session.add(ContentPieceRecord(kind="post", title="Shipped", channel="Blog articles", status="posted", posted_url="https://x.example/p", posted_at=now - timedelta(minutes=5)))
    await db_session.commit()
    body = (await api.get(f"{URL}/weekly", headers=headers)).json()
    names = [o["owner"]["name"] if o["owner"] else None for o in body["owners"]]
    assert names == ["Harika", None]  # an owner first, channels nobody owns last
    blog = body["owners"][0]["channels"][0]
    assert blog["name"] == "Blog articles" and blog["posted"][0]["url"] == "https://x.example/p"
    assert blog["tiles"][0]["target"] == 400 and blog["tiles"][0]["percent"] == 25.0
    if not await _backlog_table(db_session):
        assert blog["backlog"]["available"] is False and blog["suggestions"]["available"] is False  # without X-8 the sections are guarded, not errors
    assert body["session_id"] is None and body["items"] == []  # looking wrote nothing


async def test_only_open_findings_on_that_channel_show_and_viewing_is_read_only(api, db_session):
    _, headers, *_ = await _world(db_session)
    audit = AuditRecord(key="site", name="Site audit", channel="Blog articles")
    db_session.add(audit)
    await db_session.flush()
    db_session.add_all([
        FindingRecord(audit_id=audit.id, fingerprint="a", title="Broken link", channel="Blog articles", status="open"),
        FindingRecord(audit_id=audit.id, fingerprint="b", title="Fixed one", channel="Blog articles", status="fixed"),
        FindingRecord(audit_id=audit.id, fingerprint="c", title="Elsewhere", channel="Podcast", status="open"),
    ])
    await db_session.commit()
    body = (await api.get(f"{URL}/weekly", headers=headers)).json()
    blog = body["owners"][0]["channels"][0]
    assert [f["title"] for f in blog["findings"]] == ["Broken link"]
    assert (await db_session.scalar(text("select count(*) from mkt_review_sessions"))) == 0


async def test_notes_are_kept_per_period_and_an_item_with_an_owner_is_a_task_and_one_bell(api, db_session):
    _, headers, owner, _, _, _ = await _world(db_session)
    await db_session.commit()
    assert (await api.put(f"{URL}/weekly/notes", json={"notes": "SEO is slipping."}, headers=headers)).json() == {"saved": True}
    item = (await api.post(f"{URL}/weekly/items", json={"text": "Fix the sitemap", "channel": "Blog articles", "owner_user_id": str(owner)}, headers=headers)).json()
    assert item["has_task"] is True and item["owner_name"] == "Harika"
    waiting = (await api.post(f"{URL}/weekly/items", json={"text": "Decide on the podcast"}, headers=headers)).json()
    assert waiting["has_task"] is False  # no owner yet: nothing sent
    body = (await api.get(f"{URL}/weekly", headers=headers)).json()
    assert body["notes"] == "SEO is slipping." and len(body["items"]) == 2
    task = (await db_session.execute(text("select source, workspace, channel, assigned_to_id from tasks where source = 'marketing_review'"))).one()
    assert task.workspace == "marketing" and task.channel == "Blog articles" and task.assigned_to_id == owner
    assert (await db_session.scalar(text("select count(*) from notifications where dedup_key like 'marketing_review:%'"))) == 1
    last = (await api.get(f"{URL}/weekly?which=last", headers=headers)).json()
    assert last["notes"] == "" and last["items"] == []  # last week's box is its own
    past = (await api.get(f"{URL}/past", headers=headers)).json()
    assert past[0]["items"] == 2 and past[0]["has_notes"] is True


async def test_an_admin_sees_every_owner_and_a_channel_owner_opens_only_their_own_review_read_only(api, db_session):
    _, headers, owner, owner_headers, *_ = await _world(db_session)
    await db_session.commit()
    await api.post(f"{URL}/weekly/items", json={"text": "Fix the sitemap", "channel": "Blog articles", "owner_user_id": str(owner)}, headers=headers)
    await api.post(f"{URL}/weekly/items", json={"text": "Decide on the podcast"}, headers=headers)
    await api.put(f"{URL}/weekly/notes", json={"notes": "Private to admins."}, headers=headers)
    mine = await api.get(f"{URL}/weekly", headers=owner_headers)  # the page their task links to
    assert mine.status_code == 200
    body = mine.json()
    assert body["can_edit"] is False and body["notes"] == ""
    assert [o["owner"]["name"] for o in body["owners"]] == ["Harika"]  # the "No owner yet" group and other owners are not theirs
    assert [i["text"] for i in body["items"]] == ["Fix the sitemap"]
    everyone = (await api.get(f"{URL}/weekly", headers=headers)).json()
    assert everyone["can_edit"] is True and len(everyone["owners"]) == 2
    # writing stays for marketing admins
    assert (await api.put(f"{URL}/weekly/notes", json={"notes": "x"}, headers=owner_headers)).status_code == 403
    assert (await api.post(f"{URL}/weekly/items", json={"text": "x"}, headers=owner_headers)).status_code == 403
    assert (await api.post(f"{URL}/start", headers=owner_headers)).status_code == 403
    _, ae_headers = await _person(db_session, "ae", name="An AE")
    assert (await api.get(f"{URL}/weekly", headers=ae_headers)).status_code == 403  # not on the marketing team


async def test_backlog_counts_and_suggestions_come_from_the_backlog_table_when_it_is_there(api, db_session):
    _, headers, _, _, _, owned = await _world(db_session)
    await _make_backlog_table(db_session)
    now = utc_now_naive()
    await _item(db_session, owned.id, status="accepted", accepted_at=now, created_at=now)  # an agent suggestion, accepted this week
    await _item(db_session, owned.id, status="rejected", updated_at=now, created_at=now)  # an agent suggestion, rejected this week
    await _item(db_session, owned.id, status="suggested", created_at=now)  # an agent suggestion still waiting
    await _item(db_session, owned.id, status="accepted", source="person", accepted_at=now, created_at=now - timedelta(days=60))  # a person's own, accepted this week
    await _item(db_session, owned.id, status="rejected", updated_at=now - timedelta(days=60), created_at=now - timedelta(days=60))  # rejected long ago
    await db_session.commit()
    blog = (await api.get(f"{URL}/weekly", headers=headers)).json()["owners"][0]["channels"][0]
    assert blog["backlog"]["accepted"] == 2 and blog["backlog"]["rejected"] == 1 and blog["backlog"]["running_low"] is False  # two Accepted items wait: not low
    assert blog["suggestions"] == {"suggested": 3, "accepted": 1}  # the agent's three this week, one accepted


async def test_the_recurring_reviews_start_only_when_pressed_once_per_owner_and_rhythm(api, db_session):
    _, headers, owner, owner_headers, *_ = await _world(db_session)
    await db_session.commit()
    assert (await db_session.scalar(text("select count(*) from tasks where source = 'marketing_review_recurring'"))) == 0  # nothing at deploy or on looking
    await api.get(f"{URL}/weekly", headers=headers)
    assert (await db_session.scalar(text("select count(*) from tasks where source = 'marketing_review_recurring'"))) == 0
    first = (await api.post(f"{URL}/start", headers=headers)).json()
    assert first["made"] == 2 and first["owners"] == 1 and first["skipped_no_owner"] == 1  # Harika's weekly and monthly; Podcast has no owner
    again = (await api.post(f"{URL}/start", headers=headers)).json()
    assert again["made"] == 0 and again["already_running"] == 2
    rows = (await db_session.execute(text("select recurrence, assigned_to_id, action_payload->>'link' as link, extract(dow from due_at) as dow from tasks where source = 'marketing_review_recurring' order by recurrence"))).all()
    assert [(r.recurrence, r.assigned_to_id, r.link) for r in rows] == [("monthly", owner, "/marketing/review/monthly"), ("weekly", owner, "/marketing/review/weekly")]
    assert all(int(r.dow) == 5 for r in rows)  # both fall on a Friday
    assert (await api.post(f"{URL}/start", headers=owner_headers)).status_code == 403  # an admin presses it, not a channel owner


async def test_pressing_start_again_after_a_review_was_completed_never_doubles_it(api, db_session):
    from gtm.modules.tasks import flow

    _, headers, owner, *_ = await _world(db_session)
    await db_session.commit()
    await api.post(f"{URL}/start", headers=headers)
    weekly = await db_session.scalar(text("select id from tasks where source = 'marketing_review_recurring' and recurrence = 'weekly'"))
    await db_session.execute(text("update tasks set status = 'completed', completed_at = now() where id = :id"), {"id": weekly})
    assert await flow.spawn_next(db_session, weekly) is not None  # the usual repeat makes the next one
    await db_session.commit()
    again = (await api.post(f"{URL}/start", headers=headers)).json()
    assert again["made"] == 0 and again["already_running"] == 2  # the repeat still carries the key: nothing doubles
    open_weekly = await db_session.scalar(text("select count(*) from tasks where source = 'marketing_review_recurring' and recurrence = 'weekly' and status = 'open'"))
    assert open_weekly == 1
    kept = (await db_session.execute(text("select system_key, action_payload->>'link' as link from tasks where recurrence = 'weekly' and status = 'open'"))).one()
    assert kept.system_key.endswith(str(owner)) and kept.link == "/marketing/review/weekly"


async def test_an_inactive_owner_and_an_owner_with_only_blocked_channels_get_no_review_tasks(api, db_session):
    _, headers, owner, _, _, owned = await _world(db_session)
    owned.state = "blocked"
    await db_session.commit()
    assert (await api.post(f"{URL}/start", headers=headers)).json()["made"] == 0  # every channel they own is blocked
    owned.state = "on_track"
    await db_session.execute(text("update users set is_active = false where id = :id"), {"id": owner})
    await db_session.commit()
    assert (await api.post(f"{URL}/start", headers=headers)).json()["made"] == 0  # no longer active
    gone = await api.post(f"{URL}/weekly/items", json={"text": "For someone who left", "owner_user_id": str(owner)}, headers=headers)
    assert gone.status_code == 404
