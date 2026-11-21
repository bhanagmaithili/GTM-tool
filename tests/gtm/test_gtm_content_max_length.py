"""The channel's own "Maximum length (characters)" (Content template) BLOCKS sending for review when the piece is over it: new-flow channels only, empty or 0 = no limit, a plain 422 message. Separate from the S0 contract length ranges, which stay warnings."""
from __future__ import annotations

from tests.gtm.test_gtm_content_piece_fields import _flow_on, _piece
from tests.gtm.test_gtm_tool_publish_framer import FAKE, SETTINGS, SLOT, _framer, _marketer, _row  # noqa: F401  (the fake Framer and its autouse fixture)

PIECES = "/api/v2/content-pieces"


async def test_a_piece_over_the_channels_limit_cannot_be_sent_and_says_by_how_much(api, db_session):
    await _flow_on(db_session, max_length=20)
    piece, mine, _, _ = await _piece(api, db_session, body="x" * 31)
    sent = await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)
    assert sent.status_code == 422
    assert "Length 31 is above the 20 limit for Pillar pages" in sent.text and "Shorten it" in sent.text
    assert "(5)" not in sent.text  # the plan channel's count is not part of its name


async def test_a_piece_at_the_limit_goes_through(api, db_session):
    await _flow_on(db_session, max_length=20)
    piece, mine, _, _ = await _piece(api, db_session, body="x" * 20)
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 200


async def test_editing_it_down_lets_it_through(api, db_session):
    await _flow_on(db_session, max_length=20)
    piece, mine, _, _ = await _piece(api, db_session, body="x" * 40)
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 422
    await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"body": "x" * 12})
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 200


async def test_no_limit_set_or_zero_means_no_limit(api, db_session):
    for template in ({}, {"max_length": 0}, {"max_length": None}, {"max_length": ""}, {"max_length": "abc"}, {"max_length": -5}):
        await _flow_on(db_session, **template)
        piece, mine, _, _ = await _piece(api, db_session, body="x" * 5000)
        assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 200, template


async def test_a_channel_not_on_the_new_flow_is_unaffected_even_with_a_limit_saved(api, db_session):
    await _flow_on(db_session, max_length=20)
    from sqlalchemy import text

    await db_session.execute(text("UPDATE mp_channel SET new_flow = false WHERE name LIKE 'Pillar pages%'"))
    await db_session.commit()
    piece, mine, _, _ = await _piece(api, db_session, body="x" * 500)
    assert (await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)).status_code == 200


async def test_required_fields_and_length_are_both_said_in_one_message(api, db_session):
    await _flow_on(db_session, max_length=20, required_fields=["Meta description"])
    piece, mine, _, _ = await _piece(api, db_session, body="x" * 31)
    sent = await api.post(f"{PIECES}/{piece['id']}/submit", headers=mine)
    assert sent.status_code == 422 and "meta description" in sent.text.lower() and "Length 31 is above the 20 limit" in sent.text


def test_the_limit_reads_whole_numbers_only():
    from types import SimpleNamespace

    from gtm.modules.content import piece_fields

    def limit(value):
        return piece_fields.max_length(SimpleNamespace(setup={"sections": {"Content template": {"max_length": value}}}))

    assert [limit(v) for v in (3000, "3000", 0, None, "", "abc", -1)] == [3000, 3000, 0, 0, 0, 0, 0]
