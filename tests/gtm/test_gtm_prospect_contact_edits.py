"""Any rep fixes a prospect's phone, email or LinkedIn (Rakesh, 5 Nov); every change is logged with who, when and old → new,
in the prospect's history and in one admin view."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


async def _version(api, headers, person) -> int:
    return (await api.get(f"/api/v2/prospects/{person}", headers=headers)).json()["version"]


async def test_any_rep_fixes_contact_details_but_nothing_else(api, db_session):
    owner = await make_user(db_session, role="ae", name="Owner Ae")
    other = await make_user(db_session, role="sdr", name="Other Sdr")
    account = await make_account(db_session, assigned_to_id=owner)
    person = await make_prospect(db_session, account, assigned_to_id=owner, email="old@acme.example", email_status="bounced", phone="+14155550100", phone_status="invalid")
    await db_session.commit()
    headers = bearer(token_for(other, "sdr"))

    saved = await api.patch(f"/api/v2/prospects/{person}", json={"version": await _version(api, headers, person), "email": "new@acme.example", "phone": "+14155550111", "linkedin_url": "linkedin.com/in/pat-lee"}, headers=headers)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert (body["email"], body["phone"], body["linkedin_url"]) == ("new@acme.example", "+14155550111", "https://linkedin.com/in/pat-lee")
    # The marks belonged to the old address and number.
    assert body["email_status"] != "bounced" and body["phone_status"] != "invalid"

    title = await api.patch(f"/api/v2/prospects/{person}", json={"version": body["version"], "title": "CEO"}, headers=headers)
    assert title.status_code == 403
    company_page = await api.patch(f"/api/v2/prospects/{person}", json={"version": body["version"], "linkedin_url": "https://linkedin.com/company/acme"}, headers=headers)
    assert company_page.status_code == 422 and "linkedin.com/in/" in company_page.text
    bad_email = await api.patch(f"/api/v2/prospects/{person}", json={"version": body["version"], "email": "not an email"}, headers=headers)
    assert bad_email.status_code == 422

    history = (await api.get(f"/api/v2/prospects/{person}/history", headers=headers)).json()
    edited = [entry for entry in history if entry["kind"] == "changed" and "email" in entry["changes"]]
    assert edited and edited[0]["actor"]["name"] == "Other Sdr" and edited[0]["changes"]["email"] == {"from": "old@acme.example", "to": "new@acme.example"}


async def test_admins_see_every_contact_edit_in_one_list(api, db_session):
    admin = await make_user(db_session, role="admin", name="Ada Admin")
    rep = await make_user(db_session, role="ae", name="Rae Rep")
    account = await make_account(db_session, name="Listed Co")
    person = await make_prospect(db_session, account, first_name="Kim", last_name="Ng", phone="+14155550100")
    await db_session.commit()
    headers = bearer(token_for(rep, "ae"))
    version = await _version(api, headers, person)
    assert (await api.patch(f"/api/v2/prospects/{person}", json={"version": version, "phone": "+14155550199"}, headers=headers)).status_code == 200

    assert (await api.get("/api/v2/prospects/contact-edits", headers=headers)).status_code == 403
    edits = (await api.get("/api/v2/prospects/contact-edits", headers=bearer(token_for(admin, "admin")))).json()
    mine = [edit for edit in edits if edit["prospect_id"] == str(person)]
    assert [(e["actor"]["name"], e["prospect"], e["account"], e["field_label"], e["before"], e["after"]) for e in mine] == [("Rae Rep", "Kim Ng", "Listed Co", "Phone", "+14155550100", "+14155550199")]
