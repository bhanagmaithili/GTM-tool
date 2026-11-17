"""Content pieces: the Comparison page and Founder or leader post kinds, and that no chain is seeded for any kind."""
from __future__ import annotations

import pytest
from gtm.modules.content.schemas import Kind
from tests.gtm.test_gtm_content_chains import PIECES, SETTINGS, _admin, _chain, _draft, _marketer

pytestmark = pytest.mark.usefixtures("unseeded_chains")


def test_the_marketing_agents_names_all_have_a_kind():
    kinds = set(Kind.__args__)
    assert {"comparison_page", "founder_post", "article", "account_page", "case_study"} <= kinds


async def test_a_comparison_page_and_a_founder_post_can_be_written_and_an_admin_can_give_them_steps(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    before = (await api.get(SETTINGS, headers=admin)).json()
    assert not before["chains"]  # nothing is seeded: chains are entered by an admin
    for kind in ("comparison_page", "founder_post"):
        piece = await _draft(api, mine, kind=kind)
        assert (await api.get(f"{PIECES}/{piece}", headers=mine)).json()["kind"] == kind
    done = await _chain(api, admin, "founder_post", [{"label": "Author", "role": "author", "optional": True}])
    assert [s["label"] for s in done["chains"]["founder_post"]] == ["Author"]
