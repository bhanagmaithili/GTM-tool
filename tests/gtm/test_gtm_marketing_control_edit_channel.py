"""F10: one Edit channel form. The row, the Sequences page and the schedule read one frequency (the channel's Target output); the form's choices come from the CRM, not from typing."""
from __future__ import annotations

from gtm.platform.errors import Unprocessable  # noqa: F401
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_channel_target import _approved, _marketer
from tests.gtm.test_gtm_content_sequences import BASE as SEQ, MARKETING
from tests.gtm.test_gtm_marketing_control_edit import BASE as CONTROL, _plan


async def _setup(api, db_session):
    owner, mine = await _marketer(db_session)
    head_id, head = await _marketer(db_session, "marketing_head")
    ceo_user = await make_user(db_session, role="ceo")
    ceo = {**bearer(token_for(ceo_user, "ceo")), **MARKETING}
    cid = await _plan(db_session, owner)
    sid = await _approved(api, db_session, mine, {**head, "user": head_id}, owner)
    return cid, sid, mine, ceo


def _row(page):
    return next(c for c in page["channels"] if c["name"] == "Blog articles")


async def test_changing_the_frequency_once_changes_the_row_the_sequence_and_what_the_form_says_it_follows(api, db_session):
    cid, sid, mine, ceo = await _setup(api, db_session)
    before = _row((await api.get(f"{CONTROL}/motions/be-found", headers=ceo)).json())
    assert before["target_label"] is None and before["live"]["sequences"] and before["live"]["sequences"][0]["follows_target"] is False
    assert before["live"]["sequences"][0]["own_rhythm"].startswith("every ")  # the sequence's own Repeats, read-only beside the target
    await api.put(f"{CONTROL}/channels/{cid}/target", json={"count": 2, "per": "week"}, headers=ceo)
    row = _row((await api.get(f"{CONTROL}/motions/be-found", headers=ceo)).json())
    detail = (await api.get(f"{SEQ}/{sid}", headers=mine)).json()
    assert row["target_label"] == "2 per week" == detail["channel_target"]  # the row and the Sequences page say the same thing
    assert detail["rhythm_from_channel"] is True and row["live"]["sequences"][0]["follows_target"] is True  # and the form says the sequence follows it
    assert row["rhythm"] is None or row["rhythm"] != "2 a Week"  # nothing typed is printed a second time


async def test_the_edit_form_choices_come_from_the_crm_and_keep_a_stored_value_on_the_list(api, db_session):
    cid, sid, mine, ceo = await _setup(api, db_session)
    await api.patch(f"{CONTROL}/channels/{cid}", json={"tool": "Sheet", "measured_by": "Something typed years ago"}, headers=ceo)
    page = (await api.get(f"{CONTROL}/motions/be-found", headers=ceo)).json()
    tools = [o["value"] for o in page["tool_options"]]
    assert {"LinkedIn", "YouTube", "Brevo", "Framer", "G2", "CRM", "Sheet"} <= set(tools)  # proper names, connected tools and the CRM's own places
    assert "Something typed years ago" in [o["value"] for o in page["measured_options"]]  # a stored value never vanishes from the list
    assert "Brevo" in [o["value"] for o in page["measured_options"]]  # the families of synced numbers
