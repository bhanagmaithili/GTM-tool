"""The piece read says which checker its channel names (new flow only), so the piece page can say who checked it. No checker line for None, an unset choice or an old-flow channel."""
from __future__ import annotations

from tests.gtm.test_gtm_content_piece_fields import _flow_on, _piece
from tests.gtm.test_gtm_tool_publish_framer import FAKE, SETTINGS, SLOT, _framer, _marketer, _row  # noqa: F401  (the fake Framer and its autouse fixture)

PIECES = "/api/v2/content-pieces"


async def test_the_piece_read_names_the_checker_the_channel_chose(api, db_session):
    await _flow_on(db_session, checker="long")
    piece, mine, _, _ = await _piece(api, db_session, body="x")
    assert piece["checker_label"] == "Long-form checker"
    assert (await api.get(f"{PIECES}/{piece['id']}", headers=mine)).json()["checker_label"] == "Long-form checker"


async def test_none_unset_and_a_checker_that_does_not_exist_show_no_checker_line(api, db_session):
    for template in ({"checker": "none"}, {}, {"checker": "social"}):
        await _flow_on(db_session, **template)
        piece, _, _, _ = await _piece(api, db_session, body="x")
        assert piece["checker_label"] is None


async def test_an_old_flow_channels_piece_has_no_checker_line(api, db_session):
    piece, _, _, _ = await _piece(api, db_session, body="x")  # no channel is on the new flow
    assert piece["new_flow"] is False and piece["checker_label"] is None
