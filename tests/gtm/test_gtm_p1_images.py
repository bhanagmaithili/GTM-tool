"""Pictures in a piece (P1): a crm-file reference is put on the platform ONLY at a draft click, swapped into the pushed copy only, cached per file and platform, and any trouble means no draft and one plain sentence. Fake uploaders: no network, no key."""
from __future__ import annotations

import json
import uuid

import httpx
import pytest

from gtm.integrations import framer as framer_module
from gtm.integrations.brevo import ToolError
from gtm.integrations.brevo_media import BrevoMedia
from gtm.integrations.framer_media import FramerMedia
from gtm.modules.content import image_push, image_refs, piece_files
from gtm.modules.content import tool_publish_brevo as brevo
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish import NotConnected
from tests.gtm.test_gtm_tool_publish_brevo import FAKE, _marketer, _on, _row, _brevo  # noqa: F401  (the fake Brevo and its autouse fixture)

PNG_A = b"\x89PNG\r\n\x1a\n" + b"a" * 40
PNG_B = b"\x89PNG\r\n\x1a\n" + b"b" * 40
PIECES = "/api/v2/content-pieces"


class FakeHosts:
    """The Framer hop and the Brevo gallery hop, as the spike saw them (Framer: https://framerusercontent.com/images/<id>.png; Brevo: https://img.mailinblue.com/<account>/images/rnb/original/<id>.png)."""

    def __init__(self) -> None:
        self.framer: list[str] = []
        self.gallery: list[str] = []
        self.framer_error: Exception | None = None
        self.framer_says: str | None = None
        self.gallery_says: str | None = None

    async def upload_image_framer(self, data: bytes, name: str, content_type: str) -> str:
        if self.framer_error:
            raise self.framer_error
        self.framer.append(name)
        return self.framer_says if self.framer_says is not None else f"https://framerusercontent.com/images/{len(self.framer)}.png"

    async def upload_image_brevo(self, url: str, name: str) -> str:
        assert url.startswith("https://framerusercontent.com/") or self.framer_says is not None  # Brevo is only ever given a public address
        self.gallery.append(name)
        return self.gallery_says if self.gallery_says is not None else f"https://img.mailinblue.com/1/images/rnb/original/{len(self.gallery)}.png"


HOSTS = FakeHosts()


@pytest.fixture(autouse=True)
def _hosts(monkeypatch):
    HOSTS.__init__()
    FAKE.upload_image = HOSTS.upload_image_brevo
    media = type("M", (), {"upload_image": HOSTS.upload_image_framer})()
    monkeypatch.setattr(brevo, "FramerMedia", lambda key, project: media)
    original = brevo.values_for

    async def both(session, tool, needed):
        return {"api_key": "k", "project_url": "https://framer.example/p"} if tool == "framer" else await original(session, tool, needed)

    monkeypatch.setattr(brevo, "values_for", both)


async def _newsletter(api, db_session, body_of):
    """An approved newsletter whose body references the piece's own files: `body_of(file_ids)` makes the text."""
    _, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    made = (await api.post(PIECES, headers=mine, json={"title": "November news", "kind": "newsletter", "body": "x", "approver_id": str(approver)})).json()
    piece = await db_session.get(Piece, uuid.UUID(made["id"]))
    ids = [(await piece_files.add(db_session, piece, raw, name, piece.author_id)).id for raw, name in ((PNG_A, "cover.png"), (PNG_B, "chart.png"))]
    await db_session.commit()
    body = body_of(ids)
    assert (await api.patch(f"{PIECES}/{made['id']}", headers=mine, json={"body": body})).status_code == 200
    await api.post(f"{PIECES}/{made['id']}/submit", headers=mine)
    assert (await api.post(f"{PIECES}/{made['id']}/approve", headers=theirs)).status_code == 200
    return made["id"], mine, body


def _two(ids):
    a, b = ids
    return f"Hello\n\n![Cover](crm-file:{a})\n\nMiddle\n\n![Chart](crm-file:{b})\n\n![Cover again](crm-file:{a})\n"


def test_references_are_found_swapped_and_shown_as_words():
    one, two = uuid.uuid4(), uuid.uuid4()
    text = f"x ![a](crm-file:{one}) y ![b](crm-file:{two}) ![c](crm-file:{one}) ![d](https://x.example/d.png) ![e](crm-file:not-a-uuid)"
    assert image_refs.found(text) == [one, two]
    assert image_refs.swap(text, {one: "https://h/1.png"}).count("https://h/1.png") == 2 and f"crm-file:{two}" in image_refs.swap(text, {one: "https://h/1.png"})
    words = image_refs.to_words(text, {one: "cover.png"})
    assert "[image: cover.png]" in words and "[image: b]" in words and "crm-file" not in words.replace("crm-file:not-a-uuid", "")
    assert image_refs.found("no pictures here ![x](https://x.example/x.png)") == []


async def test_a_draft_with_pictures_hosts_each_file_once_and_only_the_pushed_copy_changes(api, db_session):
    await _on(api, db_session)
    pid, mine, body = await _newsletter(api, db_session, _two)
    assert len(FAKE.drafts) == 1
    html = FAKE.drafts[0]["html"]
    assert html.count("https://img.mailinblue.com/") == 3 and "crm-file" not in html and "<img" in html  # three pictures in the email, from the Brevo gallery
    assert HOSTS.framer == ["cover.png", "chart.png"] and HOSTS.gallery == ["cover.png", "chart.png"]  # the same file twice = one upload on each hop
    assert (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["body"] == body  # the piece keeps its references
    row = await _row(db_session, pid)
    assert len(row.details["image_links"]) == 4
    FAKE.campaigns[101]["status"] = "draft"
    assert (await api.post(f"{PIECES}/{pid}/tool-publish/update", headers=mine)).status_code == 200
    assert HOSTS.framer == ["cover.png", "chart.png"] and HOSTS.gallery == ["cover.png", "chart.png"]  # Update draft reuses the cache: no new upload
    assert FAKE.updates and "crm-file" not in FAKE.updates[-1][1]["html"]


async def test_a_picture_that_cannot_be_hosted_means_no_draft_and_one_plain_sentence(api, db_session):
    await _on(api, db_session)
    HOSTS.framer_error = ToolError("Framer refused the key saved in Settings, Integrations.")
    pid, mine, _ = await _newsletter(api, db_session, _two)
    assert FAKE.drafts == []
    row = await _row(db_session, pid)
    assert row.state == "failed" and "cover.png" in row.note and "Framer" in row.note and row.note.endswith("Nothing was sent.")


@pytest.mark.parametrize("framer_says,gallery_says", [("http://insecure.example/a.png", None), ("", None), ("not a url", None), (None, "javascript:alert(1)"), (None, "")])
async def test_an_unexpected_answer_means_no_draft(api, db_session, framer_says, gallery_says):
    await _on(api, db_session)
    HOSTS.framer_says, HOSTS.gallery_says = framer_says, gallery_says
    pid, _, _ = await _newsletter(api, db_session, _two)
    assert FAKE.drafts == [] and (await _row(db_session, pid)).state == "failed"


async def test_without_the_framer_connection_a_newsletter_with_pictures_says_so(api, db_session, monkeypatch):
    await _on(api, db_session)

    async def off(session, tool, needed):
        if tool == "framer":
            raise NotConnected()
        return {"api_key": "k"}

    monkeypatch.setattr(brevo, "values_for", off)
    pid, _, _ = await _newsletter(api, db_session, _two)
    row = await _row(db_session, pid)
    assert FAKE.drafts == [] and "needs the Framer connection" in row.note and row.note.endswith("Nothing was sent.")


async def test_a_newsletter_without_a_picture_reference_behaves_as_before(api, db_session):
    await _on(api, db_session)
    pid, _, _ = await _newsletter(api, db_session, lambda ids: "Hello\n\n![Logo](https://cdn.beacon.li/logo.png)\n")
    assert len(FAKE.drafts) == 1 and 'src="https://cdn.beacon.li/logo.png"' in FAKE.drafts[0]["html"]
    assert HOSTS.framer == [] and HOSTS.gallery == [] and "image_links" not in ((await _row(db_session, pid)).details or {})


async def test_the_framer_hop_alone_for_a_page_and_the_words_for_a_mail_or_linkedin_draft(api, db_session):
    _, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session)
    made = (await api.post(PIECES, headers=mine, json={"title": "Page", "kind": "page", "body": "x", "approver_id": str(approver)})).json()
    piece = await db_session.get(Piece, uuid.UUID(made["id"]))
    row = await piece_files.add(db_session, piece, PNG_A, "cover.png", piece.author_id)
    text = f"Hi\n\n![Cover](crm-file:{row.id})\n"
    swapped, cache = await image_push.push(db_session, piece.id, text, "framer", [("framer", HOSTS.upload_image_framer)], None)
    assert swapped == "Hi\n\n![Cover](https://framerusercontent.com/images/1.png)\n" and list(cache) == [f"framer:{row.sha256}"]
    again, _ = await image_push.push(db_session, piece.id, text, "framer", [("framer", HOSTS.upload_image_framer)], cache)
    assert again == swapped and HOSTS.framer == ["cover.png"]  # cached
    assert await image_push.words_for(db_session, piece.id, text) == "Hi\n\n[image: cover.png]\n"
    other = Piece(id=uuid.uuid4(), kind="page", title="Other", status="draft", author_id=piece.author_id, owner_id=piece.author_id)
    db_session.add(other)
    await db_session.flush()
    with pytest.raises(Exception, match="not one of this piece's files"):
        await image_push.push(db_session, other.id, text, "framer", [("framer", HOSTS.upload_image_framer)], None)  # another piece's file is never uploaded


async def test_the_real_adapters_speak_the_shapes_the_spike_saw():
    sent: list[dict] = []

    async def bridge(request, env):
        sent.append(request)
        return {"ok": True, "result": {"url": "https://framerusercontent.com/images/x.png"}}

    assert await FramerMedia("k", "https://framer.com/p", runner=bridge).upload_image(PNG_A, "a.png", "image/png") == "https://framerusercontent.com/images/x.png"
    assert sent[0]["op"] == "upload_image" and sent[0]["name"] == "a.png" and sent[0]["content_type"] == "image/png" and isinstance(sent[0]["data"], str)  # bytes as base64 in the request line

    async def node_file(request, env):  # what Framer says to a Node File object (never used: the bytes form is)
        return {"ok": False, "error": "FileReader is not defined"}

    with pytest.raises(ToolError, match="couldn't take the image"):
        await FramerMedia("k", "https://framer.com/p", runner=node_file).upload_image(PNG_A, "a.png", "image/png")

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = json.loads(request.content)
        if not body["imageUrl"].startswith("https://"):
            return httpx.Response(400, json={"message": "imageUrl is not valid"})  # a data: address is refused by Brevo
        return httpx.Response(201, json={"url": "https://img.mailinblue.com/1/images/rnb/original/9.png"})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    media = BrevoMedia("secret-key", http)
    assert await media.upload_image("https://framerusercontent.com/images/x.png", "a.png") == "https://img.mailinblue.com/1/images/rnb/original/9.png"
    assert seen[0].url.path == "/v3/emailCampaigns/images" and json.loads(seen[0].content) == {"imageUrl": "https://framerusercontent.com/images/x.png", "name": "a.png"}
    with pytest.raises(Exception, match="400"):
        await media.upload_image("data:image/png;base64,AAAA", "a.png")
    assert framer_module.OPS == ("collections", "find_item", "upsert_draft")  # the page client's operations are untouched


async def test_the_framer_draft_text_gets_the_hosted_address_and_a_text_without_pictures_is_untouched(db_session):
    from types import SimpleNamespace

    from gtm.modules.content import draft_text
    from gtm.modules.content import tool_publish_framer as fr

    author = (await _marketer(db_session))[0]
    piece = Piece(id=uuid.uuid4(), kind="page", title="Page", status="draft", author_id=author, owner_id=author)
    db_session.add(piece)
    await db_session.flush()
    row = await piece_files.add(db_session, piece, PNG_B, "chart.png", author)
    call = SimpleNamespace(session=db_session, client=SimpleNamespace(upload_image=HOSTS.upload_image_framer))
    seen = draft_text.View(text=f"Hello\n\n![Chart](crm-file:{row.id})\n", meta_title="t", meta_description="d", slug="s", structured=False)
    out, links = await fr._with_images(call, piece, SimpleNamespace(details={}), seen)
    assert out.text == "Hello\n\n![Chart](https://framerusercontent.com/images/1.png)\n" and out.meta_title == "t" and list(links) == [f"framer:{row.sha256}"]
    plain = draft_text.View(text="No pictures", meta_title="t", meta_description="d", slug="s", structured=False)
    same, none = await fr._with_images(call, piece, SimpleNamespace(details=None), plain)
    assert same is not None and same.text == "No pictures" and none == {} and HOSTS.framer == ["chart.png"]
