"""Who the sales views show (spec 44, as changed by v4.9): marketing leads with an SDR or an AE show, those with nobody assigned stay on Marketing, and being seen changes nothing about who can be reached."""
from __future__ import annotations

import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.api.v1.endpoints import global_search as search_routes
from app.models.company import Company
from app.models.contact import Contact
from app.repositories.contact import marketing_lead_filter, sales_view_filter
from gtm.modules.sequences import enroll
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import EnrollIn, EnrollOverride
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_outreach import email_step, rep_actor, sequence_with

EVENT = {"lead_origin": "marketing", "events": ["Technavik 2.0"], "marketing_channel": "events:Technavik 2.0"}


async def _ids(api, token, query=""):
    body = (await api.get(f"/api/v2/prospects?limit=200{query}", headers=bearer(token))).json()
    return {item["id"] for item in body["items"]}, body["total"]


async def _people(db_session):
    """Deepak's shape on production and the others around him."""
    sdr = await make_user(db_session, role="sdr")
    ae = await make_user(db_session, role="ae")
    other = await make_user(db_session, role="sdr")
    sales_account = await make_account(db_session, name="Sovos")
    marketing_account = await make_account(db_session, name="Inbound", lead_origin="marketing")
    deepak = await make_prospect(db_session, sales_account, first_name="Deepak", last_name="Divakaran", sdr_id=sdr, assigned_to_id=ae, **EVENT)
    nobody = await make_prospect(db_session, sales_account, first_name="Nora", last_name="Divakaran", **EVENT)
    sdr_only = await make_prospect(db_session, sales_account, sdr_id=sdr, **EVENT)
    ae_only = await make_prospect(db_session, sales_account, assigned_to_id=ae, **EVENT)
    at_marketing_assigned = await make_prospect(db_session, marketing_account, sdr_id=sdr)
    at_marketing_nobody = await make_prospect(db_session, marketing_account)
    plain = await make_prospect(db_session, sales_account)
    return SimpleNamespace(sdr=sdr, ae=ae, other=other, sales_account=sales_account, marketing_account=marketing_account, deepak=deepak, nobody=nobody, sdr_only=sdr_only, ae_only=ae_only, at_marketing_assigned=at_marketing_assigned, at_marketing_nobody=at_marketing_nobody, plain=plain)


async def test_the_sales_views_show_marketing_leads_with_someone_assigned(api, db_session):
    p = await _people(db_session)
    ids, _ = await _ids(api, token_for(p.other, "sdr"))
    assert {str(p.deepak), str(p.sdr_only), str(p.ae_only), str(p.at_marketing_assigned), str(p.plain)} <= ids
    assert not {str(p.nobody), str(p.at_marketing_nobody)} & ids


async def test_origin_marketing_shows_every_one_of_them_and_all_shows_everyone(api, db_session):
    p = await _people(db_session)
    token = token_for(p.other, "sdr")
    marketing, _ = await _ids(api, token, "&origin=marketing")
    assert {str(p.deepak), str(p.nobody), str(p.sdr_only), str(p.ae_only), str(p.at_marketing_assigned), str(p.at_marketing_nobody)} <= marketing
    assert str(p.plain) not in marketing
    everyone, _ = await _ids(api, token, "&origin=all")
    assert {str(p.nobody), str(p.at_marketing_nobody), str(p.plain), str(p.deepak)} <= everyone


async def test_searching_finds_who_has_someone_assigned_and_nobody_else(api, db_session):
    p = await _people(db_session)
    for token in (token_for(p.other, "admin"), token_for(p.sdr, "sdr"), token_for(p.ae, "ae")):
        ids, _ = await _ids(api, token, "&q=Divakaran")
        assert str(p.deepak) in ids and str(p.nobody) not in ids
        assert str(p.nobody) in (await _ids(api, token, "&q=Divakaran&origin=marketing"))[0]


async def test_a_lead_appears_as_soon_as_someone_is_assigned(api, db_session):
    p = await _people(db_session)
    token = token_for(p.other, "sdr")
    assert str(p.nobody) not in (await _ids(api, token, "&mine=true"))[0]
    contact = await db_session.get(Contact, p.nobody)
    contact.sdr_id = p.other
    await db_session.flush()
    assert str(p.nobody) in (await _ids(api, token, "&mine=true"))[0]
    assert str(p.nobody) in (await _ids(api, token))[0]


async def test_mine_includes_their_marketing_leads(api, db_session):
    p = await _people(db_session)
    mine, _ = await _ids(api, token_for(p.sdr, "sdr"), "&mine=true")
    assert {str(p.deepak), str(p.sdr_only), str(p.at_marketing_assigned)} <= mine and str(p.ae_only) not in mine
    assert {str(p.deepak), str(p.ae_only)} <= (await _ids(api, token_for(p.ae, "ae"), "&mine=true"))[0]


async def test_an_accounts_own_list_still_shows_everyone_on_it(api, db_session):
    p = await _people(db_session)
    ids, _ = await _ids(api, token_for(p.other, "sdr"), f"&account_id={p.sales_account}")
    assert {str(p.deepak), str(p.nobody), str(p.plain)} <= ids


async def test_the_row_carries_where_they_came_from(api, db_session):
    p = await _people(db_session)
    body = (await api.get("/api/v2/prospects?limit=200", headers=bearer(token_for(p.other, "sdr")))).json()
    found = {item["id"]: item for item in body["items"]}
    assert found[str(p.deepak)]["events"] == ["Technavik 2.0"] and found[str(p.deepak)]["lead_origin"] == "marketing"
    assert found[str(p.at_marketing_assigned)]["account"]["lead_origin"] == "marketing"


async def test_a_rep_can_open_the_account_of_a_lead_they_can_see(api, db_session):
    p = await _people(db_session)
    token = token_for(p.other, "sdr")
    opened = await api.get(f"/api/v2/accounts/{p.marketing_account}", headers=bearer(token))
    assert opened.status_code == 200 and opened.json()["lead_origin"] == "marketing"
    # The default Accounts list shows every account, whatever its source (Rakesh, 5 Nov: "Yes, show them"); Source: Sales leaves it out, as the list did before.
    listed = (await api.get("/api/v2/accounts?limit=200", headers=bearer(token))).json()
    assert str(p.marketing_account) in {item["id"] for item in listed["items"]}
    sales = (await api.get("/api/v2/accounts?limit=200&origin=sales", headers=bearer(token))).json()
    assert str(p.marketing_account) not in {item["id"] for item in sales["items"]}


# The classic app's list and global search use the same rule


async def test_the_classic_list_follows_the_same_rule(db_session):
    p = await _people(db_session)
    people = select(Contact.id).outerjoin(Company, Company.id == Contact.company_id)
    sales = set((await db_session.scalars(people.where(sales_view_filter()))).all())
    assert {p.deepak, p.sdr_only, p.ae_only, p.at_marketing_assigned, p.plain} <= sales
    assert not {p.nobody, p.at_marketing_nobody} & sales
    marketing = set((await db_session.scalars(people.where(marketing_lead_filter()))).all())
    assert {p.deepak, p.nobody, p.at_marketing_nobody} <= marketing and p.plain not in marketing


@pytest.mark.parametrize(("role", "sees_unassigned"), [("sdr", False), ("ae", False), ("admin", False), ("marketing", True)])
async def test_global_search_follows_it_too(db_session, role, sees_unassigned):
    p = await _people(db_session)
    found = await search_routes.global_search(session=db_session, current_user=SimpleNamespace(id=p.other, role=role, is_admin=role == "admin"), q="Divakaran")
    people = {item.id for section in found.sections for item in section.items if item.kind == "contact"}
    assert str(p.deepak) in people
    assert (str(p.nobody) in people) is sees_unassigned


# Being seen changes nothing about being reached


async def _check_one(db_session, rep, contact, **body):
    sequence = await sequence_with(db_session, rep, [email_step()], name=f"C{uuid.uuid4().hex[:6]}")
    return await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[contact], **body)), contact


@pytest.mark.parametrize(("fields", "word"), [({"do_not_contact": True}, "do not contact"), ({"cooldown_until": (utc_now_naive() + timedelta(days=30)).date()}, "cool-down")])
async def test_a_newly_visible_lead_cant_get_past_a_block(api, db_session, fields, word):
    rep = await rep_actor(db_session)
    account = await make_account(db_session, name="Sovos")
    contact = await make_prospect(db_session, account, sdr_id=rep.user_id, assigned_to_id=rep.user_id, email=f"a.{uuid.uuid4().hex[:6]}@sovos.example", email_grade="A", email_status="valid", prospect_status="ready", buying_role="champion", **EVENT, **fields)
    assert str(contact) in (await _ids(api, token_for(rep.user_id, "ae"), "&mine=true"))[0]
    result, _ = await _check_one(db_session, rep, contact)
    assert result.enrolled == 0 and result.queued == 0
    assert word in result.skipped[0].reason.lower()
    assert await db_session.scalar(select(EnrollmentRecord.id).where(EnrollmentRecord.contact_id == contact)) is None


async def test_do_not_contact_cant_be_overridden_on_a_marketing_lead_either(db_session):
    rep = await rep_actor(db_session)
    account = await make_account(db_session, name="Sovos")
    contact = await make_prospect(db_session, account, sdr_id=rep.user_id, assigned_to_id=rep.user_id, do_not_contact=True, email="b@sovos.example", email_grade="A", email_status="valid", prospect_status="ready", buying_role="champion", **EVENT)
    result, _ = await _check_one(db_session, rep, contact, overrides=[EnrollOverride(prospect_id=contact, reason="They came to our event, so it should be fine to reach them.")])
    assert result.enrolled == 0 and result.queued == 0
    assert await db_session.scalar(select(EnrollmentRecord.id).where(EnrollmentRecord.contact_id == contact)) is None
