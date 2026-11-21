"""Phase 1 track E, slice E3: files on a piece. The bytes live in Postgres; the real type comes from the file's own first bytes; 5 MB and 10 per piece; an authenticated download only, with nosniff; nothing is ever sent anywhere. New-flow pieces only."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_piece_fields import PIECES, _flow_on, _piece
from tests.gtm.test_gtm_tool_publish_framer import _marketer

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32
PDF = b"%PDF-1.7\n" + b"0" * 64


def _up(name, data, mime="application/octet-stream"):
    return {"file": (name, data, mime)}


async def _put(api, head, piece, name, data, mime="application/octet-stream"):
    return await api.post(f"{PIECES}/{piece['id']}/files", headers=head, files=_up(name, data, mime))


async def test_a_piece_on_an_ordinary_channel_has_no_attachments_at_all(api, db_session):
    piece, mine, _, _ = await _piece(api, db_session)  # no channel is on the new flow
    assert (await _put(api, mine, piece, "a.png", PNG)).status_code == 409
    assert (await api.get(f"{PIECES}/{piece['id']}/files", headers=mine)).status_code == 409


async def test_each_allowed_type_is_kept_under_its_real_type_and_the_name_is_made_safe(api, db_session):
    await _flow_on(db_session)
    piece, mine, _, _ = await _piece(api, db_session)
    for name, data, kind, mime, shown in (("pic.png", PNG, "image", "image/png", "pic.png"), ("../../etc/passwd.jpeg", JPEG, "image", "image/jpeg", "passwd.jpg"), ("x", WEBP, "image", "image/webp", "x.webp"), ("one pager.PDF", PDF, "pdf", "application/pdf", "one pager.pdf")):
        got = await _put(api, mine, piece, name, data, "text/html")  # the browser's own type is never trusted
        assert got.status_code == 201, got.text
        item = got.json()["files"][-1]
        assert (item["kind"], item["content_type"], item["name"], item["size"]) == (kind, mime, shown, len(data)), item
    assert len((await api.get(f"{PIECES}/{piece['id']}/files", headers=mine)).json()["files"]) == 4


async def test_a_wrong_extension_is_accepted_only_when_the_bytes_say_so_and_html_svg_gif_and_exe_are_refused(api, db_session):
    await _flow_on(db_session)
    piece, mine, _, _ = await _piece(api, db_session)
    assert (await _put(api, mine, piece, "photo.txt", PNG)).status_code == 201  # PNG bytes: kept as a PNG, and the name says so
    for name, data in (("a.png", b"<html><script>alert(1)</script></html>"), ("b.png", b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>'), ("c.gif", b"GIF89a" + b"\x00" * 20), ("d.png", b"MZ\x90\x00" + b"\x00" * 40), ("e.pdf", b"not a pdf at all")):
        refused = await _put(api, mine, piece, name, data, "image/png")
        assert refused.status_code == 422 and "PNG, JPEG or WebP image or a PDF" in refused.text, (name, refused.text)
    assert (await _put(api, mine, piece, "empty.png", b"")).status_code == 422
    assert [f["name"] for f in (await api.get(f"{PIECES}/{piece['id']}/files", headers=mine)).json()["files"]] == ["photo.txt.png"]


async def test_over_five_megabytes_and_the_eleventh_file_are_refused(api, db_session):
    await _flow_on(db_session)
    piece, mine, _, _ = await _piece(api, db_session)
    big = PNG + b"\x00" * (5 * 1024 * 1024 - len(PNG))
    assert (await _put(api, mine, piece, "exact.png", big)).status_code == 201  # exactly 5 MB is allowed
    over = await _put(api, mine, piece, "over.png", big + b"\x00")
    assert over.status_code == 422 and "over 5 MB" in over.text
    for i in range(9):
        assert (await _put(api, mine, piece, f"f{i}.png", PNG)).status_code == 201
    eleventh = await _put(api, mine, piece, "no.png", PNG)
    assert eleventh.status_code == 409 and "at most 10" in eleventh.text
    assert len((await api.get(f"{PIECES}/{piece['id']}/files", headers=mine)).json()["files"]) == 10


async def test_the_download_sends_the_sniffed_type_with_nosniff_and_a_disposition(api, db_session):
    await _flow_on(db_session)
    piece, mine, theirs, _ = await _piece(api, db_session)
    await _put(api, mine, piece, "evil.html", PNG, "text/html")
    await _put(api, mine, piece, "Plan é.pdf", PDF, "image/png")
    files = (await api.get(f"{PIECES}/{piece['id']}/files", headers=mine)).json()["files"]
    img, pdf = files
    got = await api.get(img["url"], headers=theirs)  # anyone in Marketing who can open the piece
    assert got.status_code == 200 and got.content == PNG
    assert got.headers["content-type"] == "image/png" and got.headers["x-content-type-options"] == "nosniff" and got.headers["content-disposition"].startswith("inline;")
    assert "cache-control" in got.headers and "private" in got.headers["cache-control"]
    got = await api.get(pdf["url"], headers=mine)
    assert got.headers["content-type"] == "application/pdf" and got.headers["content-disposition"].startswith("attachment;") and "filename*=UTF-8''Plan%20%C3%A9.pdf" in got.headers["content-disposition"]
    assert (await api.get(img["url"])).status_code in (401, 403)  # no public address


async def test_only_the_author_or_an_admin_changes_files_and_not_once_posted(api, db_session):
    await _flow_on(db_session)
    piece, mine, theirs, _ = await _piece(api, db_session)
    assert (await _put(api, theirs, piece, "a.png", PNG)).status_code == 403  # the approver may open, not attach
    made = (await _put(api, mine, piece, "a.png", PNG)).json()["files"][0]
    assert (await api.delete(made["url"], headers=theirs)).status_code == 403
    assert (await api.put(f"{PIECES}/{piece['id']}/cover-file", headers=theirs, json={"file_id": made["id"]})).status_code == 403
    _, admin = await _marketer(db_session, "admin")
    assert (await _put(api, admin, piece, "b.png", PNG)).status_code == 201
    await db_session.execute(text("UPDATE content_pieces SET status = 'posted' WHERE id = :id"), {"id": piece["id"]})
    await db_session.commit()
    assert (await _put(api, mine, piece, "c.png", PNG)).status_code == 403
    assert (await api.delete(made["url"], headers=mine)).status_code == 403
    assert (await api.get(made["url"], headers=mine)).status_code == 200  # still readable


async def test_a_file_of_another_piece_is_not_found_on_this_one(api, db_session):
    await _flow_on(db_session)
    one, mine, _, _ = await _piece(api, db_session)
    two, mine2, _, _ = await _piece(api, db_session)
    other = (await _put(api, mine2, two, "o.png", PNG)).json()["files"][0]
    assert (await api.get(f"{PIECES}/{one['id']}/files/{other['id']}", headers=mine)).status_code == 404
    assert (await api.delete(f"{PIECES}/{one['id']}/files/{other['id']}", headers=mine)).status_code == 404
    assert (await api.put(f"{PIECES}/{one['id']}/cover-file", headers=mine, json={"file_id": other["id"]})).status_code == 404


async def test_the_cover_is_one_of_the_pieces_own_images_and_removing_it_clears_it(api, db_session):
    await _flow_on(db_session)
    piece, mine, _, _ = await _piece(api, db_session)
    img = (await _put(api, mine, piece, "a.png", PNG)).json()["files"][0]
    pdf = (await _put(api, mine, piece, "b.pdf", PDF)).json()["files"][1]
    refused = await api.put(f"{PIECES}/{piece['id']}/cover-file", headers=mine, json={"file_id": pdf["id"]})
    assert refused.status_code == 422 and "has to be an image" in refused.text
    set_ = await api.put(f"{PIECES}/{piece['id']}/cover-file", headers=mine, json={"file_id": img["id"]})
    assert set_.status_code == 200 and [f["is_cover"] for f in set_.json()["files"]] == [True, False]
    assert (await api.get(f"{PIECES}/{piece['id']}", headers=mine)).json()["cover_file_id"] == img["id"]
    gone = await api.delete(img["url"], headers=mine)
    assert gone.status_code == 200 and [f["name"] for f in gone.json()["files"]] == ["b.pdf"]
    assert (await api.get(f"{PIECES}/{piece['id']}", headers=mine)).json()["cover_file_id"] is None
    assert (await api.put(f"{PIECES}/{piece['id']}/cover-file", headers=mine, json={"file_id": None})).status_code == 200


async def test_the_cover_image_and_attachments_ticks_are_checked_against_the_real_files(api, db_session):
    await _flow_on(db_session, required_fields=["Cover image", "Attachments"])
    piece, mine, _, _ = await _piece(api, db_session, body="Words.")
    assert {m["field"] for m in piece["required_missing"]} == {"cover_image", "attachments"}
    sent = await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)
    assert sent.status_code == 422 and "cover" in sent.text.lower() and "at least one file" in sent.text.lower()
    img = (await _put(api, mine, piece, "a.png", PNG)).json()["files"][0]
    now = (await api.get(f"{PIECES}/{piece['id']}", headers=mine)).json()
    assert {m["field"] for m in now["required_missing"]} == {"cover_image"} and now["attachment_count"] == 1
    await api.put(f"{PIECES}/{piece['id']}/cover-file", headers=mine, json={"file_id": img["id"]})
    assert (await api.get(f"{PIECES}/{piece['id']}", headers=mine)).json()["required_missing"] == []
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 200


async def test_deleting_a_piece_removes_its_files_and_the_total_is_right_for_admins_only(api, db_session):
    await _flow_on(db_session)
    one, mine, _, _ = await _piece(api, db_session)
    two, mine2, _, _ = await _piece(api, db_session)
    await _put(api, mine, one, "a.png", PNG)
    await _put(api, mine, one, "b.pdf", PDF)
    await _put(api, mine2, two, "c.jpg", JPEG)
    admin = await make_user(db_session, role="admin")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true), (:id, 'marketing_admin', true)"), {"id": admin})
    await db_session.commit()
    head = {**bearer(token_for(admin, "admin")), workspace.HEADER: "marketing"}
    total = (await api.get(f"{PIECES}/files/usage", headers=head)).json()
    assert (total["files"], total["pieces"], total["bytes"], total["max_files"]) == (3, 2, len(PNG) + len(PDF) + len(JPEG), 10)
    assert (await api.get(f"{PIECES}/files/usage", headers=mine)).status_code == 403  # a marketer without the admin capability
    await db_session.execute(text("DELETE FROM content_pieces WHERE id = :id"), {"id": one["id"]})
    await db_session.commit()
    assert (await db_session.execute(text("SELECT count(*) FROM content_piece_files WHERE piece_id = :id"), {"id": one["id"]})).scalar() == 0
    after = (await api.get(f"{PIECES}/files/usage", headers=head)).json()
    assert (after["files"], after["pieces"], after["bytes"]) == (1, 1, len(JPEG))


async def test_ae_sdr_partnerships_and_viewer_cannot_open_or_change_files_in_any_workspace(api, db_session):
    await _flow_on(db_session)
    piece, mine, _, _ = await _piece(api, db_session)
    made = (await _put(api, mine, piece, "a.png", PNG)).json()["files"][0]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in ({}, {workspace.HEADER: "marketing"}, {workspace.HEADER: "partner"}):
            head = {**bearer(token_for(user, role)), **headers}
            assert (await api.get(f"{PIECES}/{piece['id']}/files", headers=head)).status_code == 403, (role, headers)
            assert (await api.get(made["url"], headers=head)).status_code == 403, (role, headers)
            assert (await _put(api, head, piece, "x.png", PNG)).status_code == 403, (role, headers)
            assert (await api.delete(made["url"], headers=head)).status_code == 403, (role, headers)
            assert (await api.get(f"{PIECES}/files/usage", headers=head)).status_code == 403, (role, headers)


async def test_nothing_is_sent_anywhere_and_the_piece_story_says_what_happened(api, db_session):
    await _flow_on(db_session)
    piece, mine, _, _ = await _piece(api, db_session)
    made = (await _put(api, mine, piece, "a.png", PNG)).json()["files"][0]
    await api.delete(made["url"], headers=mine)
    story = [e["body"] for e in (await api.get(f"{PIECES}/{piece['id']}", headers=mine)).json()["events"] if e["kind"] == "edited"]
    assert story == ["Attached a file.", "Removed a file."]


async def test_an_oversize_upload_is_refused_before_the_body_is_parsed_and_nothing_is_stored(api, db_session, monkeypatch):
    """The first real cap: 413 from the Content-Length header alone, 411 without one, and the handler (and so any spooling or storing) never runs."""
    from gtm.modules.content import piece_files, piece_files_api

    await _flow_on(db_session)
    piece, mine, _, _ = await _piece(api, db_session)
    ran: list[str] = []
    real = piece_files_api._new_flow_piece

    async def seen(*args, **kwargs):
        ran.append("handler")
        return await real(*args, **kwargs)

    monkeypatch.setattr(piece_files_api, "_new_flow_piece", seen)
    url = f"{PIECES}/{piece['id']}/files"
    way_over = PNG + b"\x00" * (piece_files.MAX_BYTES + 128 * 1024)  # well past the 5 MB plus the multipart framing allowance
    over = await _put(api, mine, piece, "huge.png", way_over)
    assert over.status_code == 413 and "over 5 MB" in over.text, over.text
    assert ran == []  # the handler never ran: nothing was read, spooled or stored
    assert (await db_session.execute(text("SELECT count(*) FROM content_piece_files WHERE piece_id = :id"), {"id": piece["id"]})).scalar() == 0

    async def chunks():
        yield b"--b\r\n"
        yield b"x" * 100

    no_length = await api.post(url, headers={**mine, "content-type": "multipart/form-data; boundary=b"}, content=chunks())  # chunked: no Content-Length
    assert no_length.status_code == 411 and "how big" in no_length.text, no_length.text
    assert ran == []
    assert (await db_session.execute(text("SELECT count(*) FROM content_piece_files WHERE piece_id = :id"), {"id": piece["id"]})).scalar() == 0


async def test_a_normal_png_and_one_just_under_the_cap_still_upload_and_a_missing_sign_in_is_still_refused(api, db_session):
    from gtm.modules.content import piece_files

    await _flow_on(db_session)
    piece, mine, _, _ = await _piece(api, db_session)
    one_mb = PNG + b"\x00" * (1024 * 1024 - len(PNG))
    assert (await _put(api, mine, piece, "one.png", one_mb)).status_code == 201
    just_under = PNG + b"\x00" * (piece_files.MAX_BYTES - 1024 - len(PNG))
    assert (await _put(api, mine, piece, "under.png", just_under)).status_code == 201
    assert (await _put(api, {}, piece, "anon.png", PNG)).status_code in (401, 403)  # a normal-size request without a sign-in: the handler's own check still answers
    assert len((await api.get(f"{PIECES}/{piece['id']}/files", headers=mine)).json()["files"]) == 2
