"""The site default meta description route (Control panel, saved once by a marketing admin): outsiders and non-admin Marketing people are refused and nothing is saved; an admin saves."""
from __future__ import annotations

from sqlalchemy import text

from gtm.modules.marketing_plan import audits_in_site, audits_run
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/marketing/control/audits/site-default-meta"
MARKETING = {workspace.HEADER: "marketing"}


async def _saved(session):
    return ((await audits_run.load_settings(session)).intent or {}).get(audits_in_site.SETTING)


async def test_only_a_marketing_admin_reads_or_saves_the_site_default_meta_description(api, db_session):
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for header in ({}, MARKETING, {workspace.HEADER: "partner"}):
            headers = {**bearer(token_for(user, role)), **header}
            assert (await api.get(URL, headers=headers)).status_code == 403, (role, header)
            assert (await api.put(URL, headers=headers, json={"text": "Not allowed"})).status_code == 403, (role, header)
    plain = await make_user(db_session, role="marketing")  # a Marketing person with no admin grant
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": plain})
    mine = {**bearer(token_for(plain, "marketing")), **MARKETING}
    assert (await api.get(URL, headers=mine)).status_code == 403 and (await api.put(URL, headers=mine, json={"text": "Not allowed"})).status_code == 403
    assert await _saved(db_session) is None  # nothing was saved by anyone refused
    ceo = {**bearer(token_for(await make_user(db_session, role="ceo"), "ceo")), **MARKETING}
    saved = await api.put(URL, headers=ceo, json={"text": "  Beacon automates   enterprise SaaS implementation. "})
    assert saved.status_code == 200 and saved.json()["text"] == "Beacon automates enterprise SaaS implementation."
    assert await _saved(db_session) == "Beacon automates enterprise SaaS implementation." and (await api.get(URL, headers=ceo)).json()["text"] == "Beacon automates enterprise SaaS implementation."
