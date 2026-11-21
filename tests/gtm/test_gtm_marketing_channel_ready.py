"""S4: the slot gate channel_ready on CP1's one template and one approval. Four fixtures (not set up, set up not approved, approved, edited after approval), old channels always ready, and the approval route's role matrix."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.marketing_plan import channel_ready, seed
from gtm.modules.marketing_plan.models import ChannelRecord, LogRecord
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/marketing/workflows/channels"


async def _blog(db_session):
    await seed.apply(db_session, dry_run=False)
    return (await db_session.scalars(select(ChannelRecord).where(ChannelRecord.name.like("Blog articles%")))).first()


def _template(owner, **over):
    body = {"owner_id": str(owner), "approver_ids": [str(owner)], "persona": "Head of Implementation", "motion": "M3 SI Partner Suite", "piece_kind": "article", "rhythm": "weekly",
            "steps": [{"kind": "theme_request"}, {"kind": "agent"}, {"kind": "approve"}, {"kind": "publish"}]}
    return {**body, **over}


async def test_the_four_fixtures_and_the_slot_gate(api, db_session):
    owner, ceo = await _person(db_session, "ceo")
    channel = await _blog(db_session)
    assert await channel_ready.channel_ready(db_session, channel) == (True, "")  # an old channel is always ready
    channel.new_flow = True
    await db_session.commit()
    # 1. not set up
    ready, reason = await channel_ready.channel_ready(db_session, channel)
    assert ready is False and "not been saved" in reason
    # 2. set up (template saved, output goal set), not approved
    assert (await api.put(f"{BASE}/{channel.id}/template", json=_template(owner), headers=ceo)).status_code == 200
    ready, reason = await channel_ready.channel_ready(db_session, channel)
    assert ready is False and "output goal" in reason
    channel.target_count, channel.target_per = 4, "month"
    await db_session.commit()
    assert await channel_ready.channel_ready(db_session, channel) == (False, "The setup is complete but not approved yet.")
    # 3. approved
    done = await api.put(f"{BASE}/{channel.id}/template/approval", json={"approved": True}, headers=ceo)
    assert done.status_code == 200 and done.json()["approval"]["status"] == "approved"
    await db_session.refresh(channel)
    assert await channel_ready.channel_ready(db_session, channel) == (True, "")
    assert any("Approved the setup of" in x.text and channel.name in x.text for x in (await db_session.scalars(select(LogRecord).where(LogRecord.kind == "plan_change"))).all())  # the audit line
    # 4. approved, then edited: the approval is gone
    assert (await api.put(f"{BASE}/{channel.id}/template", json=_template(owner, persona="Someone else"), headers=ceo)).status_code == 200
    await db_session.refresh(channel)
    assert await channel_ready.channel_ready(db_session, channel) == (False, "The setup was changed after it was approved: it needs approving again.")
    # approved again, then withdrawn
    await api.put(f"{BASE}/{channel.id}/template/approval", json={"approved": True}, headers=ceo)
    await db_session.refresh(channel)
    assert (await channel_ready.channel_ready(db_session, channel))[0] is True
    await api.put(f"{BASE}/{channel.id}/template/approval", json={"approved": False}, headers=ceo)
    await db_session.refresh(channel)
    assert (await channel_ready.channel_ready(db_session, channel))[0] is False


async def test_each_missing_part_is_named_and_only_marketing_admins_may_approve(api, db_session):
    owner, ceo = await _person(db_session, "ceo")
    _, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _blog(db_session)
    channel.new_flow = True
    channel.target_count, channel.target_per = 4, "month"
    await db_session.commit()
    saved = await api.put(f"{BASE}/{channel.id}/template", json=_template(owner, persona=None, motion=None), headers=ceo)
    assert saved.status_code == 200, saved.text
    await db_session.refresh(channel)
    ready, reason = await channel_ready.channel_ready(db_session, channel)
    assert ready is False and "persona" in reason and "motion" in reason
    for role in ("marketing_head", "marketing", "admin", "sales_head", "superadmin", "ae", "sdr", "viewer"):
        _, h = await _person(db_session, role)
        assert (await api.put(f"{BASE}/{channel.id}/template/approval", json={"approved": True}, headers=h)).status_code == 403, role
    assert (await api.put(f"{BASE}/{channel.id}/template/approval", json={"approved": True}, headers=raghav)).status_code == 422  # incomplete: refused with the reason, even for a marketing admin
    await api.put(f"{BASE}/{channel.id}/template", json=_template(owner), headers=ceo)
    assert (await api.put(f"{BASE}/{channel.id}/template/approval", json={"approved": True}, headers=raghav)).status_code == 200  # a marketing admin by name, once complete


async def test_a_project_channel_with_a_once_goal_and_no_start_date_is_not_ready_and_the_button_gap_names_it(api, db_session):
    owner, ceo = await _person(db_session, "ceo")
    await seed.apply(db_session, dry_run=False)
    channel = (await db_session.scalars(select(ChannelRecord).where(ChannelRecord.name.like("ROI calculator%")))).first()
    channel.new_flow, channel.target_per, channel.target_count = True, "once", 1
    await db_session.commit()
    body = {"owner_id": str(owner), "approver_ids": [str(owner)], "persona": "Buyers sizing the cost", "motion": "M1 Enterprise", "rhythm": "once", "steps": [{"kind": "review"}, {"kind": "approve"}, {"kind": "publish"}]}
    assert (await api.put(f"{BASE}/{channel.id}/template", json=body, headers=ceo)).status_code == 200
    await db_session.refresh(channel)
    ready, reason = await channel_ready.channel_ready(db_session, channel)
    assert ready is False and "Starts on" in reason  # the gate names the missing start date
    row = next(c for c in (await api.get(BASE, headers=ceo)).json()["channels"] if c["id"] == str(channel.id))
    assert row["template_ready"] is False and any("Starts on" in g for g in row["template_gaps"])  # so the Approve setup button is disabled with that reason
    early = await api.put(f"{BASE}/{channel.id}/template/approval", json={"approved": True}, headers=ceo)  # the button is greyed, and a direct call is refused with the same reason
    assert early.status_code == 422 and "Starts on" in early.text
    done = await api.put(f"{BASE}/{channel.id}/setup", json={"sections": {"Output goal and schedule": {"period": "once", "starts_on": "2026-12-15"}}}, headers=ceo)
    assert done.status_code == 200, done.text
    assert (await api.put(f"{BASE}/{channel.id}/template/approval", json={"approved": True}, headers=ceo)).status_code == 200
    await db_session.refresh(channel)
    assert await channel_ready.channel_ready(db_session, channel) == (True, "")
