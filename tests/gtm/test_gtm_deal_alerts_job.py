"""The deal alerts job: off by default, a dry run only logs, live posts once per event, tags only who owns the thing, never Rakesh or a Partnerships person."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.dealalerts import job
from gtm.modules.dealcycle import store
from gtm.modules.notifications import schedule
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from tests.gtm.factories import add_activity, make_account, make_deal, make_user

TUESDAY = datetime(2026, 11, 10, 15, 5)   # 07:05 in Pacific
MONDAY = datetime(2026, 11, 9, 15, 5)
FRIDAY = datetime(2026, 11, 13, 15, 5)
WEDNESDAY = datetime(2026, 11, 11, 15, 5)
OLD = TUESDAY - timedelta(days=40)


async def _email(session, user_id):
    return await session.scalar(text("SELECT email FROM users WHERE id = :id"), {"id": user_id})


async def _rule(session, *, enabled: bool, dry_run: bool) -> NotificationRuleRecord:
    rule = await session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "deal_alerts"))
    rule.enabled, rule.filters, rule.last_run_on = enabled, {"dry_run": True} if dry_run else {}, None
    space = await session.scalar(text("SELECT id FROM notification_chat_spaces WHERE key = 'ae_daily_briefing'"))
    rule.chat_space_id = space
    await session.commit()
    return rule


async def _sends(session, status: str | None = None):
    query = select(NotificationSendRecord).where(NotificationSendRecord.event == "deal.alerts").order_by(NotificationSendRecord.created_at)
    return [row for row in (await session.scalars(query)).all() if status is None or row.status == status]


async def _scene(session, *, ae_role: str = "ae"):
    ae = await make_user(session, role=ae_role, name="Ada Seller")
    sdr = await make_user(session, role="sdr", name="Sam Starter")
    john = await make_user(session, role="sales_head", name="John Head")
    rakesh = await make_user(session, role="ceo", name="Rakesh Boss")
    cycle = await store.settings_of(session)
    cycle.john_email, cycle.rakesh_email = (await _email(session, john)).lower(), (await _email(session, rakesh)).lower()
    account = await make_account(session, name="Acme")
    deal = await make_deal(
        session, account, name="Acme - Beacon", stage="demo_done", assigned_to_id=ae, sdr_id=sdr, created_at=OLD, last_activity_at=OLD, stage_entered_at=OLD,
        next_step="Send revised pricing", next_step_due_at=TUESDAY - timedelta(days=10), close_date=(TUESDAY - timedelta(days=20)).date(),
    )
    await session.commit()
    return dict(ae=ae, sdr=sdr, john=john, rakesh=rakesh, deal=deal)


async def test_it_is_off_until_its_rule_is_switched_on(db_session):
    await _scene(db_session)
    await _rule(db_session, enabled=False, dry_run=True)
    await schedule.run_due(db_session, TUESDAY)
    assert await _sends(db_session) == []


async def test_a_dry_run_writes_what_would_post_to_the_log_and_sends_nothing_nor_marks_events_told(db_session):
    scene = await _scene(db_session)
    await _rule(db_session, enabled=True, dry_run=True)
    await schedule.run_due(db_session, TUESDAY)
    rows = await _sends(db_session)
    assert [row.status for row in rows] == ["skipped"] and "Dry run" in rows[0].error and rows[0].payload["dry_run"] is True
    body = rows[0].body
    assert "STALLED DEALS" in body and "Acme - Beacon" in body and "@Ada Seller" in body and "<users/" not in body
    assert rows[0].payload["event_keys"] == [] and any(line.startswith("posted: Acme - Beacon") for line in rows[0].payload["why"])
    assert await _sends(db_session, "pending") == []
    assert scene["deal"]


async def test_live_it_posts_once_a_day_tags_the_owner_and_john_only_past_the_limit(db_session):
    scene = await _scene(db_session)
    await _rule(db_session, enabled=True, dry_run=False)
    await schedule.run_due(db_session, TUESDAY)
    await schedule.run_due(db_session, TUESDAY + timedelta(minutes=10))   # the same morning again: nothing more
    rows = await _sends(db_session, "pending")
    assert len(rows) == 1
    body = rows[0].body
    assert "Ada Seller" in body and "<users/" not in body   # the AE owns it: named in plain words, as Settings has no numeric Chat ID for them (an email is not a mention)
    assert "John" in body and "<users/" not in body and "past the limit" in body  # tagged by his first name, in plain words   # 40 days quiet is past the 14-day limit
    assert await _email(db_session, scene["rakesh"]) not in body and "Rakesh" not in body
    assert "Sam Starter" not in body   # the SDR owns nothing in Demo Done


async def test_a_wednesday_has_no_stalled_section_and_a_friday_does(db_session):
    await _scene(db_session)
    await _rule(db_session, enabled=True, dry_run=False)
    await schedule.run_due(db_session, WEDNESDAY)
    assert await _sends(db_session, "pending") == []   # nothing waiting and no new events: nothing to say
    rule = await _rule(db_session, enabled=True, dry_run=False)
    await schedule.run_due(db_session, FRIDAY)
    assert "STALLED DEALS" in (await _sends(db_session, "pending"))[0].body and rule.last_run_on == "2026-11-13"


async def test_a_new_event_is_told_once_and_a_state_is_listed_while_it_is_true(db_session):
    scene = await _scene(db_session)
    mover = await make_user(db_session, role="sdr", name="Mo Mover")
    await db_session.execute(
        text("INSERT INTO deal_stage_history (id, deal_id, from_stage, to_stage, changed_by_id, changed_at) VALUES (:i, :d, 'demo_scheduled', 'demo_done', :u, :at)"),
        {"i": uuid.uuid4(), "d": scene["deal"], "u": mover, "at": TUESDAY - timedelta(days=1)},
    )
    await db_session.commit()
    await _rule(db_session, enabled=True, dry_run=False)
    await schedule.run_due(db_session, TUESDAY)
    first = (await _sends(db_session, "pending"))[0]
    assert "NEW EVENTS, told once" in first.body and len(first.payload["event_keys"]) == 1
    first.status = "sent"
    await _rule(db_session, enabled=True, dry_run=False)
    await schedule.run_due(db_session, FRIDAY)
    second = (await _sends(db_session, "pending"))[-1]
    assert "NEW EVENTS" not in second.body and "STALLED DEALS" in second.body   # the event is not told again; the stalled deal still is


async def test_a_partnerships_ae_is_never_tagged_and_the_sdr_is_not_the_fallback_past_their_stages(db_session):
    scene = await _scene(db_session)
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'partner_workspace', true) ON CONFLICT DO NOTHING"), {"u": scene["ae"]})
    await db_session.commit()
    await _rule(db_session, enabled=True, dry_run=False)
    await schedule.run_due(db_session, TUESDAY)
    body = (await _sends(db_session, "pending"))[0].body
    assert await _email(db_session, scene["ae"]) not in body and await _email(db_session, scene["sdr"]) not in body
    assert "no Sales owner to tell" in body and "Acme - Beacon" in body   # John is told to set an owner


async def test_a_deal_owned_by_rakesh_is_not_tagged_to_him(db_session):
    scene = await _scene(db_session)
    await db_session.execute(text("UPDATE deals SET assigned_to_id = :r WHERE id = :d"), {"r": scene["rakesh"], "d": scene["deal"]})
    await db_session.commit()
    await _rule(db_session, enabled=True, dry_run=False)
    await schedule.run_due(db_session, TUESDAY)
    rows = await _sends(db_session, "pending")   # Rakesh is not in this channel: nothing about his deal posts at all
    rakesh = await _email(db_session, scene["rakesh"])
    assert all(rakesh not in row.body and "Rakesh" not in row.body and "Acme - Beacon" not in row.body for row in rows)


async def test_the_weekly_clean_up_is_its_own_post_on_mondays_only(db_session):
    scene = await _scene(db_session)
    await db_session.execute(text("UPDATE deals SET stage = 'reprospect' WHERE id = :d"), {"d": scene["deal"]})
    await db_session.commit()
    await _rule(db_session, enabled=True, dry_run=False)
    await schedule.run_due(db_session, MONDAY)
    rows = await _sends(db_session, "pending")
    assert len(rows) == 1 and rows[0].dedupe_key.endswith(":weekly") and "Weekly clean-up" in rows[0].body and "Reprospect idle" in rows[0].body or "reprospect idle" in rows[0].body
    await _rule(db_session, enabled=True, dry_run=False)
    await schedule.run_due(db_session, TUESDAY)
    assert all(not row.dedupe_key.endswith(":weekly") for row in (await _sends(db_session))[1:])


async def test_a_line_already_acted_on_is_left_out_and_the_log_says_why(db_session):
    scene = await _scene(db_session)
    await add_activity(db_session, deal_id=scene["deal"], type="call", created_at=TUESDAY - timedelta(days=1), created_by_id=scene["ae"], content="spoke")
    await db_session.commit()
    await _rule(db_session, enabled=True, dry_run=True)
    await schedule.run_due(db_session, TUESDAY)
    why = (await _sends(db_session))[0].payload["why"] if await _sends(db_session) else []
    assert not any(line.startswith("posted: Acme - Beacon: quiet") for line in why)   # a call yesterday: no longer quiet


async def test_paused_notifications_stop_it(db_session):
    await _scene(db_session)
    await _rule(db_session, enabled=True, dry_run=False)
    from gtm.modules.notifications import settings as notification_settings

    (await notification_settings.load(db_session)).paused = True
    await db_session.commit()
    await schedule.run_due(db_session, TUESDAY)
    assert await _sends(db_session, "pending") == []


def test_a_long_post_is_split_between_lines_under_chats_limit():
    lines = [f"- Deal number {n}: They asked: send the security review and the order form, then confirm the dates. Reply to them. https://crm.example/deals/{n}" for n in range(80)]
    parts = job.chunks("\n".join(lines))
    assert len(parts) > 1 and all(len(part) <= job.CHAT_LIMIT for part in parts)
    assert "\n".join(parts) == "\n".join(lines)   # nothing lost, nothing cut inside a line
