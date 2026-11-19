"""Channel 1, Pillar pages: the Standard's publish, status and measure points read what a real page leaves behind (not_built / no / yes), and G8 follows measure."""
from __future__ import annotations

from datetime import timedelta

from gtm.modules.content import publish
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content.tool_publish_models import PublishSlotRecord, ToolPublishRecord
from gtm.modules.google_sync.sync import SYNC_NOTE
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord, TileRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE

NAME = "Pillar pages (5)"


async def _pillar(session, lead):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", goal="Double clicks.", lead_user_ids=[str(lead)], sort_order=1, program_value="be-found")
    session.add(motion)
    await session.flush()
    session.add(ChannelRecord(motion_id=motion.id, name=NAME, owner_user_id=lead, tool="Framer", state="on_track"))
    await session.commit()
    return motion.id


async def _row(api, headers):
    page = (await api.get(f"{BASE}/motions/be-found", headers=headers)).json()
    row = next(c for c in page["channels"] if c["name"] == NAME)
    return {p["key"]: p for p in row["standard"]["points"]}, {g["key"]: g for g in row["gates"]["gates"]}


async def _studio_slot(session):
    slot = await session.get(StudioJobSlotRecord, publish.SLOT) or StudioJobSlotRecord(key=publish.SLOT, kind="workflow", schedule="")
    slot.enabled, slot.webhook_sealed, slot.kind = True, "sealed-address", "workflow"
    session.add(slot)
    await session.flush()


def _page(**kw):
    return ContentPieceRecord(kind="page", title="Implementation guide", channel=NAME, program="A Be found", **kw)


async def test_publish_and_status_are_not_built_until_a_slot_is_on_then_no_then_yes(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _pillar(db_session, lead)
    points, gates = await _row(api, ceo)
    assert (points["publish"]["state"], points["status"]["state"]) == ("no", "no") and (gates["G6"]["state"], gates["G7"]["state"]) == ("no", "no") and "switched off" in points["publish"]["why"] and "marketing.framer_publish" in points["publish"]["why"]  # the slot is built; none is on
    await _studio_slot(db_session)
    await db_session.commit()
    points, _ = await _row(api, ceo)  # slot on, no page staged
    assert (points["publish"]["state"], points["status"]["state"]) == ("no", "no") and "has reached it yet" in points["publish"]["why"]
    now = utc_now_naive()
    page = _page(publish_state="staged", publish_checked_at=now - timedelta(hours=2), staging_url="https://beacon.li/staging/guide")
    db_session.add(page)
    await db_session.commit()
    points, gates = await _row(api, ceo)  # staged and checked, no person has made it live
    assert (points["publish"]["state"], points["status"]["state"]) == ("no", "yes") and "no person has made it live" in points["publish"]["why"] and gates["G7"]["state"] == "yes"
    page.publish_state, page.live_url = "live", "https://beacon.li/guide"
    await db_session.commit()
    points, gates = await _row(api, ceo)
    assert (points["publish"]["state"], points["status"]["state"]) == ("yes", "yes") and "https://beacon.li/guide" in points["publish"]["why"] and gates["G6"]["state"] == "yes"


async def test_a_staged_page_not_checked_for_days_does_not_count_as_status_back(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _pillar(db_session, lead)
    await _studio_slot(db_session)
    db_session.add(_page(publish_state="staged", publish_checked_at=utc_now_naive() - timedelta(days=5)))
    await db_session.commit()
    points, _ = await _row(api, ceo)
    assert points["status"]["state"] == "no" and "not read back recently" in points["status"]["why"]


async def test_a_framer_tool_publish_counts_with_its_slot_and_a_persons_click(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    await _pillar(db_session, lead)
    slot = await db_session.get(PublishSlotRecord, "marketing.framer_publish")  # the Framer train's migration seeds this row (off); switch it on, or make it where it is absent
    if slot is None:
        db_session.add(PublishSlotRecord(key="marketing.framer_publish", enabled=True))
    else:
        slot.enabled = True
    page = _page()
    db_session.add(page)
    await db_session.flush()
    row = ToolPublishRecord(piece_id=page.id, slot="marketing.framer_publish", state="staged", checked_at=utc_now_naive(), url="https://framer.example/draft", acted_by_id=lead)
    db_session.add(row)
    await db_session.commit()
    points, _ = await _row(api, ceo)
    assert (points["publish"]["state"], points["status"]["state"]) == ("no", "yes")
    row.state, row.live_at = "live", utc_now_naive()
    await db_session.commit()
    points, _ = await _row(api, ceo)
    assert points["publish"]["state"] == "yes"


async def _sync_row(session, channel, *, source="search_console", days_ago=3, note=SYNC_NOTE, upload=False):
    asset = AssetRecord(asset_key=f"k-{channel}-{days_ago}-{note}", title="Guide", kind="page", channel=channel, url=f"https://beacon.li/{channel}-{days_ago}-{note}".replace(" ", "-"))
    session.add(asset)
    await session.flush()
    session.add(AssetMetric(asset_id=asset.id, week_start=(utc_now_naive() - timedelta(days=days_ago)).date(), source=source, metric="clicks", value=42, note=note))
    await session.commit()


async def test_measure_reads_google_sync_numbers_for_pages_of_the_channel_without_its_trailing_count(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    lead, _ = await _person(db_session, "marketing")
    motion_id = await _pillar(db_session, lead)
    points, gates = await _row(api, ceo)
    assert points["measure"]["state"] == "no" and gates["G8"]["state"] == "no"
    await _sync_row(db_session, "Blog articles")  # another channel's page
    await _sync_row(db_session, "Pillar pages", days_ago=60)  # too old
    await _sync_row(db_session, "Pillar pages", note="typed by a person")  # not a sync row
    points, _ = await _row(api, ceo)
    assert points["measure"]["state"] == "no"
    await _sync_row(db_session, "pillar pages")  # case and the missing "(5)" do not matter
    points, gates = await _row(api, ceo)
    assert points["measure"]["state"] == "yes" and "Google sync" in points["measure"]["why"] and gates["G8"]["state"] == "no"  # still no bound tile with a target
    db_session.add(TileRecord(motion_id=motion_id, label="Non-brand clicks", source_kind="metric", source_ref="search_console_nonbrand_clicks", target=100, sort_order=1))
    await db_session.commit()
    _, gates = await _row(api, ceo)
    assert gates["G8"]["state"] == "yes"
