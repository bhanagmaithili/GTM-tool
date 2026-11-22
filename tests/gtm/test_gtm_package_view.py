"""The packager's package as the Publish step shows it (message text, captions, link, how to share), and the rule that a raw Studio envelope is never a package (C10). Pure functions: nothing is sent."""
from __future__ import annotations

import uuid

from gtm.modules.content_sequences import package_view, pipeline

PACKAGE = {"target": "internal-chat", "space": "Beacon team", "message_text": "New post is live: read it and share.", "captions": [{"label": "Short", "text": "Worth a read."}, {"label": "", "text": " "}], "how_to_share": ["Open the link", "Paste the caption"],
           "link": {"url": "https://beacon.li/blog/x?utm_source=internal-chat", "utm_campaign": "a-b"}, "char_count": 36}
ENVELOPE = {"workflow": "Mkt v2 Internal Chat Packager", "crm_run_id": "r1", "status": "succeeded", "errors": [], "contract_version": "1.0", "result": {}, "usage": {"agent_calls": 1}}


def test_the_package_shows_message_captions_link_and_how_to_share():
    assert package_view.view(PACKAGE) == {"message_text": "New post is live: read it and share.", "captions": [{"label": "Short", "text": "Worth a read."}], "link": "https://beacon.li/blog/x?utm_source=internal-chat", "how_to_share": ["Open the link", "Paste the caption"]}


def test_a_link_given_as_a_plain_string_is_shown_too():
    assert package_view.view({"message_text": "Hi", "link": "https://beacon.li/x"})["link"] == "https://beacon.li/x"


def test_a_raw_envelope_the_stub_note_and_an_empty_package_show_nothing():
    assert package_view.view(ENVELOPE) is None
    assert package_view.view({"stub": True, "note": "Packaged locally by the stub agent (test).", "message_text": "x"}) is None
    assert package_view.view({"target": "internal-chat"}) is None and package_view.view(None) is None and package_view.view("text") is None


def test_is_envelope_tells_the_studio_wrapper_from_a_package():
    assert pipeline.is_envelope(ENVELOPE) and pipeline.is_envelope({"result": {}}) and pipeline.is_envelope({"status": "succeeded"})
    assert not pipeline.is_envelope(PACKAGE) and not pipeline.is_envelope({"variants": ["a"]}) and not pipeline.is_envelope(None) and not pipeline.is_envelope("x")


async def test_the_publish_step_gets_the_package_of_the_run_that_made_the_piece_and_not_a_stub_note_or_envelope(api, db_session):
    from gtm.modules.content_publish import service as publish
    from tests.gtm.test_gtm_content_redraft import _drafted

    from gtm.modules.content_sequences.models import ContentRunRecord

    made, piece, *_ = await _drafted(api, db_session)
    run = await db_session.get(ContentRunRecord, uuid.UUID(str(made["id"])))
    run.package = PACKAGE
    await db_session.flush()
    shown = (await publish.packages(db_session, [piece.id]))[piece.id]
    assert shown.message_text == PACKAGE["message_text"] and shown.how_to_share == PACKAGE["how_to_share"] and shown.link.startswith("https://beacon.li/blog/x")
    run.package = ENVELOPE  # a raw Studio answer that carried no package
    await db_session.flush()
    assert await publish.packages(db_session, [piece.id]) == {}
    run.package = {"stub": True, "note": "Packaged locally by the stub agent (test)."}
    await db_session.flush()
    assert await publish.packages(db_session, [piece.id]) == {}
