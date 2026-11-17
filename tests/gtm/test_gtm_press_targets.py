"""Press targets (Marketing, #21 B21-1): CRUD with history, one row per name + outlet, last contact with who set it, filters and search, CSV export, a CSV import that dry-runs first, Marketing only."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/press-targets"
TARGET = {"name": "Dana Lee", "outlet": "Gartner", "kind": "analyst", "notes": "Covers implementation tooling."}


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


def _csv(body: str):
    return {"file": ("list.csv", body.encode(), "text/csv")}


async def test_a_target_is_created_changed_and_every_change_is_in_its_history(api, db_session):
    me, mine = await _marketer(db_session)
    other, theirs = await _marketer(db_session)
    made = await api.post(URL, headers=mine, json=TARGET)
    assert made.status_code == 201, made.text
    target = made.json()
    assert target["status"] == "to_pitch" and target["owner"]["id"] == str(me) and target["last_contact_on"] is None and target["pitch_piece"] is None

    moved = await api.patch(f"{URL}/{target['id']}", headers=theirs, json={"status": "pitched", "owner_id": str(other), "last_contact_on": "2026-11-10"})
    assert moved.status_code == 200, moved.text
    body = moved.json()
    assert body["status"] == "pitched" and body["owner"]["id"] == str(other)
    assert body["last_contact_on"] == "2026-11-10" and body["last_contact_set_by"]["id"] == str(other) and body["last_contact_set_at"]  # shown with who typed it

    history = (await api.get(f"{URL}/{target['id']}/history", headers=mine)).json()
    lines = {e["body"] for e in history}
    assert "Status: To pitch → Pitched" in lines and "Last contact: none → 2026-11-10" in lines
    assert any(e["kind"] == "created" for e in history) and all(e["by"] for e in history)

    again = await api.patch(f"{URL}/{target['id']}", headers=mine, json={"status": "pitched"})  # no change, no new line
    assert again.status_code == 200 and len((await api.get(f"{URL}/{target['id']}/history", headers=mine)).json()) == len(history)
    cleared = await api.patch(f"{URL}/{target['id']}", headers=mine, json={"last_contact_on": None, "notes": "  "})
    assert cleared.json()["last_contact_on"] is None and cleared.json()["last_contact_set_by"] is None and cleared.json()["notes"] is None


async def test_the_same_name_at_the_same_outlet_is_one_row_and_bad_input_is_refused(api, db_session):
    _, mine = await _marketer(db_session)
    first = (await api.post(URL, headers=mine, json=TARGET)).json()
    assert (await api.post(URL, headers=mine, json={**TARGET, "name": "  dana   LEE ", "outlet": "gartner"})).status_code == 409
    second = (await api.post(URL, headers=mine, json={**TARGET, "outlet": "Forrester"})).json()  # same person, another outlet
    assert (await api.patch(f"{URL}/{second['id']}", headers=mine, json={"outlet": "Gartner"})).status_code == 409

    assert (await api.post(URL, headers=mine, json={**TARGET, "name": "   "})).status_code == 422
    assert (await api.post(URL, headers=mine, json={**TARGET, "name": "X", "status": "ghosted"})).status_code == 422
    assert (await api.post(URL, headers=mine, json={**TARGET, "name": "Y", "last_contact_on": "2999-01-01"})).status_code == 422
    assert (await api.post(URL, headers=mine, json={**TARGET, "name": "Z", "owner_id": "00000000-0000-0000-0000-000000000000"})).status_code == 404
    assert (await api.patch(f"{URL}/{first['id']}", headers=mine, json={"name": ""})).status_code == 422


async def test_archiving_keeps_the_row_and_its_history_and_frees_the_name(api, db_session):
    _, mine = await _marketer(db_session)
    first = (await api.post(URL, headers=mine, json=TARGET)).json()
    gone = await api.delete(f"{URL}/{first['id']}", headers=mine)
    assert gone.status_code == 200 and gone.json()["archived"] is True
    assert (await api.get(URL, headers=mine)).json() == []
    assert [t["id"] for t in (await api.get(f"{URL}?include_archived=true", headers=mine)).json()] == [first["id"]]
    assert (await api.patch(f"{URL}/{first['id']}", headers=mine, json={"status": "covered"})).status_code == 409  # restore first

    again = await api.post(URL, headers=mine, json=TARGET)  # the name is free again
    assert again.status_code == 201
    assert (await api.post(f"{URL}/{first['id']}/restore", headers=mine)).status_code == 409  # but now it would be a twin
    assert (await api.delete(f"{URL}/{again.json()['id']}", headers=mine)).status_code == 200
    restored = await api.post(f"{URL}/{first['id']}/restore", headers=mine)
    assert restored.status_code == 200 and restored.json()["archived"] is False
    kinds = [e["kind"] for e in (await api.get(f"{URL}/{first['id']}/history", headers=mine)).json()]
    assert {"created", "archived", "restored"} <= set(kinds)


async def test_filters_by_status_owner_outlet_and_search_and_the_export_follows_them(api, db_session):
    me, mine = await _marketer(db_session)
    other, _ = await _marketer(db_session)
    await api.post(URL, headers=mine, json={"name": "Dana Lee", "outlet": "Gartner", "kind": "analyst", "status": "pitched"})
    await api.post(URL, headers=mine, json={"name": "Sam Ortiz", "outlet": "TechCrunch", "kind": "journalist", "owner_id": str(other), "notes": "Wrote about onboarding"})
    await api.post(URL, headers=mine, json={"name": "Priya Rao", "outlet": "Gartner Peer", "kind": "podcast_host", "status": "covered"})

    names = lambda response: sorted(t["name"] for t in response.json())  # noqa: E731
    assert names(await api.get(f"{URL}?status=pitched", headers=mine)) == ["Dana Lee"]
    assert names(await api.get(f"{URL}?owner_id={other}", headers=mine)) == ["Sam Ortiz"]
    assert names(await api.get(f"{URL}?mine=true", headers=mine)) == ["Dana Lee", "Priya Rao"]
    assert names(await api.get(f"{URL}?outlet=gartner", headers=mine)) == ["Dana Lee", "Priya Rao"]
    assert names(await api.get(f"{URL}?kind=journalist", headers=mine)) == ["Sam Ortiz"]
    assert names(await api.get(f"{URL}?q=onboarding", headers=mine)) == ["Sam Ortiz"]
    assert names(await api.get(f"{URL}?q=%25", headers=mine)) == []  # a percent sign is a character, not a wildcard

    exported = await api.get(f"{URL}/export?outlet=gartner", headers=mine)
    assert exported.status_code == 200 and exported.headers["content-type"].startswith("text/csv")
    lines = exported.text.strip().splitlines()
    assert lines[0].startswith("name,outlet,kind,status,owner,last_contact,last_contact_set_by,notes") and len(lines) == 3 and "Sam Ortiz" not in exported.text


async def test_a_formula_in_a_cell_is_not_exported_as_one(api, db_session):
    _, mine = await _marketer(db_session)
    await api.post(URL, headers=mine, json={**TARGET, "notes": "=HYPERLINK(\"http://x\")"})
    assert "'=HYPERLINK" in (await api.get(f"{URL}/export", headers=mine)).text


async def test_a_pitch_piece_can_be_linked_read_only_and_other_kinds_are_refused(api, db_session):
    _, mine = await _marketer(db_session)
    pitch = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Analyst briefing pitch", "kind": "pitch", "body": "Hi"})).json()
    post = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "A post", "kind": "post", "body": "Hi"})).json()
    assert [p["title"] for p in (await api.get(f"{URL}/pitch-pieces", headers=mine)).json()] == ["Analyst briefing pitch"]
    assert (await api.post(URL, headers=mine, json={**TARGET, "content_piece_id": post["id"]})).status_code == 422
    made = await api.post(URL, headers=mine, json={**TARGET, "content_piece_id": pitch["id"]})
    assert made.status_code == 201 and made.json()["pitch_piece"] == {"id": pitch["id"], "title": "Analyst briefing pitch", "status": pitch["status"]}
    after = (await api.get(f"/api/v2/content-pieces/{pitch['id']}", headers=mine)).json()
    assert after["status"] == pitch["status"] and after["title"] == "Analyst briefing pitch"  # the piece is untouched


async def test_the_import_dry_runs_first_and_only_creates_new_rows(api, db_session):
    me, mine = await _marketer(db_session)
    await api.post(URL, headers=mine, json={"name": "Dana Lee", "outlet": "Gartner", "status": "covered"})
    email = (await db_session.execute(text("SELECT email FROM users WHERE id = :id"), {"id": me})).scalar_one()
    body = (
        "Name,Outlet,Kind,Status,Owner,Last contact,Notes\n"
        "dana lee,GARTNER,analyst,to_pitch,,,\n"  # already on the list
        f"Sam Ortiz,TechCrunch,Journalist,pitched,{email},2026-11-01,Met at the summit\n"
        "Sam Ortiz,techcrunch,journalist,,,,\n"  # repeated in the file
        ",Wired,journalist,,,,\n"  # no name
        "Lee Chen,Wired,blogger,,,,\n"  # bad kind
        "Kim Park,Wired,journalist,ghosted,,,\n"  # bad status
        "Ann Wu,Wired,journalist,,nobody@nowhere.example,,\n"  # unknown owner
        "Bo Li,Wired,journalist,,,01/11/2026,\n"  # not ISO
        "Cy Fox,Wired,podcast host,,,,\n"
        ",,,,,,\n"
    )
    dry = await api.post(URL + "/import", headers=mine, files=_csv(body))  # dry_run defaults to true
    assert dry.status_code == 200, dry.text
    result = dry.json()
    assert result["dry_run"] is True and (result["create"], result["skip"], result["refuse"]) == (2, 2, 5)
    actions = {r["row"]: r["action"] for r in result["rows"]}
    assert actions[2] == "skip" and actions[3] == "create" and actions[4] == "skip" and actions[5] == "refuse" and actions[10] == "create"
    assert "row 3" in next(r["reason"] for r in result["rows"] if r["row"] == 4)
    assert len((await api.get(URL, headers=mine)).json()) == 1  # nothing was written

    done = await api.post(URL + "/import?dry_run=false", headers=mine, files=_csv(body))
    assert done.status_code == 200 and (done.json()["create"], done.json()["skip"], done.json()["refuse"]) == (2, 2, 5)
    listed = {t["name"]: t for t in (await api.get(URL, headers=mine)).json()}
    assert sorted(listed) == ["Cy Fox", "Dana Lee", "Sam Ortiz"]
    assert listed["Dana Lee"]["status"] == "covered"  # an existing row is never changed
    sam = listed["Sam Ortiz"]
    assert sam["status"] == "pitched" and sam["owner"]["id"] == str(me) and sam["last_contact_on"] == "2026-11-01" and sam["last_contact_set_by"]["id"] == str(me)
    assert listed["Cy Fox"]["kind"] == "podcast_host" and listed["Cy Fox"]["owner"] is None  # no owner is guessed
    assert (await api.get(f"{URL}/{sam['id']}/history", headers=mine)).json()[0]["kind"] == "imported"

    rerun = (await api.post(URL + "/import?dry_run=false", headers=mine, files=_csv(body))).json()
    assert rerun["create"] == 0 and len((await api.get(URL, headers=mine)).json()) == 3  # running it again changes nothing


async def test_an_export_can_be_imported_back_without_changes(api, db_session):
    _, mine = await _marketer(db_session)
    await api.post(URL, headers=mine, json={**TARGET, "last_contact_on": "2026-11-02"})
    exported = (await api.get(f"{URL}/export", headers=mine)).text
    back = (await api.post(URL + "/import", headers=mine, files=_csv(exported))).json()
    assert (back["create"], back["skip"], back["refuse"]) == (0, 1, 0)
    assert (await api.post(URL + "/import", headers=mine, files=_csv("Foo,Bar\n1,2\n"))).status_code == 422  # no name/outlet columns
    assert (await api.post(URL + "/import", headers=mine, files={"file": ("x.csv", b"\xff\xfe\x00", "text/csv")})).status_code == 422


async def test_only_marketing_reaches_press_targets_under_any_workspace_header(api, db_session):
    _, mine = await _marketer(db_session)
    target = (await api.post(URL, headers=mine, json=TARGET)).json()
    tid = target["id"]
    calls = [("get", URL, None), ("get", f"{URL}/export", None), ("get", f"{URL}/pitch-pieces", None), ("get", f"{URL}/{tid}/history", None), ("post", URL, TARGET),
             ("patch", f"{URL}/{tid}", {"status": "pitched"}), ("delete", f"{URL}/{tid}", None), ("post", f"{URL}/{tid}/restore", None)]  # fmt: skip
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for header in ({}, MARKETING, {workspace.HEADER: "partner"}):
            headers = {**bearer(token_for(user, role)), **header}
            for method, path, body in calls:
                response = await getattr(api, method)(path, headers=headers, **({"json": body} if body is not None else {}))
                assert response.status_code == 403, (role, header, method, path, response.status_code)
            upload = await api.post(URL + "/import", headers=headers, files=_csv("name,outlet\nA,B\n"))
            assert upload.status_code == 403, (role, header, upload.status_code)
