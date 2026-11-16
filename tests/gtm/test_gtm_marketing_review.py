"""G9 Learn: the weekly and monthly channel review: grouped by channel owner, read-only, guarded sections say so, notes and action items by hand."""
from __future__ import annotations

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
    assert blog["backlog"]["available"] is False and blog["suggestions"]["available"] is False  # X-8 sections are guarded, not errors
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


async def test_the_page_is_for_marketing_admins_in_the_marketing_workspace(api, db_session):
    _, _, _, owner_headers, *_ = await _world(db_session)
    await db_session.commit()
    assert (await api.get(f"{URL}/weekly", headers=owner_headers)).status_code == 403  # marketing, not a marketing admin
    assert (await api.get(f"{URL}/monthly", headers=owner_headers)).status_code == 403
