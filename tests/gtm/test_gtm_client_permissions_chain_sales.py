"""X-6 (g): permissions are also edited by people working in the Sales workspace. With no 'permission_change' steps that behaves exactly as before X-6 (f); with steps, a waiting change is invisible
to every reader (the sign-off check, the Brief agent payload) until its last approval. Nothing is sent."""
from __future__ import annotations

from sqlalchemy import text

from gtm.modules.advocacy.schemas import ClientPermissionDetail
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import pipeline
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for
from tests.gtm.test_gtm_client_permissions_chain import URL, _admin, _customer, _grant, _in_force, _marketer, _steps
from tests.gtm.test_gtm_content_source_library import _approved, _grant as _grant_via, _piece

SALES = {workspace.HEADER: "sales"}
# What the permission looked like before X-6 (f) (train 335): the same fields, and nothing waiting is ever shown.
BEFORE = {"id", "account", "kind", "status", "recorded_status", "granted_by_name", "granted_by_title", "scope", "granted_on", "expires_on", "evidence_url", "notes", "created_by", "created_at", "updated_at", "events"}


async def _sales_editors(session):
    """The people who change a permission while in Sales: an admin on the Sales workspace, and a sales-role user who holds marketing_workspace and sends no workspace header (so Sales)."""
    admin = await make_user(session, role="admin")
    rep = await make_user(session, role="ae")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": rep})
    return [{**bearer(token_for(admin, "admin")), **SALES}, bearer(token_for(rep, "ae"))]


async def test_a_sales_workspace_editor_with_no_steps_sees_exactly_the_old_behaviour(api, db_session):
    for headers in await _sales_editors(db_session):
        account = await _customer(db_session)
        made = await api.post(URL, headers=headers, json=_grant(account))
        assert made.status_code == 201, made.text
        got = made.json()
        assert set(got) - BEFORE == {"pending"} and BEFORE <= set(got) and got["pending"] is None  # one new, empty field; nothing else differs
        assert got["status"] == got["recorded_status"] == "granted" and got["granted_on"] is not None
        assert [(e["kind"], e["body"]) for e in got["events"]] == [("created", "case study: granted")]
        assert await _in_force(api, headers, account)
        wider = await api.patch(f"{URL}/{got['id']}", headers=headers, json={"scope": "Wider scope", "expires_on": "2099-01-01"})
        assert wider.status_code == 200, wider.text  # no 409, no waiting
        after = wider.json()
        assert after["scope"] == "Wider scope" and after["expires_on"] == "2099-01-01" and after["pending"] is None and after["recorded_status"] == "granted"
        assert [e["kind"] for e in after["events"]] == ["created", "changed"] and "what they agreed to" in after["events"][-1]["body"]
        again = await api.patch(f"{URL}/{got['id']}", headers=headers, json={"expires_on": None})
        assert again.status_code == 200 and again.json()["expires_on"] is None and again.json()["pending"] is None  # removing the end date also applies at once
        assert (await api.patch(f"{URL}/{got['id']}", headers=headers, json={"status": "withdrawn"})).json()["status"] == "withdrawn"
        assert not await _in_force(api, headers, account)


async def test_the_schema_still_lists_every_old_field(api, db_session):
    assert BEFORE - {"events"} <= set(ClientPermissionDetail.model_fields)  # nothing was removed or renamed


async def test_a_waiting_change_is_invisible_to_the_sign_off_check_and_the_brief_payload_until_the_last_approval(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    keeper, keeper_h = await _marketer(db_session)
    account = await make_account(db_session, name="Encore Co")
    await make_deal(db_session, account, stage="closed_won")
    fact = await _approved(api, mine, theirs, account, "Encore went live in 4 weeks")
    quote = await _grant_via(api, mine, account, "quote", scope="Old scope", expires="2099-01-01")  # no steps yet: granted at once
    case = await _grant_via(api, mine, account, "case_study", scope="Named case study", expires="2099-01-01")
    piece = await db_session.get(Piece, await _piece(api, mine, account, [fact]))
    await _steps(api, admin, [{"label": "Keeper check", "approver_id": str(keeper)}])

    async def library():
        got = await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme="Pillar 1", notes=None)
        return " ".join(f"{e['source_id']} {e['title']} {e['summary']}" for e in got["source_library"] if e["type"] == "client_permission"), got

    shown, _ = await library()
    assert quote in shown and "Old scope" in shown and case in shown  # in force today

    waiting = await api.patch(f"{URL}/{quote}", headers=mine, json={"scope": "Wider scope"})  # widening: it waits
    assert waiting.json()["pending"] is not None and waiting.json()["scope"] == "Old scope"
    swapped = await api.patch(f"{URL}/{case}", headers=mine, json={"evidence_url": "https://drive.example/other.pdf"})  # a different sign-off also waits
    assert swapped.json()["pending"] is not None and swapped.json()["evidence_url"] == "https://drive.example/s.pdf"
    logo = (await api.post(URL, headers=mine, json=_grant(account, kind="logo", scope="Logo on the site"))).json()  # a new grant waits as 'requested'
    assert logo["status"] == "requested" and logo["pending"] is not None

    shown, got = await library()
    assert "Old scope" in shown and "Wider scope" not in shown and "Logo on the site" not in shown and logo["id"] not in shown  # the payload reads only what is in force
    assert not any(p["logo_ok"] for p in got["client_permissions"])  # the waiting logo grant allows nothing yet
    assert (await api.get(f"{URL}/signoff?account_id={account}&kind=case_study", headers=mine)).json() == {"ok": True, "permission_id": case, "reason": None}
    assert not (await api.get(f"{URL}/signoff?account_id={account}&kind=logo", headers=mine)).json()["ok"]  # the waiting logo grant is no sign-off yet
    assert (await api.get(f"{URL}/{case}", headers=mine)).json()["evidence_url"] == "https://drive.example/s.pdf"  # the record itself still holds the old sign-off

    assert (await api.post(f"{URL}/{quote}/pending/approve", headers=keeper_h)).json()["scope"] == "Wider scope"  # the last approval puts it in force
    assert (await api.post(f"{URL}/{logo['id']}/pending/approve", headers=keeper_h)).json()["status"] == "granted"
    assert await _in_force(api, mine, account)
    shown, _ = await library()
    assert "Wider scope" in shown and "Old scope" not in shown and "Logo on the site" in shown  # now the payload reflects the new state
    assert (await api.get(f"{URL}/signoff?account_id={account}&kind=logo", headers=mine)).json()["ok"]
