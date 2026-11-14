"""Partnerships step 4b (spec 46.7, 46.8, 46.10, 46.12): My day, Meetings, the bell and Day review per workspace; mail and
calendar matched to the right side; partner deals assisted and partner alerts told only through Partnerships' own."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import select, text

from app.services import link_resolver
from gtm.modules.dealcycle import payload, store, tell
from gtm.modules.deals.models import DealRecord
from gtm.modules.notifications import service
from gtm.modules.notifications.models import ChatSpaceRecord, NotificationRuleRecord, NotificationSendRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from gtm.platform.secrets import seal
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.sourcing_helpers import wire_agents

NOW = utc_now_naive()
WEBHOOK = "https://chat.googleapis.com/v1/spaces/AAAApartner/messages?key=k&token=t"


async def _partner_team(session) -> tuple[uuid.UUID, uuid.UUID]:
    shahruk, sandeep = await make_user(session, role="ae", name="Shahruk"), await make_user(session, role="ae", name="Sandeep")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": shahruk})
    return shahruk, sandeep


async def _both_sides(session, shahruk: uuid.UUID, sandeep: uuid.UUID, name: str = "Devsinc") -> uuid.UUID:
    """A company Sales and Partnerships both work."""
    company = await make_account(session, name=name, domain=f"{name.lower()}.example", assigned_to_id=sandeep)
    await session.execute(
        text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, created_at, updated_at) VALUES (:id, :company, 'partner', :ae, now(), now())"),
        {"id": uuid.uuid4(), "company": company, "ae": shahruk},
    )
    return company


async def test_a_meeting_with_a_company_in_both_goes_to_the_side_whose_deal_has_the_person_else_whose_owner_is_on_it(db_session):
    shahruk, sandeep = await _partner_team(db_session)
    company = await _both_sides(db_session, shahruk, sandeep)
    priya = await make_prospect(db_session, company, first_name="Priya", email="priya@devsinc.example")
    sales = await make_deal(db_session, company, name="Devsinc - Beacon", stage="demo_done", assigned_to_id=sandeep)
    partner = await make_deal(db_session, company, name="Devsinc - Partnership", stage="p_identified", workspace="partner", assigned_to_id=shahruk)
    await link_stakeholder(db_session, partner, priya)
    on_partner_deal = await link_resolver.resolve(db_session, ["priya@devsinc.example"], owner_id=sandeep)
    assert (on_partner_deal.company_id, on_partner_deal.deal_id, on_partner_deal.workspace) == (company, partner, "partner")
    by_owner = await link_resolver.resolve(db_session, ["omar@devsinc.example"], owner_id=shahruk)
    assert (by_owner.deal_id, by_owner.workspace) == (partner, "partner")
    neither = await link_resolver.resolve(db_session, ["omar@devsinc.example"], owner_id=await make_user(db_session, role="ae"))
    assert (neither.deal_id, neither.workspace) == (sales, "sales")


async def test_a_company_only_partnerships_works_is_partnerships_and_a_lost_partner_deal_isnt_open(db_session):
    shahruk, _ = await _partner_team(db_session)
    company = await make_account(db_session, name="Wipro", domain="wipro.example")
    await db_session.execute(text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, created_at, updated_at) VALUES (:id, :c, 'partner', :ae, now(), now())"), {"id": uuid.uuid4(), "c": company, "ae": shahruk})
    await make_deal(db_session, company, name="Wipro - Partnership", stage="p_lost", workspace="partner", assigned_to_id=shahruk)
    link = await link_resolver.resolve(db_session, ["ravi@wipro.example"])
    assert (link.company_id, link.deal_id, link.workspace) == (company, None, "partner")


async def test_partner_my_day_lists_partner_follow_ups_and_meetings_only(api, db_session):
    shahruk, sandeep = await _partner_team(db_session)
    company = await _both_sides(db_session, shahruk, sandeep)
    # Later today, so it's both on today's My day and still upcoming (a fixed noon failed every afternoon). Worked out when the test runs, not when the module was
    # imported: a run that crossed 00:00 UTC pinned it to the end of yesterday, so it was neither today's nor upcoming.
    now = utc_now_naive()
    due = min(now + timedelta(minutes=30), now.replace(hour=23, minute=59, second=59))
    await make_prospect(db_session, company, first_name="Priya", next_followup_at=due)
    sales_only = await make_account(db_session, name="Acme", domain="acme-m.example", assigned_to_id=shahruk)
    await make_prospect(db_session, sales_only, first_name="Sam", assigned_to_id=shahruk, next_followup_at=due)
    await insert_row(db_session, "meetings", title="Partner sync", company_id=company, owner_user_id=shahruk, scheduled_at=due, status="scheduled", is_internal=False, manually_linked=False, workspace="partner")
    await insert_row(db_session, "meetings", title="Acme demo", company_id=sales_only, owner_user_id=shahruk, scheduled_at=due, status="scheduled", is_internal=False, manually_linked=False)
    headers = bearer(token_for(shahruk, "ae"))
    partner = (await api.get("/api/v2/my-day", headers={**headers, workspace.HEADER: "partner"})).json()
    sales = (await api.get("/api/v2/my-day", headers=headers)).json()
    assert [row["prospect"]["name"] for row in partner["followups"]] == ["Priya Lee"] and [row["title"] for row in partner["meetings"]] == ["Partner sync"]
    assert [row["prospect"]["name"] for row in sales["followups"]] == ["Sam Lee"] and [row["title"] for row in sales["meetings"]] == ["Acme demo"]
    listed = (await api.get("/api/v2/meetings", params={"view": "upcoming"}, headers={**headers, workspace.HEADER: "partner"})).json()
    assert [row["title"] for row in listed["items"]] == ["Partner sync"]


async def test_a_partner_deals_bell_is_partnerships_and_my_day_needs_you_keeps_to_its_workspace(db_session):
    shahruk, _ = await _partner_team(db_session)
    company = await make_account(db_session, name="Mako", domain="mako.example")
    deal = await make_deal(db_session, company, name="Mako - Partnership", stage="p_identified", workspace="partner", assigned_to_id=shahruk)
    assert await tell.bell(db_session, shahruk, "deal_nudge", "Follow up", "Write to Omar", deal, NOW)
    assert (await db_session.execute(text("SELECT workspace FROM notifications WHERE user_id = :u"), {"u": shahruk})).scalar_one() == "partner"


async def _rule(session, space: ChatSpaceRecord) -> NotificationRuleRecord:
    rule = NotificationRuleRecord(id=uuid.uuid4(), name="Sales alerts", event="intent.high_trigger", enabled=True, position=1, exclusive=False, filters={}, chat_space_id=space.id, send_email=False,
                                  recipients={}, tags={}, timing="instant", schedule={}, dedupe_hours=0, chat_template="{{title}}", email_subject="", email_template="")  # fmt: skip
    session.add(rule)
    await session.flush()
    return rule


async def test_a_partner_alert_goes_to_partner_leads_once_it_has_a_webhook_and_never_to_sales_spaces(db_session):
    shahruk, _ = await _partner_team(db_session)
    sales_space = ChatSpaceRecord(id=uuid.uuid4(), name="High Intent", webhook_sealed=seal(WEBHOOK), enabled=True, created_at=NOW, updated_at=NOW)
    db_session.add(sales_space)
    rule = await _rule(db_session, sales_space)
    company = await make_account(db_session, name="Mako", domain="mako-n.example")
    partner_deal = await make_deal(db_session, company, name="Mako - Partnership", stage="p_identified", workspace="partner", assigned_to_id=shahruk)
    sales_deal = await make_deal(db_session, company, name="Mako - Beacon", stage="demo_done")

    async def chat_to() -> list:
        rows = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.rule_id == rule.id, NotificationSendRecord.channel == "chat"))).all()
        return [row.chat_space_id for row in rows]

    await service.emit(db_session, "intent.high_trigger", {"deal_id": str(sales_deal), "dedupe": "s1", "tokens": {"title": "Sales"}}, NOW)
    assert await chat_to() == [sales_space.id]
    await service.emit(db_session, "intent.high_trigger", {"deal_id": str(partner_deal), "dedupe": "p1", "tokens": {"title": "Partner"}}, NOW)
    assert await chat_to() == [sales_space.id]  # No partner webhook yet: the person only.
    partner_leads = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "partner_leads"))
    partner_leads.webhook_sealed = seal(WEBHOOK.replace("AAAApartner", "AAAAleads"))
    await db_session.flush()
    await service.emit(db_session, "intent.high_trigger", {"deal_id": str(partner_deal), "dedupe": "p2", "tokens": {"title": "Partner"}}, NOW)
    assert sorted(map(str, await chat_to())) == sorted(map(str, [sales_space.id, partner_leads.id]))


async def test_a_partner_deal_is_assisted_only_by_partnerships_deal_assistant_with_its_library(db_session):
    shahruk, _ = await _partner_team(db_session)
    company = await make_account(db_session, name="Mako", domain="mako-d.example")
    deal_id = await make_deal(db_session, company, name="Mako - Partnership", stage="p_identified", workspace="partner", assigned_to_id=shahruk)
    deal = await db_session.get(DealRecord, deal_id, execution_options=workspace.ALL_WORKSPACES)
    await wire_agents(db_session, "deal_cycle")
    assert await store.queue_run(db_session, deal, "deal_watch", NOW) is None
    await wire_agents(db_session, "partner.deal_cycle")
    run = await store.queue_run(db_session, deal, "deal_watch", NOW)
    assert run is not None and run.job_slot == "partner.deal_cycle"
    workspace.scope(db_session, workspace.PARTNER)
    data = json.loads((await payload.build(db_session, run, NOW))["data"])
    assert data["workspace"] == "partner" and data["sales_library"] == [] and data["proof_points"] == [] == data["beacon_facts"]


async def test_day_review_has_a_partnerships_tab_with_partner_deals_only(api, db_session):
    rakesh = await make_user(db_session, role="ceo", name="Rakesh", email="rakesh@beacon.li")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": rakesh})
    company = await make_account(db_session, name="Mako", domain="mako-r.example")
    await make_deal(db_session, company, name="Mako - Partnership", stage="p_identified", workspace="partner", assigned_to_id=None)
    await make_deal(db_session, company, name="Mako - Beacon", stage="demo_done", assigned_to_id=None)
    headers = bearer(token_for(rakesh, "ceo"))
    partner = (await api.get("/api/v2/deal-cycle/day-review", headers={**headers, workspace.HEADER: "partner"})).json()
    sales = (await api.get("/api/v2/deal-cycle/day-review", headers=headers)).json()
    assert [row["deal_name"] for row in partner["no_owner"]] == ["Mako - Partnership"]
    assert [row["deal_name"] for row in sales["no_owner"]] == ["Mako - Beacon"]


async def test_partner_my_day_ships_with_whats_new_a_simulation_and_partner_leads(db_session):
    release = (await db_session.execute(text("SELECT notes_by_persona, simulation_personas FROM release WHERE version = 'v4.27-p-my-day'"))).one()
    assert set(release.notes_by_persona) == {"partner", "admin"} and release.simulation_personas == {"partner-my-day": ["partner"]}
    space = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "partner_leads"))
    assert space is not None and space.webhook_sealed is None
    assert not (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot.like("partner.%")))).all()



async def test_a_partner_deals_email_only_reminder_never_posts_an_empty_message_to_partner_leads(db_session, monkeypatch):
    """Production, 4 Nov: "Deal cycle reminder" has no chat, so Partner Leads got its empty body and Google Chat answered 400."""
    from unittest.mock import AsyncMock

    from app.config import settings as app_settings
    from app.tasks.notifications import deliver_pending
    from gtm.integrations import google_chat
    from gtm.platform.config import get_settings

    monkeypatch.setattr(get_settings(), "environment", "production")
    monkeypatch.setattr(app_settings, "ENVIRONMENT", "production")
    posted = AsyncMock()
    monkeypatch.setattr(google_chat, "post", posted)
    shahruk, _ = await _partner_team(db_session)
    company = await make_account(db_session, name="Mako", domain="mako-c.example")
    deal = await db_session.get(DealRecord, await make_deal(db_session, company, name="Mako - Partnership", stage="p_identified", workspace="partner", assigned_to_id=shahruk), execution_options=workspace.ALL_WORKSPACES)
    leads = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "partner_leads"))
    leads.webhook_sealed = seal(WEBHOOK)
    await db_session.flush()

    await tell.nudge(db_session, shahruk, "deal_nudge", "Follow up with Omar", "He asked for the partner deck.", deal, NOW, dedupe="n1")
    await tell.highlights(db_session, deal, "Partner fit call", "Omar wants the SAP practice pilot.", NOW, dedupe="h1")
    sends = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.channel == "chat"))).all()
    assert [row.rule_name for row in sends] == ["Meeting highlights"]
    assert (await db_session.scalars(select(NotificationSendRecord.rule_name).where(NotificationSendRecord.channel == "email"))).all().count("Deal cycle reminder") == 1

    await deliver_pending(db_session)
    chat = [call.args for call in posted.await_args_list]
    assert len(chat) == 1 and chat[0][0] == WEBHOOK
    assert chat[0][1].startswith("Omar wants the SAP practice pilot.\n\nFull brief: ") and chat[0][1].strip()


async def test_a_partner_deals_team_list_leaves_out_the_sales_rep_who_met_the_account_earlier(db_session):
    shahruk, sandeep = await _partner_team(db_session)
    company = await _both_sides(db_session, shahruk, sandeep, name="Itconv")
    sales_email = (await db_session.execute(text("SELECT email FROM users WHERE id = :id"), {"id": sandeep})).scalar_one()
    deal_id = await make_deal(db_session, company, name="Itconv - Partnership", stage="p_identified", workspace="partner", assigned_to_id=shahruk)
    await db_session.execute(
        text("INSERT INTO meetings (id, title, scheduled_at, status, meeting_type, manually_linked, is_internal, created_at, updated_at, external_source, company_id, workspace, attendees) "
             "VALUES (:id, 'Sales intro', now() - interval '3 days', 'completed', 'discovery', false, false, now(), now(), 'google_calendar', :company, 'sales', CAST(:attendees AS jsonb))"),
        {"id": uuid.uuid4(), "company": company, "attendees": json.dumps([{"email": sales_email}, {"email": "buyer@itconv.example"}])},
    )
    deal = await db_session.get(DealRecord, deal_id, execution_options=workspace.ALL_WORKSPACES)
    rows = [type("Row", (), {"attendees": [{"email": sales_email}]})]

    team = await payload._team(db_session, deal, rows)
    assert {member["name"] for member in team} == {"Shahruk"} and team[0]["role_on_deal"] == "AE"

    deal.workspace = "sales"
    sales_team = await payload._team(db_session, deal, rows)
    assert {member["name"] for member in sales_team} == {"Shahruk", "Sandeep"}  # a Sales deal's list is as it was
