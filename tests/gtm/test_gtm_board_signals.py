"""The board's deal signals are read again only for deals whose touches changed, and always equal a full read."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from gtm.modules.deals import engagement
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, link_stakeholder, make_account, make_deal, make_prospect


def _sides(found: dict, deal_ids: list) -> dict:
    """Each deal's latest seller and client touch: when, and what the card says."""
    def side(deal_id, name):
        touch = getattr(found.get(deal_id), name, None) if deal_id in found else None
        return (touch.at, touch.signal) if touch else None

    return {deal_id: (side(deal_id, "seller"), side(deal_id, "client")) for deal_id in deal_ids}


async def test_signals_are_read_again_only_for_deals_whose_touches_changed(db_session, monkeypatch):
    now = utc_now_naive()
    account = await make_account(db_session, name="Acme")
    first = await make_deal(db_session, account, name="Acme – first")
    second = await make_deal(db_session, account, name="Acme – second")
    buyer = await make_prospect(db_session, account, email="ana@acme.example")
    await add_activity(db_session, deal_id=first, type="email", source="gmail", email_from="ana@acme.example", email_subject="Re: pricing",
                       created_at=now - timedelta(days=2))  # fmt: skip
    await add_activity(db_session, deal_id=second, type="call", source="aircall", created_at=now - timedelta(days=3))
    meeting = await add_activity(db_session, contact_id=buyer, type="call", source="manual", content="Agreed to a POC", created_at=now - timedelta(days=1))
    await link_stakeholder(db_session, second, buyer, "champion")  # the buyer's touches reach the second deal through them
    await db_session.commit()

    reads: list[list] = []
    full_read = engagement.load

    async def counted(session, deal_ids):
        reads.append(sorted(deal_ids))
        return await full_read(session, deal_ids)

    monkeypatch.setattr(engagement, "load", counted)
    deals = [first, second]

    kept = await engagement.signals(db_session, deals)
    assert reads == [sorted(deals)]
    assert _sides(await engagement.signals(db_session, deals), deals) == _sides(kept, deals) and len(reads) == 1  # nothing changed

    # A new touch on the first deal: only it is read again.
    await add_activity(db_session, deal_id=first, type="email", source="gmail", email_from="rep@beacon.li", email_subject="Proposal", created_at=now)
    await db_session.commit()
    assert _sides(await engagement.signals(db_session, deals), deals)[first][0] is not None and reads[-1] == [first]

    # An edit to a touch the second deal sees through its stakeholder (no new row): only it is read again.
    await db_session.execute(text("UPDATE activities SET type = 'meeting', source = 'google_calendar' WHERE id = :id"), {"id": meeting})
    await db_session.commit()
    await engagement.signals(db_session, deals)
    assert reads[-1] == [second]

    # The stakeholder leaves the second deal: their touches stop counting there.
    await db_session.execute(text("DELETE FROM deal_contacts WHERE deal_id = :deal"), {"deal": second})
    await db_session.commit()
    final = await engagement.signals(db_session, deals)
    assert reads[-1] == [second]
    assert _sides(final, deals) == _sides(await full_read(db_session, deals), deals)


async def test_a_deal_without_touches_gets_its_first_one_on_the_next_read(db_session):
    account = await make_account(db_session, name="Quietco")
    deal = await make_deal(db_session, account, name="Quietco – Beacon")
    await db_session.commit()
    found = await engagement.signals(db_session, [deal])
    assert (found[deal].seller, found[deal].client) == (None, None)

    await add_activity(db_session, deal_id=deal, type="email", source="gmail", email_from="buyer@quietco.example", email_subject="Re: intro")
    await db_session.commit()
    assert (await engagement.signals(db_session, [deal]))[deal].client is not None
