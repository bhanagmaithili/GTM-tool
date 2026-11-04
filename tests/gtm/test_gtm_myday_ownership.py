"""Spec 53.4: My day shows only the person's own work, and the SDR's prospecting leaves once a meeting with the account is held."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.models.company import Company
from app.services.sdr_reassignment import sync_company_sdr_assignment_to_contacts
from gtm.modules.tasks import handover
from gtm.platform import workspace
from gtm.platform.clock import local_day
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for


async def _day(api, user, role="sdr", headers=None):
    token = bearer(token_for(user, role))
    body = (await api.get("/api/v2/my-day?tz=UTC", headers={**token, **(headers or {})})).json()
    badge = (await api.get("/api/v2/my-day/count?tz=UTC", headers={**token, **(headers or {})})).json()["due_now"]
    # The badge always counts what "Do now" lists.
    assert badge == len(body["followups"]) + len(body["tasks"])
    return body


def _names(body) -> list[str]:
    return sorted([f["prospect"]["name"] for f in body["followups"]] + [t["title"] for t in body["tasks"]])


async def _scene(session, *, sdr=None, ae=None):
    sdr = sdr or await make_user(session, role="sdr")
    ae = ae or await make_user(session, role="ae")
    account = await make_account(session, name="Kyriba", domain=f"k{uuid.uuid4().hex[:6]}.com", sdr_id=sdr, assigned_to_id=ae)
    now = local_day("UTC").now
    prospect = await make_prospect(session, account, first_name="Dana", sdr_id=sdr, assigned_to_id=ae, next_followup_at=now - timedelta(hours=2))
    await insert_row(session, "tasks", title="Sequence call", entity_type="contact", entity_id=prospect, assigned_to_id=sdr, source="cadence", status="open",
                     task_type="manual", due_at=now - timedelta(hours=1), created_at=now, updated_at=now)  # fmt: skip
    return sdr, ae, account, prospect, now


async def _meeting(session, account, at, status):
    await insert_row(session, "meetings", title="Demo", company_id=account, scheduled_at=at, status=status, meeting_type="demo", is_internal=False, manually_linked=False)


SDR_WORK = ["Dana Lee", "Sequence call"]


async def test_someone_who_is_neither_the_accounts_sdr_nor_its_ae_doesnt_see_its_work(api, db_session):
    will = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Not Wills", sdr_id=await make_user(db_session, role="sdr"))
    now = local_day("UTC").now
    # A prospect whose AE is still Will from an older assignment, and a task left with him.
    prospect = await make_prospect(db_session, account, first_name="Old", assigned_to_id=will, next_followup_at=now - timedelta(hours=1))
    await insert_row(db_session, "tasks", title="Left behind", entity_type="contact", entity_id=prospect, assigned_to_id=will, task_type="manual", status="open",
                     due_at=now - timedelta(hours=1), created_at=now, updated_at=now)  # fmt: skip
    await insert_row(db_session, "tasks", title="My own reminder", entity_type="sourcing_account", entity_id=uuid.uuid4(), assigned_to_id=will, task_type="manual", status="open",
                     due_at=now - timedelta(hours=1), created_at=now, updated_at=now)  # fmt: skip

    assert _names(await _day(api, will)) == ["My own reminder"]


async def test_a_held_meeting_takes_the_sdrs_prospecting_off_my_day_and_the_ae_keeps_theirs(api, db_session):
    sdr, ae, account, prospect, now = await _scene(db_session)
    await insert_row(db_session, "tasks", title="Send the case study", entity_type="contact", entity_id=prospect, assigned_to_id=sdr, task_type="manual", status="open",
                     due_at=now - timedelta(hours=1), created_at=now, updated_at=now)  # fmt: skip
    await insert_row(db_session, "tasks", title="AE prep", entity_type="company", entity_id=account, assigned_to_id=ae, task_type="system", source="outreach",
                     recommended_action="follow_up_personally", status="open", due_at=now - timedelta(hours=1), created_at=now, updated_at=now)  # fmt: skip
    assert _names(await _day(api, sdr)) == sorted([*SDR_WORK, "Send the case study"])

    await _meeting(db_session, account, now - timedelta(days=1), "completed")

    # A task someone wrote by hand stays; the follow-up and the sequence step go.
    assert _names(await _day(api, sdr)) == ["Send the case study"]
    assert _names(await _day(api, ae, "ae")) == ["AE prep"]


@pytest.mark.parametrize(
    "status, days",
    [("scheduled", 2), ("no_show", -1), ("cancelled", -1), ("rescheduled", -1), ("scheduled", -1)],
    ids=["booked-not-yet-held", "no-show", "cancelled", "rescheduled", "past-with-no-outcome"],
)
async def test_a_meeting_that_hasnt_been_held_leaves_the_sdrs_work_on_my_day(api, db_session, status, days):
    sdr, _, account, _, now = await _scene(db_session)
    await _meeting(db_session, account, now + timedelta(days=days), status)
    assert _names(await _day(api, sdr)) == SDR_WORK


async def test_a_rescheduled_demo_hides_the_work_only_once_the_new_one_is_held(api, db_session):
    sdr, _, account, _, now = await _scene(db_session)
    await _meeting(db_session, account, now - timedelta(days=3), "rescheduled")
    await _meeting(db_session, account, now + timedelta(days=1), "scheduled")
    assert _names(await _day(api, sdr)) == SDR_WORK
    await db_session.execute(text("UPDATE meetings SET status = 'completed', scheduled_at = :at WHERE company_id = :a AND status = 'scheduled'"),
                             {"a": account, "at": now - timedelta(hours=3)})  # fmt: skip
    assert _names(await _day(api, sdr)) == []


async def test_an_open_deal_alone_hides_nothing_and_one_at_demo_done_does(api, db_session):
    sdr, ae, account, _, _ = await _scene(db_session)
    deal = await make_deal(db_session, account, stage="reprospect", is_marketing_lead=True, assigned_to_id=ae)
    assert _names(await _day(api, sdr)) == SDR_WORK
    await db_session.execute(text("UPDATE deals SET stage = 'demo_done' WHERE id = :id"), {"id": deal})
    assert _names(await _day(api, sdr)) == []


async def test_a_prospect_given_its_own_sdr_still_shows_them_its_follow_ups(api, db_session):
    split = await make_user(db_session, role="sdr")
    _, _, account, _, now = await _scene(db_session)
    await make_prospect(db_session, account, first_name="Split", sdr_id=split, next_followup_at=now - timedelta(hours=1))
    assert _names(await _day(api, split)) == ["Split Lee"]


async def test_partnerships_uses_the_partner_owners(api, db_session):
    owner, sales_sdr = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": owner})
    account = await make_account(db_session, name="Westernacher", domain=f"w{uuid.uuid4().hex[:6]}.com", sdr_id=sales_sdr)
    now = utc_now_naive()
    await db_session.execute(
        text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, created_at, updated_at) VALUES (:id, :c, 'partner', :ae, :now, :now)"),
        {"id": uuid.uuid4(), "c": account, "ae": owner, "now": now},
    )
    # A task made in Partnerships is Partnerships' (46.4).
    await insert_row(db_session, "tasks", title="Partner call", entity_type="company", entity_id=account, assigned_to_id=owner, task_type="manual", status="open",
                     due_at=now - timedelta(hours=1), created_at=now, updated_at=now, workspace="partner")  # fmt: skip  (tasks carry a workspace, 46.4)
    assert _names(await _day(api, owner, "ae", {workspace.HEADER: "partner"})) == ["Partner call"]
    # In Sales the account is the sales SDR's, so it isn't the partner owner's work there.
    assert _names(await _day(api, owner, "ae")) == []


async def test_a_new_sdr_takes_over_the_tasks_the_last_one_had_on_the_account(db_session):
    old, new = await make_user(db_session, role="sdr"), await make_user(db_session, role="sdr")
    split = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Handover", domain=f"h{uuid.uuid4().hex[:6]}.com", sdr_id=old)
    follows = await make_prospect(db_session, account, first_name="Follows", sdr_id=old)
    kept = await make_prospect(db_session, account, first_name="Kept", sdr_id=split)
    now = utc_now_naive()

    async def task(title, entity_type, entity_id, **columns):
        values = {"assigned_to_id": old, "task_type": "manual", "status": "open", "due_at": now, "created_at": now, "updated_at": now, **columns}
        return await insert_row(db_session, "tasks", title=title, entity_type=entity_type, entity_id=entity_id, **values)

    on_account = await task("Account task", "company", account)
    on_prospect = await task("Prospect task", "contact", follows)
    on_split = await task("Split prospect's task", "contact", kept)
    done = await task("Already done", "company", account, status="completed")

    company = await db_session.get(Company, account)
    company.sdr_id = new
    await sync_company_sdr_assignment_to_contacts(db_session, company, old)
    await db_session.flush()

    owners = dict((await db_session.execute(text("SELECT id, assigned_to_id FROM tasks WHERE id = ANY(:ids)"), {"ids": [on_account, on_prospect, on_split, done]})).all())
    # What the leaving SDR had open on the account goes to the new one, even on a prospect split to another SDR; a finished task stays.
    assert (owners[on_account], owners[on_prospect], owners[on_split], owners[done]) == (new, new, new, old)
    assert await handover.follow_account_owner(db_session, account, None, new, now) == 0
